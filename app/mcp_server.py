from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import subprocess
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from fastmcp import FastMCP
from fastmcp.server.dependencies import get_http_headers
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import service
from .config import (  # noqa: E402
    BIND_IN_CONTAINER, CONTAINER_NAME, DEFAULT_USER, DB_LABEL, HOST, IMAGE_TAG,
    REQUIRE_KEY, REVIEW_TOKEN, SERVICE_ENV,
)
from . import growth_log as growth
from . import keys as keys_svc

mcp = FastMCP(
    "dsh-zhishu-memory",
    instructions=(
        "做事顺序（强制，所有任务一致）：① 先读规则/红线 → ② 认事项（当前属于哪一支、"
        "已有什么结论）→ ③ 读该事项下的文档；文档不全就先深挖或补文档，再动手。"
        "④ 做完更新事项状态并复盘写回（remember kind=decision/rule，正文带出处）。"
        "每个任务开头先调 gate(query=用户原话)，查不到再 search；禁止凭记忆直接开工。"
        "会话原文只在显式 conv_search 时读取，不再自动注入。"
        "记忆检索用 `search`（scope=personal 个人决策/会话，scope=public 公开知识）；"
        "写入用 `remember`；不要编造数量，每次调用按 API key 的 user_id 隔离。"
    ),
)

# 谁连上来了、调了什么：写本机 JSONL，不依赖库（库挂了时最需要看它）。
# 控制台「MCP 服务」页读同一份文件。
from .mcp_audit import McpAuditMiddleware  # noqa: E402

mcp.add_middleware(McpAuditMiddleware())

# 门禁失败必须留下堆栈：2026-11-20 01:39-02:01 连续 5 次 /gate 500，日志里一条
# traceback 都没有，只能靠猜（静默吞错）。
# 注意：这个服务是被 mem-float 用 `cmd /c start /b` + stdio:'ignore' 拉起的，
# stderr 直接进黑洞——所以只写 stderr 等于没写。这里显式挂一个文件 handler，
# 由 app/logging_setup.py 统一按 logEnabled / logMaxMB / logKeepDays 管理。
_log = logging.getLogger("dsh-zhishu-memory.gate")
if not _log.handlers:
    _log.setLevel(logging.ERROR)
    _log.propagate = False  # 只进 gate-error.log，不跟 service.log 重复记
    try:
        from . import logging_setup as _logsetup

        _gate_fh = _logsetup.gate_handler()
        if _gate_fh is not None:
            _log.addHandler(_gate_fh)
    except Exception:  # 日志装不上也不能拖垮服务
        pass



# ── 失败分类（2026-11-16 P0 复盘）：库不可用曾被统一包成 400，客户端只会当
#    「请求写错了」；当天 9 条写回被误判成 FAIL 就是这么来的。按类型分档：
#    连接类 → 503 可重试；约束冲突 → 409；其余 → 400。
_RETRYABLE_ERRORS: tuple[type[BaseException], ...] = ()
try:  # psycopg 版本差异：ConnectionTimeout 可能不存在
    from psycopg import InterfaceError as _PgInterfaceError
    from psycopg import OperationalError as _PgOperationalError

    _RETRYABLE_ERRORS = (_PgOperationalError, _PgInterfaceError)
    try:
        from psycopg import ConnectionTimeout as _PgConnectionTimeout

        _RETRYABLE_ERRORS = (*_RETRYABLE_ERRORS, _PgConnectionTimeout)
    except ImportError:
        pass
    from psycopg import IntegrityError as _PgIntegrityError
except ImportError:  # pragma: no cover
    _PgIntegrityError = None  # type: ignore[assignment]

_LEAK_PATTERNS = (
    re.compile(r"(postgres(?:ql)?://)\S+"),
    re.compile(r"@[\w.\-]+:\d+"),
    re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b"),
)


def _scrub(msg: str) -> str:
    """兜底脱敏：错误串里不许出现连接串、主机名、IP。

    503 分支已不回传任何异常文本；这里是其余异常走 400 时的兜底。
    """
    for pat in _LEAK_PATTERNS:
        msg = pat.sub("[redacted]", msg)
    return msg


def _fail(exc: BaseException, status_code: int = 400) -> JSONResponse:
    """唯一的失败出口：不把 DSN / 主机名 / IP 带进响应体。"""
    if _RETRYABLE_ERRORS and isinstance(exc, _RETRYABLE_ERRORS):
        return JSONResponse(
            {"ok": False, "error": "db_unavailable", "retryable": True},
            status_code=503,
        )
    if _PgIntegrityError is not None and isinstance(exc, _PgIntegrityError):
        return JSONResponse(
            {"ok": False, "error": "conflict", "retryable": False},
            status_code=409,
        )
    return JSONResponse(
        {"ok": False, "error": _scrub(str(exc)), "retryable": False},
        status_code=status_code,
    )


class _ParamError(ValueError):
    """查询参数非法。端点层统一转 400 并指明参数名——调用方传错参数不许算服务故障。"""


def _qint(request: Request, name: str, default: int,
          lo: int | None = None, hi: int | None = None) -> int:
    """取整数查询参数：缺省/空串用默认值，非法值抛 _ParamError（→ 400）。

    2026-11-30 工单「参数错误一律 400」：以前 `int(request.query_params.get(...))`
    遇到 `?limit=abc` 直接 ValueError → 500；有 try 的分支则静默改成默认值，
    两种都不对——调用方看不出自己传错了。上限/下限越界同样按参数错误回 400。
    """
    raw = request.query_params.get(name)
    if raw is None or raw == "":
        v = default
    else:
        try:
            v = int(raw)
        except (TypeError, ValueError):
            raise _ParamError(f"参数 {name} 必须是整数（收到 {raw!r}）")
    if lo is not None and v < lo:
        raise _ParamError(f"参数 {name} 不能小于 {lo}（收到 {v}）")
    if hi is not None and v > hi:
        raise _ParamError(f"参数 {name} 不能大于 {hi}（收到 {v}）")
    return v


def _key_from_headers() -> str | None:
    try:
        headers = get_http_headers()
        if not headers:
            return None
        for name in ("x-api-key", "X-API-Key"):
            if headers.get(name):
                return headers.get(name)
    except Exception:
        return None
    return None


def _client_from_headers() -> str:
    """调用方自报的 x-client（只进审计、不参与鉴权）。没带就是空串。"""
    try:
        headers = get_http_headers() or {}
        value = headers.get("x-client") or headers.get("X-Client") or ""
        return str(value).strip()[:80]
    except Exception:
        return ""


def _user() -> dict[str, str] | None:
    return service.resolve_user(_key_from_headers(), client=_client_from_headers())


def _user_of(request) -> dict[str, str] | None:
    """自定义路由里的身份解析：把 x-client 一起带进 auth-events 的 client 字段。"""
    try:
        client = str(request.headers.get("x-client") or "").strip()[:80]
    except Exception:
        client = ""
    try:
        key = request.headers.get("x-api-key")
    except Exception:
        key = None
    return service.resolve_user(key, client=client)


def _need_user() -> dict[str, str]:
    user = _user()
    if not user:
        raise PermissionError("无效或缺少 API key")
    return user


@mcp.tool
def search(query: str, limit: int = 10, scope: str = "auto", include_pending: bool = False,
           include_conversations: bool = True, include_history: bool = False,
           kind: str = "") -> dict[str, Any]:
    """Search personal memory (scope=personal), public CMS/X (scope=public), or both (auto).

    v1 review-gated: 默认只搜「已通过审核」的正式区；待审区要显式 include_pending=True 才看得到。
    返回 results（type=doc|conversation）与 conversation_hits（消息级命中，带 session/seq/at/anchor）。
    版本管理（2026-11-29 B 档，用户定「先查最新」）：默认只出最新一版，命中项带
    is_current / superseded_by / newer / versions；要看被接替的旧条传 include_history=True。
    kind（t-20261202-34da4e）：可选按 doc.kind 过滤（rule/redline/note/event/...），只在 personal 侧生效；留空=不过滤。
    """
    try:
        user = _need_user()
        return service.search(query, user["id"], limit=limit, scope=scope,
                              include_pending=include_pending,
                              include_conversations=include_conversations,
                              include_history=include_history, kind=kind)
    except Exception as e:
        return {"error": str(e), "results": []}


@mcp.tool
def mem_doc_list(kind: str = "", path_prefix: str = "", limit: int = 50,
                 include_pending: bool = False) -> dict[str, Any]:
    """列文档（只读，t-20261202-34da4e）：按 kind / path 前缀确定性列举，补 search 之外的「全量清单」。

    kind 空=全部；path_prefix 如 `projects/idea-`；待审区默认不含，要显式 include_pending=true。
    返回 {ok, count, docs:[{path,kind,title,snippet,updated_at}]}。
    """
    try:
        user = _need_user()
        return _doc_list_fn(user["id"], kind=kind, path_prefix=path_prefix,
                        limit=limit, include_pending=include_pending)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def rel_link(relation: str, src: str, dst: str, weight: int = 1) -> dict[str, Any]:
    """建实体关系边（写，t-20261202-34da4e；词表+校验补强 t-20261202-6b2333）：src --relation--> dst。

    relation 限：derives/plan/splits-to/governed-by/depends-on/refs/references/
    related/evidence/implements/executed-by/part-of/blocks。
    节点写法：带 type: 前缀（task:/doc:/rule:/idea:/agent:/ask:/run:/board_card:），
    doc/rule 也可直接写路径（cloud/owner/x.md、projects/y.md#L1），
    topic 用 `<user_id>:topic:<主题>`。
    校验（不合规一律拒并给可读报错）：① relation 在词表内；② 两端都能解析且**库内存在**
    （禁悬空）；③ depends-on 两端必须都是 task（指向 automation 等会永久 blocked）。
    重复建边只更新 weight/时间，不新增行。
    """
    try:
        user = _need_user()
        return _rel_link_svc(user["id"], relation, src, dst, weight)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def rel_update(src: str, dst: str, relation: str = "", new_relation: str = "",
               weight: int | None = None) -> dict[str, Any]:
    """改实体关系边（写，t-20261202-6b2333）：只改 relation / weight，端点不可变。

    要换端点请 rel_unlink + rel_link。relation 用于定位这条边（留空=取这对端点最近一条）。
    new_relation 给了会重跑校验（词表 + depends-on 两端是任务 + 两端库内存在）；
    weight 范围 0..10。返回 before/after 便于核对。
    """
    try:
        user = _need_user()
        return _rel_update_svc(user["id"], src, dst, relation=relation,
                               new_relation=new_relation, weight=weight)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def rel_unlink(src: str, dst: str, relation: str = "") -> dict[str, Any]:
    """删实体关系边（写，t-20261202-34da4e）：relation 留空=删这对节点间所有 relation。"""
    try:
        user = _need_user()
        return _rel_unlink_svc(user["id"], src, dst, relation)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def rel_list(node_id: str = "", relation: str = "", limit: int = 50,
             src: str = "", dst: str = "") -> dict[str, Any]:
    """列实体关系边（只读，t-20261202-34da4e；过滤扩展 t-20261202-6b2333）。

    过滤：node_id（任一端）、src、dst、relation，可组合；limit 上限 500。
    """
    try:
        user = _need_user()
        return _rel_list_svc(user["id"], node_id=node_id, relation=relation, limit=limit,
                             src=src, dst=dst)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def remember(text: str, kind: str = "event", title: str = "", topics: str = "",
             source: str = "", anchor: str = "", supersedes: str = "",
             force_new: bool = False, priority: int | None = None,
             pin: bool | None = None, project: str = "",
             mandatory: bool | None = None, review_on: str = "") -> dict[str, Any]:
    """【做完必须写回】Save one memory/decision for the current user. Returns the new path/id.

    做事顺序的最后一步：执行完把结论写回（decision/rule，正文必须带出处），
    再更新事项状态；不写回等于这轮没发生。
    写入前先做 Observation 判定（2026-11-18，用户定），返回的 observation.action 就是处置：
      create   新事项 → 新建一行
      evidence 同一条事实 → 只补 evidence，不新增行
      update   更正/状态变化 → 新建一行并把旧行置 superseded（supersedes 显式传，或正文带「改成/更正/推翻」自动判）
      noop     没有值得补充的内容 → 保持不变
    anchor 写来源锚点（文件:行号 / session id / 命令原文）；source 写来源类型（session/file/url）。

    kind=rule 是流程铁律；kind=redline 是硬边界（默认 priority=100 / pin，gate 无条件注入）；
    kind=postmortem 是事故复盘（自动入库、可搜、不注入 gate）。
    mandatory=true（仅 rule/redline 有效）：强制规则——gate 每轮必注，**不占注入名额、不会被淹没**。
    supersedes=<旧条 path>：显式接替旧版（版本链闭合，旧条从检索面隐去）；正文像更正却没传时
    返回 version.warning，只提醒不代你做决定。
    review_on=YYYY-MM-DD：这条什么时候要复审（夜里巡检会列出到期项），规则类建议按季度给。
    """
    try:
        user = _need_user()
        return service.remember(user["id"], text, kind=kind, title=title, topics=topics,
                                source=source, anchor=anchor, supersedes=supersedes,
                                force_new=force_new, priority=priority,
                                pin=pin, project=project, mandatory=mandatory,
                                review_on=review_on)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def stats() -> dict[str, Any]:
    """Per-user document/conversation counts, tools used, and kinds. Unknown metrics are null."""
    try:
        user = _need_user()
        return service.stats(user["id"])
    except Exception as e:
        return {"error": str(e)}


@mcp.tool
def whoami() -> dict[str, Any]:
    """Return the user resolved from the API key."""
    try:
        user = _need_user()
        return service.whoami(user["id"])
    except Exception as e:
        return {"error": str(e)}


@mcp.tool
def help(topic: str = "") -> dict[str, Any]:
    """工具选型引导：不知道用 search / conv_search / conv_get 哪个时先调它。

    topic 可选 search/conversation/write/review/rule/collab/archive/ask/state/idea/todo；留空返回全量。
    """
    try:
        return service.help_text(topic)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def capabilities() -> dict[str, Any]:
    """返回服务能力清单（工具、检索链路、身份口径），给客户端做选型。"""
    try:
        return service.capabilities()
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def doc_get(doc_id: str, max_chars: int = 20000) -> dict[str, Any]:
    """Read one memory's full body by path (search only returns a snippet)."""
    try:
        user = _need_user()
        return service.doc_get(user["id"], doc_id, max_chars=max_chars)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def review(doc_id: str, decision: str = "pass", reason: str = "") -> dict[str, Any]:
    """AI 自审一条待审记忆：pass 转正 / reject 打回 / force 跳过检查（须 reason）。"""
    try:
        user = _need_user()
        return service.review(user["id"], doc_id, decision, reason, "ai")
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def rule_set(doc_id: str, priority: int | None = None, pinned: bool | None = None,
             project: str | None = None, topics: str | None = None,
             note: str = "") -> dict[str, Any]:
    """AI 把已存在的记忆提权成规则：调 priority/pin/project/topics，写入规则层。"""
    try:
        user = _need_user()
        return service.rule_set(user["id"], doc_id, priority=priority, pinned=pinned,
                                project=project, topics=topics, note=note)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def rule_list(include_all: bool = False) -> dict[str, Any]:
    """列出当前用户生效的规则/权重（include_all=true 连未批准的一起看）。"""
    try:
        user = _need_user()
        return service.rule_list(user["id"], include_all=include_all)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.custom_route("/health", methods=["GET"])
async def health(_: Request) -> JSONResponse:
    # 2026-11-26 定：绑到非回环地址时，/health 必须一眼看出 bind=non-loopback，
    # 不要让人再去 netstat 或翻日志才发现自己把库暴露到网段上了。
    #
    # 2026-11-27 补（容器化后）：容器内必须听 0.0.0.0，但暴露面由 compose 的 ports
    # 收口（只发布 127.0.0.1）。所以「听在哪」与「露在哪」分开报：bind 给第三种值
    # `container`，另加 in_container / exposed 两个字段；监控应判 exposed，不要只判 bind。
    _loopback = HOST in ("127.0.0.1", "localhost", "::1", "localhost.localdomain")
    if _loopback:
        _bind = "loopback"
        _exposed = "loopback"
    elif BIND_IN_CONTAINER:
        _bind = "container"
        _exposed = "loopback (compose ports)"
    else:
        _bind = "non-loopback"
        _exposed = "network"
    return JSONResponse({
        "ok": True,
        "service": "dsh-zhishu-memory",
        "require_key": REQUIRE_KEY,
        "bind": _bind,
        "host": HOST,
        "in_container": bool(BIND_IN_CONTAINER),
        "exposed": _exposed,
        "container": CONTAINER_NAME,
        "image": IMAGE_TAG,
        # 当天三类请求计数：no_key > 0 就是有人绕过了 key（2026-11-26 审计缺口②）。
        "auth_today": service.auth_counts(),
        # 当天 gate 的降级比例（2026-11-30 定）：>5% 且样本 ≥20 时 alert=true。
        "gate_partial_today": service.partial_stats(),
    })


@mcp.custom_route("/healthz", methods=["GET"])
async def healthz(_: Request) -> JSONResponse:
    # 探活快路径：不读库、不折叠规则层、不解析 issues.jsonl（WO-F12 的第②条动作）。
    # 只回答「进程活着 + 我是哪个镜像」，给 nginx / 编排 / 夜间巡检用；深度自检走 /health。
    return JSONResponse({"ok": True, "container": CONTAINER_NAME, "image": IMAGE_TAG})


# 只读控制台：同源挂在服务端口（/console + /console/api/*）。
# 2026-11-17 用户定：控制台是服务自带的独立 HTML 页，不嵌 DSH、不另起端口。
from .console import register_console  # noqa: E402  （放在 mcp 实例之后，避免循环导入）
from .console import _rows  # noqa: E402  （run_log_list 只读查询）

register_console(mcp)

# 上下文编排接口（/context/plan）：和 /gate 是两件事——gate 往外找记忆，这个往内裁历史。
from .context_plan import register_context  # noqa: E402

register_context(mcp)

# 任务看板（/console/api/tasks*）：审计整改拆成的最小点卡片，四栏状态写回 mem.task_board。
# 2026-11-28 用户批红：新建表 + 看板类端点；GET 与现 7 页一致无鉴权，两个写端点带 x-review-token。
from .task_board import register_task_board  # noqa: E402

register_task_board(mcp)

# 管理面登录（/console/api/login|logout|auth-status）：2026-11-28 用户定「先加登录，暴露面保持本机」。
# 拦截在 run.py 的 ConsoleAuthMiddleware（一处管全部 /console/api/*），这里只挂登录三件。
from .console_auth import register_console_auth  # noqa: E402

register_console_auth(mcp)

# 预设在线管理（/console/api/presets*）：2026-11-29 用户定「预设不住本地文件，住 PG，面板在线改」。
# 种子 tools/preset_seed.py，分发 install/init.sql（tools/build_init_sql.py 导出）。
from .presets import register_presets  # noqa: E402

register_presets(mcp)

# API Key 页面管理（/console/api/keys*）：2026-12-01 用户定「key 收归只能在页面生成，
# 新 key 存明文供眼睛查看，配套 MEM_REQUIRE_KEY=1 让无 key 的 MCP 调用报错（有日志有审计）」。
from .keys_console import register_keys_console  # noqa: E402

register_keys_console(mcp)

# Skill 库（/console/api/skills* + MCP skill_* 工具）：2026-12-01 用户定
# 「AI 时代 skill 是核心资产，值得单独建表，长期维护、按需加载、命中可复盘」。
# 分两层：list/recall 只出元数据（不占上下文），get 才取正文（按需加载）。
from .skills import register_skills  # noqa: E402
from .skills_mcp import register_skills_tools  # noqa: E402

register_skills(mcp)
register_skills_tools(mcp, _need_user)

# 决策请示台账（/console/api/asks*）：2026-11-29 用户定「请示进看板『等你处理』，
# 选 A/B/C/D 或写批注，点确认即入库；AI 在聊天窗口外也要接到答复」。
from .asks import register_asks, register_asks_tools  # noqa: E402

register_asks(mcp)
register_asks_tools(mcp, _need_user)

# 工作模式（t-20261207-63bca4，2026-12-07 账号主定「自由模式/决策模式」，
# 规则 cloud/owner/20261207-66a66295.md）：单一真源 mem.item_state(subject_type='work_mode')，
# 提供 MCP 读写口 work_mode_get/set + REST 镜像 /console/api/work-mode（面板模式条 M2 用）。
# ask 侧 free 不阻塞的字段补在 app/asks.py:create_ask（复用本模块的 annotate_ask）。
from .work_mode import register_work_mode, register_work_mode_tools  # noqa: E402

register_work_mode(mcp)
register_work_mode_tools(mcp, _need_user)

# 多 AI 协作指挥台（/console/api/collab*）：2026-12-01 用户定
# 「AI 画像与派单优先级 + 动作黑白名单 + 系统通知全部住库、面板在线维护」。
# 不设固定主控：派单按 roster.preferred_order + 能力匹配；动手前查 /collab/rules/check。
from .collab import register_collab  # noqa: E402
from .org_supply import register_org_supply  # noqa: E402
from .agent_jobs_api import register_agent_jobs  # noqa: E402

register_collab(mcp)


# 组织体系（/console/api/org*）：2026-12-01 用户拍板「全部执行」
# 供应商/模型供应链 + 岗位与任职切换；api_key 入库但全链路掩码。
register_org_supply(mcp)


# 智能体工作队列（/console/api/agent*，A3）：四态列表 + 统计 + 重试/跳过/接管。
register_agent_jobs(mcp)


# 流水线（/console/api/pipeline*，t-20261208-3513f0 P1）：摘要/向量两条流水线的
# 配置（prompt_template）+ 进度（agent_job 按 recipe_key 聚合）+ 日志 + 单批触发 + pause。
from .pipeline_api import register_pipeline  # noqa: E402

register_pipeline(mcp)


# 预删除台账（/console/api/sysdelete*）：候选列表 + 对象全量快照 + 确认删除/保留。
from .sys_delete_api import register_sys_delete, register_rsi  # noqa: E402

register_sys_delete(mcp)

# RSI 飞轮只读接口（/console/api/rsi/*）：指标趋势 + 行动项列表。
register_rsi(mcp)


# 归档与作废面（t-20261202-7f6baa 后续，2026-12-02 用户授权）：
# 聊天原文冷热分层（archive_move/rollback/status/log）+ 内容作废/恢复
# （content_void/recover）。旧边界「创建不上 MCP」作废，理由见 docs/MCP-TOOL-AUDIT.md。
from .archive_tools import register_archive_tools  # noqa: E402

register_archive_tools(mcp)

# 会话维护面（2026-12-09）：妙手会话采集 conv_sync_catpaw、逐会话 AI 摘要
# conv_summarize_once / conv_summarize_next（一次一条，不做批量）、欠账 conv_backlog。
# 由来：审计发现妙手全部会话都没进会话记录/摘要，需要补录并可持续增量。
from .conv_tools import register_conv_tools  # noqa: E402

register_conv_tools(mcp)

# 岗位管理（t-20261202-e593ad）：agent_post_list/get/save/update/disable，
# 互斥冲突服务层预检 + DB 唯一索引双保险。
from .post_tools import register_post_tools  # noqa: E402

register_post_tools(mcp)

# 交接包（t-20261202-250fe4）：handover_get/refresh，按岗位聚合生成
from .handover_tools import register_handover_tools  # noqa: E402

register_handover_tools(mcp)

# 流程（t-20261202-808f66）：flow_list/get/nodes，只读 mem.flow_process/node/edge
from .flow_tools import register_flow_tools  # noqa: E402

register_flow_tools(mcp)

# 测试报告（t-20261202-22d80f）：test_report_save/get/list
from .test_report_tools import register_test_report_tools  # noqa: E402

register_test_report_tools(mcp)

# 回收站（t-20261202-a8ddbf）：候选扫描 / 软删 / 还原 / 彻底删除。
# 复用 supersede + mem.item_state + mem.tombstone + task_board.audit，不另起平行机制。
from .trash_routes import register_trash  # noqa: E402

register_trash(mcp)

# 写回缺口上报（t-20261202-82323c）：pi 插件在轮末/会话收尾上报未写回，
# 落 mem.task_event（action=writeback_missing），供面板/收尾核查。
from .writeback_routes import register_writeback  # noqa: E402

register_writeback(mcp)

# 协作任务 MCP 工具（t-20261201-3722ba，2026-12-01 用户定）：
# 让任意接了本 MCP 的 AI 一步看到待办任务、认领、续心跳、收口，不用手写 curl。
# 复用 collab.py 现有 task_list/claim/heartbeat/finish，不新造状态机、不复制状态逻辑。
# 2026-12-02 扩面（用户授权）：加 collab_task_register（复用 task_create，只登记不派单）；
# 派单 dispatch / 删除任务 / sweep 仍走 console API，不在这里开写面。
# 鉴权口径：user_id 由 x-api-key 解析（_need_user）；ai_id 由调用方自报（执行 AI 自己的
# id，如 paseo-pi），与 REST /console/api/collab/task/* 的 body 同名字段一致。
from .collab import (claim, depends_on, finish, heartbeat, progress,
                     rel_link as _rel_link_svc, rel_list as _rel_list_svc,
                     rel_unlink as _rel_unlink_svc, rel_update as _rel_update_svc,
                     review_reject as _review_reject_svc,
                     task_create, task_get as _task_get_svc, task_context as _task_context_svc,
                     task_list, task_update as _task_update_svc,
                     tasks_detail as _tasks_detail_svc,
                     validate_card_brief,
                     _coerce_struct as _coerce_struct_svc)  # noqa: E402
_doc_list_fn = service.doc_list
_search_svc = service.search


@mcp.tool
def collab_task_list(state: str = "", limit: int = 100, sort: str = "roi",
                     quadrant: str = "", parent_card: str = "") -> dict[str, Any]:
    """列出当前用户的协作任务（只读）。

    用途：开工前先看有没有派给我的活；state 可传 pending/dispatched/claimed/
    running/done/escalated 过滤，留空=全部；limit 1~500。
    排序（t-20261202-90f149）：sort=roi（默认，roi_score 降序、created_at 升序）
    或 deadline；quadrant=Q1/Q2/Q3/Q4 过滤（四象限口径 cloud/owner/roi-model-20261202.md）。
    任务树（t-20261202-a79486）：parent_card=父任务 id（传父=只拉该父的子级，
    树视图逐层懒加载用；不传=根级全量）。
    返回 {"ok": true, "tasks": [...]}，每行含 id/title/state/ai_id/deadline/
    roi_score/quadrant/parent_card 等。
    边界：只读，不改任何状态；创建/删除任务不走这里（走 console API）。
    鉴权：user_id 由 x-api-key 解析；本工具不带 ai_id。
    """
    try:
        user = _need_user()
        if quadrant and quadrant not in ("Q1", "Q2", "Q3", "Q4"):
            return {"ok": False, "error": "quadrant 只能是 Q1/Q2/Q3/Q4"}
        if sort not in ("roi", "deadline"):
            return {"ok": False, "error": "sort 只能是 roi 或 deadline"}
        return task_list(state=state, limit=limit, sort=sort, quadrant=quadrant,
                         parent_card=parent_card, user_id=user["id"])
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def collab_task_claim(task_id: str, ai_id: str, via: str = "",
                     model: str = "", vendor: str = "", tool: str = "",
                     force: bool = False) -> dict[str, Any]:
    """认领协作任务（写操作，原子防重 + 依赖前置校验）。

    用途：开工前立刻认领，把自己设为执行方：state=claimed、ai_id=我、
    claimed_at/heartbeat_at=now，并写 claim 事件 + run_log claim 行。
    传 via（mcp/cli/http/panel/system）+ model/vendor/tool（执行画像，缺省取
    ai_roster），日志可回答「哪个模型/哪个AI/什么时间/执行方式」。
    依赖（t-20261202-b2f346）：任一 depends-on 前置非 done → 拒绝并提示前置 id
    （run_log 记 blocked 行）；force=true 应急旁路，记 claim_forced 行。
    边界：只认领，不创建/删除任务；已被认领/进行中的任务重复认领会被拒
    （数据库层条件更新 + rowcount 判定，不覆盖）。
    鉴权：user_id 由 x-api-key 解析；ai_id 由调用方自报（执行 AI 的 id）。
    """
    try:
        user = _need_user()
        return claim(task_id, ai_id, user_id=user["id"], via=via,
                     model=model, vendor=vendor, tool=tool, force=force)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def task_deps(task_id: str) -> dict[str, Any]:
    """列任务依赖（只读，t-20261202-b2f346）。

    用途：开工前看这张卡的前置（depends-on，全部 done 才可认领）与后续
    （blocks，哪些卡依赖它）及各自 state。blocked=true 表示前置未解除。
    口径：mem.edge relation='depends-on'（A depends-on B = B done 后才能 claim A）；
    并行=无边；done 才算解除，blocked/escalated 不算（t-20261202-7169f3）。
    鉴权：user_id 由 x-api-key 解析。
    """
    try:
        user = _need_user()
        return {"ok": True, **depends_on(task_id, user["id"])}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def collab_task_heartbeat(task_id: str, ai_id: str = "", note: str = "",
                          via: str = "") -> dict[str, Any]:
    """给正在执行的任务续心跳（写操作，归属校验）。

    用途：每完成一个阶段性动作调一次：state 置 running、heartbeat_at=now，
    防超时改派；note 写清做到哪了（≤200 字，进 run_log）。非本 AI 发心跳
    会被拒（归属校验）；任务不在 claimed/running 状态也会拒。
    鉴权：user_id 由 x-api-key 解析；ai_id 自报（缺省回落任务上记录的 ai_id）。
    """
    try:
        user = _need_user()
        return heartbeat(task_id, ai_id, note, user_id=user["id"], via=via)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def collab_task_finish(task_id: str, ok: bool = True, anchor: str = "", msg: str = "",
                       ai_id: str = "", via: str = "", run_id: str = "",
                       done_items: str = "", undone_items: str = "",
                       acceptance_result: str = "", force: bool = False) -> dict[str, Any]:
    """收口协作任务（写操作，ok=true 置 done / ok=false 走失败改派）。

    用途：干完活必须调：ok=true 时 state=done、finished_at=now、anchor 记产物
    出处（文件:行号，≤300 字）；done_items/undone_items/acceptance_result 推荐传
    JSON 字符串（完成项/未完成项/验收结果，进 run_log）；**传纯文本也容错**
    （自动包成 [...] / {"text": ...}，不再整单失败，t-20261207-1a0c21）；
    ok=false 时按 handoff 走失败改派/升级（attempt+1，超限转人工并弹窗）。非本 AI 收口会被拒。
    主控强制收口（t-20261209-87167d）：force=true 仅 owner 可用——执行方失联
    （卡挂 dispatched/claimed）但工作已完成时直接置 done，run_log 事件
    force_close（reason 写 msg）。
    鉴权：user_id 由 x-api-key 解析；ai_id 自报（缺省回落任务记录的 ai_id）。
    """
    try:
        user = _need_user()
        # 容错（t-20261207-1a0c21）：纯文本/半截 JSON 不再整单失败——
        # 解析不了就包成 [文本] / {"text": 文本}，由 collab._coerce_struct 统一兜底。
        acc = _coerce_struct_svc(acceptance_result)
        d = _coerce_struct_svc(done_items, as_list=True)
        u = _coerce_struct_svc(undone_items, as_list=True)
        return finish(task_id, ok=ok, anchor=anchor, msg=msg, ai_id=ai_id, user_id=user["id"],
                      via=via, run_id=run_id, done_items=d, undone_items=u,
                      acceptance_result=acc, force=force)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def collab_task_review_reject(task_id: str, reviewer_ai: str, reason: str,
                              evidence: str = "", via: str = "mcp") -> dict[str, Any]:
    """验收打回（写操作）：独立验收方判卡不通过 → 写 audit_reject + 生成修复子卡。

    用途：验收方（roster role=reviewer，ai_id 必须 ≠ 执行方）复核后判定不达标时调用。
    动作：① run_log 记 audit_reject；② 生成 parent_card=被验收卡的修复子卡；
    ③ 原卡置 escalated（done 也会被打回，杜绝自验自结）。同一验收方重复打回会幂等返回既有子卡。
    鉴权：user_id 由 x-api-key 解析。
    """
    try:
        user = _need_user()
        return _review_reject_svc(task_id, reviewer_ai=reviewer_ai, reason=reason,
                                  evidence=evidence, user_id=user["id"], via=via)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def run_log_list(task_id: str = "", limit: int = 100) -> dict[str, Any]:
    """任务执行日志（只读）：按任务时间线展示 run_log（时间/AI/模型/工具/完成项/
    未完成项/验收结果）。task_id 留空=最近日志；limit 1~500。"""
    try:
        user = _need_user()
        lim = max(1, min(int(limit), 500))
        if task_id:
            rows = _rows(
                """select id, task_id, run_id, seq, ai_id, model, vendor, tool, via, event,
                          state_before, state_after, done_items, undone_items,
                          acceptance_result, anchor, note, started_at, ended_at
                     from mem.task_run_log where user_id=%s and task_id=%s
                     order by id asc limit %s""",
                (user["id"], task_id, lim))
        else:
            rows = _rows(
                """select id, task_id, run_id, seq, ai_id, model, vendor, tool, via, event,
                          state_before, state_after, done_items, undone_items,
                          acceptance_result, anchor, note, started_at, ended_at
                     from mem.task_run_log where user_id=%s
                     order by id desc limit %s""",
                (user["id"], lim))
        return {"ok": True, "logs": rows}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def collab_task_progress(task_id: str, ai_id: str = "", done_items: str = "",
                         undone_items: str = "", note: str = "") -> dict[str, Any]:
    """过程进度上报（写操作，归属校验）：追加 run_log progress 行。

    用途：完成一个阶段性动作后报进度：done_items/undone_items 传 JSON 字符串
    （完成项/未完成项数组），note 写进展。非本 AI 报进度会被拒。
    鉴权：user_id 由 x-api-key 解析；ai_id 自报（缺省回落任务记录的 ai_id）。
    """
    try:
        user = _need_user()
        d = _coerce_struct_svc(done_items, as_list=True)
        u = _coerce_struct_svc(undone_items, as_list=True)
        return progress(task_id, ai_id, done_items=d, undone_items=u, note=note,
                        user_id=user["id"])
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def collab_task_register(title: str, capability: str = "", requirement: str = "",
                         brief_json: str = "", deadline: str = "",
                         want_ai: str = "", want_post: str = "",
                         importance: int = 0, urgency: int = 0,
                         parent_card: str = "") -> dict[str, Any]:
    """登记一条协作任务（写操作，复用 collab.task_create，不新造状态机）。

    用途：把「0 上下文可执行」的任务交给通道 AI：title=任务名；capability=能力标签
    （如 code/doc/research）；requirement=一句话要求；brief_json=交底包 JSON 字符串
    （{background,constraints[],do[],dont[],acceptance[],handoff_hint}）；
    deadline=ISO 时间串。
    want_post=承接职能角色（mem.post.id，如 post:java-backend）——任务卡表达
    「以什么身份干」（t-20261202-54432b）；want_ai=承接工具通道（ai_roster.id），
    表达「用什么工具干」。派单解析 want_post→post.bound_tool→回退 want_ai→自动选；
    回执附角色前提块（协议 v1：身份声明→清场→重载→自检），可直接粘进转发话术。
    四象限（t-20261202-90f149）：importance/urgency（1-5）必填其一成对传入，
    缺省会走启发式初值并回 heuristics=true 提示复核；算分口径 cloud/owner/roi-model-20261202.md。
    任务树（t-20261202-a79486）：parent_card=父任务 id（分组卡 kind=group 或子任务），
    挂父后即进入树视图；不传=根级。
    边界：只登记，不派单（派单是 dispatch，仍走 console/自动主控）；不删除任务。
    鉴权：user_id 由 x-api-key 解析。
    """
    try:
        user = _need_user()
        brief: dict[str, Any] = {}
        if brief_json.strip():
            brief = json.loads(brief_json)
            if not isinstance(brief, dict):
                raise ValueError("brief_json 必须是 JSON 对象")
            # 模板 v1 必填（t-20261202-34da4e）：缺哪项就拒并指出，不静默放行。
            miss = validate_card_brief(brief)
            if miss:
                return {"ok": False, "error": "任务卡模板 v1 缺项：" + ",".join(miss),
                        "missing": miss}
        if (importance and not urgency) or (urgency and not importance):
            return {"ok": False,
                    "error": "importance/urgency 必须成对传入（1-5）；缺省请两个都不传（走启发式）"}
        if importance and not (1 <= importance <= 5):
            return {"ok": False, "error": "importance 必须在 1-5"}
        if urgency and not (1 <= urgency <= 5):
            return {"ok": False, "error": "urgency 必须在 1-5"}
        return task_create(title=title, capability=capability, requirement=requirement,
                           brief=brief, deadline=deadline or None, want_ai=want_ai,
                           want_post=want_post,
                           importance=importance, urgency=urgency,
                           parent_card=parent_card or None, user_id=user["id"])
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def collab_task_update(task_id: str, importance: int = 0, urgency: int = 0,
                       deadline: str = "", title: str = "", note: str = "") -> dict[str, Any]:
    """修改任务元信息（写，t-20261202-892b04）：importance/urgency 改完立即重算
    roi_score/quadrant 并刷 updated_at，两列表顺序即时反映。0/空=不改该项。"""
    try:
        user = _need_user()
        return _task_update_svc(task_id,
                                importance=int(importance) if importance else None,
                                urgency=int(urgency) if urgency else None,
                                deadline=deadline or None, title=title, note=note,
                                ai_id=str(user["id"]), user_id=user["id"])
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def collab_tasks_detail(limit: int = 100, sort: str = "roi",
                        state: str = "") -> dict[str, Any]:
    """任务列表+最近执行摘要（只读，t-20261202-892b04）：sort=roi（默认）/updated/deadline。"""
    try:
        user = _need_user()
        if sort not in ("roi", "updated", "deadline"):
            return {"ok": False, "error": "sort 只能是 roi/updated/deadline"}
        return _tasks_detail_svc(limit=limit, user_id=user["id"], sort=sort, state=state)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def collab_task_get(task_id: str) -> dict[str, Any]:
    """单卡详情一步取回（只读，t-20261202-22a75d）：新开会话不用人复述任务。

    一次返回 mem.collab_task 整行（含 brief 交底包/acceptance/writeback 口径）
    + 岗位画像（post_name/bound_tool/duties/context_pack_path）+ 最近 8 条 run_log
    + 依赖（depends_on/blocks/pending_deps/blocked）。
    边界：只读，不改状态；**不展开关联文档正文**（要文档用 task_context）。
    task_id 带不带 task: 前缀都认。
    """
    try:
        user = _need_user()
        if not (task_id or "").strip():
            return {"ok": False, "error": "task_id 必填"}
        return _task_get_svc(task_id, user_id=user["id"])
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def task_context(task_id: str, body_chars: int = 1200,
                 max_docs: int = 8) -> dict[str, Any]:
    """任务详情 + 关联文档展开（只读，t-20261202-22a75d）。

    在 collab_task_get 基础上把 mem.edge 里挂到本任务的节点解析成实体，命中的
    mem.doc 取「标题 + 正文摘要 + relation/direction」。
    防撑爆：每篇正文最多 body_chars（默认 1200，封顶 8000），最多 max_docs 篇
    （默认 8，封顶 20）；超出的只给 path（skipped_doc_paths）并在 truncated=true
    标注。budget 字段回显实际口径与总字符数，便于判断要不要再取。
    边界：只读；不写库；只要路径不要正文时看 related_nodes/edges 即可。
    """
    try:
        user = _need_user()
        if not (task_id or "").strip():
            return {"ok": False, "error": "task_id 必填"}
        return _task_context_svc(task_id, user_id=user["id"],
                                  body_chars=body_chars, max_docs=max_docs)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.custom_route("/search", methods=["GET"])
async def http_search(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    q = request.query_params.get("q", "")
    scope = request.query_params.get("scope", "auto")
    try:
        limit = _qint(request, "limit", 10, lo=1)
    except _ParamError as e:
        return _fail(e)
    # include_history：版本管理 B 档的「把被接替的旧条放回来」，默认不出（2026-11-29）。
    hist = request.query_params.get("include_history", "") in ("1", "true", "True", "yes")
    return JSONResponse(await asyncio.to_thread(
        service.search, q, user["id"], limit, scope, False, True, hist))


@mcp.custom_route("/remember", methods=["POST"])
async def http_remember(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    body = await request.json()
    try:
        result = await asyncio.to_thread(
            service.remember,
            user["id"],
            str(body.get("text", "")),
            str(body.get("kind", "event")),
            str(body.get("title", "")),
            str(body.get("topics", "")),
            # Observation 写入判定要用的四个入参（2026-11-18）：
            # 漏传 source/anchor 会让「补证据」永远判成 noop，漏传 supersedes 会把「更正」降级成「补证据」。
            str(body.get("source", "")),
            str(body.get("anchor", "")),
            str(body.get("supersedes", "")),
            bool(body.get("force_new", False)),
            str(body.get("idem_key", "")),
            str(body.get("conversation_id", "")),
            # 2026-11-29 版本管理 B 档：review_on（复审到期日）也要能从 HTTP 侧传，
            # 否则只有 MCP 路线能记，夜里巡检看不到脚本写进来的到期日。
            review_on=str(body.get("review_on", "")),
        )
        return JSONResponse(result)
    except Exception as e:
        return _fail(e)


@mcp.custom_route("/stats", methods=["GET"])
async def http_stats(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    return JSONResponse(await asyncio.to_thread(service.stats, user["id"]))


@mcp.custom_route("/whoami", methods=["GET"])
async def http_whoami(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    out = await asyncio.to_thread(service.whoami, user["id"])
    # 2026-11-26 审计副总要求：回显命中 key 的 name 与 id 前缀（永不回显值），
    # 否则「哪把 key 采的这批数」只能靠调用方自报，不可审计。
    out["auth"] = "key" if user.get("key_id") else "default_user"
    out["key_name"] = user.get("key_name", "")
    out["key_id"] = user.get("key_id", "")
    return JSONResponse(out)


@mcp.tool
def idea_add(title: str, body: str = "", priority: int = 2, parent_id: str = "",
             source_ai: str = "", task_id: str = "", run_log_ref: str = "") -> dict[str, Any]:
    """Record an idea (status=open). 思路沉淀闭环：source_ai/task_id/run_log_ref
    标记来源（ai/任务卡/执行记录 seq）；body ≤200 字；重复仅 trgm 提示不硬拦。"""
    try:
        return service.idea_add(_need_user()["id"], title, body, priority, parent_id,
                               source_ai, task_id, run_log_ref)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def idea_list(status: str = "", limit: int = 50, task_id: str = "",
              source_ai: str = "") -> dict[str, Any]:
    """List ideas, optionally by status / task_id / source_ai (思路沉淀闭环)。"""
    try:
        return service.idea_list(_need_user()["id"], status, limit, task_id, source_ai)
    except Exception as e:
        return {"error": str(e), "ideas": []}


@mcp.tool
def idea_breakdown(idea_id: str, steps: list[str]) -> dict[str, Any]:
    """Append breakdown steps to an idea and move it to planned."""
    try:
        return service.idea_breakdown(_need_user()["id"], idea_id, steps)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def idea_decide(idea_id: str, decision: str, status: str = "planned") -> dict[str, Any]:
    """Record the user's decision for an idea; status planned/executing/review/done."""
    try:
        return service.idea_decide(_need_user()["id"], idea_id, decision, status)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def idea_update(idea_id: str, status: str) -> dict[str, Any]:
    """Move an idea to another status."""
    try:
        return service.idea_update(_need_user()["id"], idea_id, status)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def idea_steps(idea_id: str) -> dict[str, Any]:
    """List breakdown steps for one idea."""
    try:
        return service.idea_steps(_need_user()["id"], idea_id)
    except Exception as e:
        return {"error": str(e), "steps": []}


@mcp.tool
def idea_to_todos(idea_id: str) -> dict[str, Any]:
    """Turn pending idea steps into todos."""
    try:
        return service.idea_to_todos(_need_user()["id"], idea_id)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def todo_add(title: str, detail: str = "", due_at: str = "", priority: int = 2, project: str = "", source: str = "", owner: str = "human") -> dict[str, Any]:
    """Add a todo. due_at is ISO time, e.g. 2026-11-14T09:00:00+08:00.

    owner: human=用户本人（默认），agent=某个 bot 名。扫描器入池用 agent。
    """
    try:
        return service.todo_add(_need_user()["id"], title, detail, due_at, priority, project, source, owner)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def todo_list(status: str = "", limit: int = 50) -> dict[str, Any]:
    """List todos, optionally by status (pending/doing/done/canceled)."""
    try:
        return service.todo_list(_need_user()["id"], status, limit)
    except Exception as e:
        return {"error": str(e), "todos": []}


@mcp.tool
def todo_update(todo_id: str, status: str = "", title: str = "", detail: str = "",
                due_at: str = "", priority: int | None = None, project: str = "") -> dict[str, Any]:
    """Update a todo: status/title/detail/due_at/priority/project."""
    try:
        return service.todo_update(_need_user()["id"], todo_id, status, title, detail, due_at, priority, project)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def ledger_add(amount: float, note: str = "", category: str = "", occurred_at: str = "",
               merchant: str = "", currency: str = "CNY", source: str = "") -> dict[str, Any]:
    """Record an expense/income. amount can be negative for refunds; occurred_at is ISO time."""
    try:
        return service.ledger_add(_need_user()["id"], amount, note, category, occurred_at, merchant, currency, source)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def ledger_list(since: str = "", until: str = "", limit: int = 50) -> dict[str, Any]:
    """List ledger entries, newest first."""
    try:
        return service.ledger_list(_need_user()["id"], since, until, limit)
    except Exception as e:
        return {"error": str(e), "entries": []}


@mcp.tool
def ledger_summary(period: str = "today") -> dict[str, Any]:
    """Sum expenses for today/month/all, with category breakdown."""
    try:
        return service.ledger_summary(_need_user()["id"], period)
    except Exception as e:
        return {"error": str(e)}


@mcp.tool
def related(node_id: str, depth: int = 1, limit: int = 20) -> dict[str, Any]:
    """Permission-aware related nodes (article/book/resource/personal doc)."""
    try:
        return service.related(_need_user()["id"], node_id, depth, limit)
    except Exception as e:
        return {"error": str(e), "related": []}


@mcp.custom_route("/related", methods=["GET"])
async def http_related(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    node_id = request.query_params.get("id", "")
    try:
        depth = _qint(request, "depth", 1, lo=1)
        limit = _qint(request, "limit", 20, lo=1)
    except _ParamError as e:
        return _fail(e)
    return JSONResponse(await asyncio.to_thread(service.related, user["id"], node_id, depth, limit))


@mcp.tool
def me_entitlements() -> dict[str, Any]:
    """Current user's plan, capabilities, quotas and expiry."""
    try:
        return service.entitlements(_need_user()["id"])
    except Exception as e:
        return {"error": str(e)}


@mcp.tool
def check_access(content_type: str, content_id: str, region: str = "") -> dict[str, Any]:
    """Check whether the current user may view a content item; returns reason/upgrade."""
    try:
        return service.check_access(_need_user()["id"], content_type, content_id, region)
    except Exception as e:
        return {"allowed": False, "error": str(e)}


@mcp.tool
def consume(metric: str, amount: int = 1) -> dict[str, Any]:
    """Atomically consume one quota (search/ai_chat/download/article_read)."""
    try:
        return service.consume(_need_user()["id"], metric, amount)
    except Exception as e:
        return {"allowed": False, "error": str(e)}


@mcp.custom_route("/me/entitlements", methods=["GET"])
async def http_entitlements(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    return JSONResponse(await asyncio.to_thread(service.entitlements, user["id"]))


@mcp.custom_route("/access/check", methods=["GET"])
async def http_access(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    return JSONResponse(await asyncio.to_thread(
        service.check_access, user["id"],
        request.query_params.get("content_type", ""),
        request.query_params.get("content_id", ""),
        request.query_params.get("region", ""),
    ))


@mcp.custom_route("/usage/consume", methods=["POST"])
async def http_consume(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    body = await request.json()
    return JSONResponse(await asyncio.to_thread(
        service.consume, user["id"], str(body.get("metric", "")), int(body.get("amount", 1)),
    ))


# MCP 下架：queue/prompt 属于工作台/采集管线，不属于 AI 检索面；函数与 REST 保留。
def queue_add(source_type: str, source_id: str, title: str, summary: str = "",
              priority: int = 2, tags: list[str] | None = None) -> dict[str, Any]:
    """Add one item to the unified ingestion queue (x_post/cms_resource/article/book/conversation/doc)."""
    try:
        return service.queue_add(_need_user()["id"], source_type, source_id, title, summary, priority, tags)
    except Exception as e:
        return {"ok": False, "error": str(e)}


# MCP 下架：queue/prompt 属于工作台/采集管线，不属于 AI 检索面；函数与 REST 保留。
def queue_list(status: str = "", source_type: str = "", limit: int = 50) -> dict[str, Any]:
    """List queue items; status pending/processing/ready/failed/skipped/canceled."""
    try:
        return service.queue_list(_need_user()["id"], status, source_type, limit)
    except Exception as e:
        return {"error": str(e), "items": []}


# MCP 下架：queue/prompt 属于工作台/采集管线，不属于 AI 检索面；函数与 REST 保留。
def queue_update(item_id: str, status: str = "", priority: int | None = None) -> dict[str, Any]:
    """Change queue status or priority (1 highest, 5 lowest; cancel with status=canceled)."""
    try:
        return service.queue_update(_need_user()["id"], item_id, status, priority)
    except Exception as e:
        return {"ok": False, "error": str(e)}


# MCP 下架：queue/prompt 属于工作台/采集管线，不属于 AI 检索面；函数与 REST 保留。
def queue_stats() -> dict[str, Any]:
    """Queue totals by status and source type."""
    try:
        return service.queue_stats(_need_user()["id"])
    except Exception as e:
        return {"error": str(e)}


@mcp.custom_route("/queue", methods=["GET"])
async def http_queue(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    try:
        limit = _qint(request, "limit", 50, lo=1)
    except _ParamError as e:
        return _fail(e)
    return JSONResponse(await asyncio.to_thread(
        service.queue_list, user["id"],
        request.query_params.get("status", ""),
        request.query_params.get("source_type", ""),
        limit,
    ))


@mcp.custom_route("/queue/add", methods=["POST"])
async def http_queue_add(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    body = await request.json()
    try:
        return JSONResponse(await asyncio.to_thread(
            service.queue_add, user["id"], str(body.get("source_type", "")),
            str(body.get("source_id", "")), str(body.get("title", "")),
            str(body.get("summary", "")), int(body.get("priority", 2)),
            body.get("tags") or None,
        ))
    except Exception as e:
        return _fail(e)


@mcp.custom_route("/queue/update", methods=["POST"])
async def http_queue_update(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    body = await request.json()
    priority = body.get("priority")
    try:
        return JSONResponse(await asyncio.to_thread(
            service.queue_update, user["id"], str(body.get("id", "")),
            str(body.get("status", "")), int(priority) if priority is not None else None,
        ))
    except Exception as e:
        return _fail(e)


@mcp.custom_route("/queue/stats", methods=["GET"])
async def http_queue_stats(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    return JSONResponse(await asyncio.to_thread(service.queue_stats, user["id"]))


# MCP 下架：queue/prompt 属于工作台/采集管线，不属于 AI 检索面；函数与 REST 保留。
def prompt_list(source_type: str = "") -> dict[str, Any]:
    """List extraction prompt templates, optionally by source type."""
    try:
        return service.prompt_list(source_type)
    except Exception as e:
        return {"error": str(e), "prompts": []}


# MCP 下架：queue/prompt 属于工作台/采集管线，不属于 AI 检索面；函数与 REST 保留。
def prompt_get(key: str, version: int | None = None) -> dict[str, Any]:
    """Read one extraction prompt template (latest version by default)."""
    try:
        return service.prompt_get(key, version)
    except Exception as e:
        return {"error": str(e)}


# MCP 下架：queue/prompt 属于工作台/采集管线，不属于 AI 检索面；函数与 REST 保留。
def prompt_upsert(key: str, source_type: str, title: str, description: str, template: str,
                  output_schema: dict[str, Any] | None = None, model: str = "",
                  temperature: float = 0.2, enabled: bool = True) -> dict[str, Any]:
    """Publish a new prompt template version; the previous version is disabled when enabled."""
    try:
        return service.prompt_upsert(key, source_type, title, description, template,
                                     output_schema, model, temperature, enabled)
    except Exception as e:
        return {"error": str(e)}


@mcp.custom_route("/prompts", methods=["GET"])
async def http_prompts(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    return JSONResponse(await asyncio.to_thread(
        service.prompt_list, request.query_params.get("source_type", "")))


@mcp.custom_route("/prompts/get", methods=["GET"])
async def http_prompt_get(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    version = request.query_params.get("version")
    try:
        return JSONResponse(await asyncio.to_thread(
            service.prompt_get, request.query_params.get("key", ""),
            int(version) if version else None))
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=404)


@mcp.custom_route("/prompts/upsert", methods=["POST"])
async def http_prompt_upsert(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    body = await request.json()
    try:
        return JSONResponse(await asyncio.to_thread(
            service.prompt_upsert, str(body.get("key", "")), str(body.get("source_type", "")),
            str(body.get("title", "")), str(body.get("description", "")),
            str(body.get("template", "")), body.get("output_schema") or {},
            str(body.get("model", "")), float(body.get("temperature", 0.2)),
            bool(body.get("enabled", True)),
        ))
    except Exception as e:
        return _fail(e)


@mcp.tool
def conv_list(since: str = "24h", until: str = "", source: str = "", limit: int = 50) -> dict[str, Any]:
    """List conversations by time window (since/until: 2h, today, ISO); newest first.

    每条带 last_synced_at / unreconciled / sync_status（live|reconciled）。
    """
    try:
        return service.conv_list(since, until, source, limit)
    except Exception as e:
        return {"error": str(e), "conversations": []}


@mcp.tool
def conv_search(keyword: str, conv_id: str = "", since: str = "", until: str = "",
                limit: int = 20, context: int = 1, max_chars: int = 400,
                max_total_chars: int = 24000, scope: str = "recent") -> dict[str, Any]:
    """Search inside conversation messages by keyword; returns seq/role/at/snippet/context/anchor.

    不知道在哪条会话时留空 conv_id；已知会话时传 conv_id 只搜这一条。
    context=命中前后各几条（0-3）。结果按 user_id 隔离，不跨用户。
    scope=recent（默认）只扫主表；scope=history 才查 12-05 之前的 back 历史段。
    """
    try:
        user = _need_user()
        return service.conv_search(keyword, conv_id=conv_id, since=since, until=until,
                                   limit=limit, context=context, user_id=user["id"],
                                   max_chars=max_chars, max_total_chars=max_total_chars,
                                   scope=scope)
    except Exception as e:
        return {"error": str(e), "matches": [], "conversations": []}


@mcp.tool
def conv_get(conv_id: str, since: str = "", until: str = "", limit: int = 100,
             offset: int = 0, compact: bool = False, keyword: str = "",
             max_chars: int = 20000) -> dict[str, Any]:
    """Read a conversation's messages from omnihist by id and optional time window.

    compact=True 只回片段（先看轮廓）；keyword 在会话内先过滤；max_chars 控制单条上限。
    返回 last_synced_at / sync_status / 每条 anchor（session+seq+时间）。
    """
    try:
        return service.conv_get(conv_id, since, until, limit, offset,
                                compact=compact, keyword=keyword, max_chars=max_chars)
    except Exception as e:
        return {"error": str(e)}


@mcp.custom_route("/conversations", methods=["GET"])
async def http_conversations(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    try:
        limit = _qint(request, "limit", 50, lo=1)
    except _ParamError as e:
        return _fail(e)
    return JSONResponse(await asyncio.to_thread(
        service.conv_list,
        request.query_params.get("since", "24h"),
        request.query_params.get("until", ""),
        request.query_params.get("source", ""),
        limit,
    ))


@mcp.custom_route("/conversations/search", methods=["GET"])
async def http_conversation_search(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    try:
        return JSONResponse(await asyncio.to_thread(
            lambda: service.conv_search(
                request.query_params.get("q", ""),
                request.query_params.get("id", ""),
                request.query_params.get("since", ""),
                request.query_params.get("until", ""),
                limit=int(request.query_params.get("limit", "20")),
                context=int(request.query_params.get("context", "1")),
                user_id=user["id"],
                scope=request.query_params.get("scope", "recent"),
            )
        ))
    except Exception as e:
        return _fail(e)


@mcp.custom_route("/conversations/get", methods=["GET"])
async def http_conversation_get(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"error": "invalid or missing api key"}, status_code=401)
    try:
        return JSONResponse(await asyncio.to_thread(
            service.conv_get,
            request.query_params.get("id", ""),
            request.query_params.get("since", ""),
            request.query_params.get("until", ""),
            _qint(request, "limit", 100, lo=1),
            _qint(request, "offset", 0, lo=0),
            request.query_params.get("compact", "").lower() in ("1", "true", "yes", "on"),
            request.query_params.get("keyword", ""),
            _qint(request, "max_chars", 20000, lo=1),
        ))
    except _ParamError as e:
        return _fail(e)  # 参数错误一律 400，不再混进 404
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=404)


@mcp.tool
def ingest_event(source: str, conversation_id: str, role: str, text: str,
                 title: str = "", seq: int | None = None, created_at: str = "",
                 event_id: str = "", meta: dict[str, Any] | None = None) -> dict[str, Any]:
    """Capture one turn boundary (user prompt or assistant answer) immediately."""
    try:
        return service.ingest_event(source, conversation_id, role, text, title,
                                    seq, created_at, event_id, meta)
    except Exception as e:
        return {"ok": False, "error": str(e)}

@mcp.custom_route("/ingest", methods=["POST"])
async def http_ingest(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"ok": False, "error": "invalid or missing api key"}, status_code=401)
    body = await request.json()
    try:
        return JSONResponse(await asyncio.to_thread(
            service.ingest_event,
            str(body.get("source", "unknown")),
            str(body.get("conversation_id", "")),
            str(body.get("role", "user")),
            str(body.get("text", "")),
            str(body.get("title", "")),
            body.get("seq"),
            str(body.get("created_at", "")),
            str(body.get("event_id", "")),
            body.get("meta") or None,
        ))
    except Exception as e:
        return _fail(e)


@mcp.tool
def gate(query: str, source: str = "mcp", conversation_id: str = "",
         role: str = "user", limit: int = 5, turn: int | None = None,
         include_pending: bool = False, mode: str = "fast") -> dict[str, Any]:
    """【每个任务第一步必调】先取规则/红线、事项导航与相关文档，再动手。

    返回顺序固定：rules（规则/红线）→ 事项（context 里的 事项导航 + 事项路径）→
    results（文档）。文档不全就先深挖或补文档，不许凭记忆直接开工。
    Blocking pre-answer gate: capture the prompt and return retrieved context.

    v1 review-gated: 默认不把待审区的内容注入（没审过的结论不该影响判断）。
    mode="fast"：走 L1 索引（只出 标题+描述+路径，1 秒内返回）；正文再 doc_get 按需取。
    """
    try:
        user = _need_user()
        return service.gate(query, user["id"], source, conversation_id, role, limit, turn,
                            include_pending, mode=mode)
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _gate_error_response(e: Exception) -> JSONResponse:
    """把 gate 失败变成**可区分**的结构化错误（2026-11-18）。

    客户端 10s abort 之后服务端还在跑，插件只看到 timeout，分不清是「库连不上」还是
    「库慢」还是「我们自己的 bug」。这里按异常类型给 code，插件与 mem-health 可以据此分类：
      gate_db_timeout      → 连库超时（psycopg ConnectionTimeout，connect_timeout=3s）
      gate_db_unavailable  → 库不可达/认证失败
      gate_internal        → 其它
    """
    name = type(e).__name__
    msg = str(e)
    low = msg.lower()
    if "ConnectionTimeout" in name or "connection timeout" in low:
        return JSONResponse({"ok": False, "error": {"code": "gate_db_timeout", "type": name,
                                                    "message": msg}}, status_code=503)
    if "OperationalError" in name or "could not connect" in low or "connection failed" in low:
        return JSONResponse({"ok": False, "error": {"code": "gate_db_unavailable", "type": name,
                                                    "message": msg}}, status_code=503)
    # gate_internal 是「我们自己的 bug」，必须留证：堆栈落盘 + 截断回传。
    # 这两条 500 以前既无堆栈也不进日志，5 连发只能靠事后猜。
    trace = "".join(traceback.format_exception(type(e), e, e.__traceback__))[-1500:]
    _log.error("gate_internal %s: %s\n%s", name, msg, trace)
    return JSONResponse({"ok": False, "error": {"code": "gate_internal", "type": name,
                                                "message": msg, "trace": trace}},
                        status_code=500)


@mcp.custom_route("/gate", methods=["POST"])
async def http_gate(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"ok": False, "error": "invalid or missing api key"}, status_code=401)
    body = await request.json()
    # log_sink：把 gate_log 行 id 从线程里带回来，客户端断开时补 client_gone 标记。
    # 不改 HTTP 响应体结构，插件无感。
    sink: dict[str, Any] = {}
    try:
        res = await asyncio.to_thread(
            service.gate,
            str(body.get("query", "")), user["id"],
            str(body.get("source", "gate")), str(body.get("conversation_id", "")),
            str(body.get("role", "user")), int(body.get("limit", 5)),
            int(body["turn"]) if body.get("turn") not in (None, "") else None,
            bool(body.get("include_pending", False)),
            sink,
            str(body.get("mode", "fast")),
        )
    except Exception as e:
        return _gate_error_response(e)
    log_id = int(sink.get("id") or 0)
    if log_id:
        try:
            # ASGI 不会因客户端断开立刻取消在跑的请求：跑完了才发现「客户端早走了」。
            # 这种行按客户端视角算失败，标 client_gone，不要混进成功里。
            if await request.is_disconnected():
                await asyncio.to_thread(service.mark_gate_client_gone, log_id)
        except Exception:
            pass
    try:
        return JSONResponse(res)
    except Exception as e:
        # 序列化失败（psycopg 的 numeric 会给出 Decimal）在这之前逃出了 try，
        # uvicorn 只回裸 500 且不留堆栈——err log 里那两条 TypeError 就是这么来的。
        return _gate_error_response(e)


@mcp.custom_route("/gate/stats", methods=["POST"])
async def http_gate_stats(request: Request) -> JSONResponse:
    """gate 健康聚合（方案 C：POST + body）。

    body {} 或 {"hours": 24} →
    {window_hours,total,ok,failed,timeout,slow_ge_9500,p50_ms,p95_ms,p99_ms,max_ms,stage:{...}}
    """
    user = _user_of(request)
    if not user:
        return JSONResponse({"ok": False, "error": "invalid or missing api key"}, status_code=401)
    body: dict[str, Any] = {}
    try:
        raw = await request.body()
        if raw:
            body = await request.json()
    except Exception:
        body = {}
    try:
        hours = int(body.get("hours", 24) or 24)
    except Exception:
        hours = 24
    try:
        return JSONResponse(await asyncio.to_thread(service.gate_stats, hours))
    except Exception as e:
        return _gate_error_response(e)


@mcp.tool
def growth_log(text: str, confirm: bool = False) -> dict[str, Any]:
    """One sentence into the time ledger. Returns a draft; confirm=true saves it.

    The draft carries `confidence` (high/low) and `review` hints; when confidence is
    low or needs_review=true, check the kind/time/amount with the user before confirming.
    """
    try:
        user = _need_user()
        return growth.growth_log(user["id"], text, confirm=confirm)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def growth_add(kind: str, title: str, amount: float | None = None,
               capital: str = "", start: str = "", end: str = "",
               status: str = "", note: str = "", confirm: bool = False) -> dict[str, Any]:
    """Save an already-parsed ledger entry — the caller does the language parsing, not this server.

    Use this instead of growth_log when the calling AI has already turned a sentence into
    structured fields; it needs no model endpoint and costs nothing. Fields:
    kind = task/event/habit/routine/sop/purchase/investment/review/sleep/meal,
    amount = number for money entries, capital = health/money/relation/growth,
    start/end = ISO time or HH:MM or YYYY-MM-DD, status = planned/done.
    Returns a draft unless confirm=true.
    """
    try:
        user = _need_user()
        return growth.growth_add(
            user["id"], kind=kind, title=title, amount=amount, capital=capital,
            start=start, end=end, status=status, note=note, confirm=confirm,
        )
    except ValueError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.custom_route("/growth/add", methods=["POST"])
async def http_growth_add(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"ok": False, "error": "invalid or missing api key"}, status_code=401)
    body = await request.json()
    try:
        return JSONResponse(await asyncio.to_thread(
            growth.growth_add, user["id"],
            kind=str(body.get("kind", "")), title=str(body.get("title", "")),
            amount=body.get("amount"), capital=str(body.get("capital", "")),
            start=str(body.get("start", "")), end=str(body.get("end", "")),
            status=str(body.get("status", "")), note=str(body.get("note", "")),
            currency=str(body.get("currency", "CNY")),
            confirm=bool(body.get("confirm", False)),
        ))
    except Exception as e:
        return _fail(e)


@mcp.tool
def growth_day(day: str = "") -> dict[str, Any]:
    """List the time ledger for one day (YYYY-MM-DD, default today)."""
    try:
        user = _need_user()
        return growth.growth_day(user["id"], day)
    except Exception as e:
        return {"ok": False, "error": str(e), "items": []}


@mcp.tool
def growth_parse(text: str) -> dict[str, Any]:
    """Dry-run the one-sentence parser: shows what would be recorded, writes nothing.

    Returns `confidence` (high/low) and `review` hints for ambiguous input.
    """
    try:
        _need_user()
        return growth.growth_parse(text)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.custom_route("/growth/parse", methods=["POST"])
async def http_growth_parse(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"ok": False, "error": "invalid or missing api key"}, status_code=401)
    body = await request.json()
    try:
        return JSONResponse(await asyncio.to_thread(
            growth.growth_parse, str(body.get("text", "")),
        ))
    except Exception as e:
        return _fail(e)


@mcp.custom_route("/growth/log", methods=["POST"])
async def http_growth_log(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"ok": False, "error": "invalid or missing api key"}, status_code=401)
    body = await request.json()
    try:
        return JSONResponse(await asyncio.to_thread(
            growth.growth_log,
            user["id"], str(body.get("text", "")), bool(body.get("confirm", False)),
        ))
    except Exception as e:
        return _fail(e)


@mcp.custom_route("/growth/day", methods=["GET"])
async def http_growth_day(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"ok": False, "error": "invalid or missing api key"}, status_code=401)
    try:
        return JSONResponse(await asyncio.to_thread(
            growth.growth_day,
            user["id"], request.query_params.get("date", ""),
            int(request.query_params.get("limit", "100")),
        ))
    except Exception as e:
        return _fail(e)


@mcp.tool
def growth_block_add(said: str = "", activity_path: str = "", start_at: str = "",
                     end_at: str = "", status: str = "实做", note: str = "",
                     tags: dict | None = None) -> dict[str, Any]:
    """记一个时间块（一句话一段，写 growth.activity_log，唯一真源）。

    activity_path 形如「运动>球类>羽毛球」，不存在会自动补全实体（上限 30 条）。
    start_at/end_at 用 ISO 时间；status 只能是 计划/实做/未记。
    """
    try:
        user = _need_user()
        return growth.growth_block_add(
            user["id"], said=said, activity_path=activity_path,
            start_at=start_at, end_at=end_at, status=status, note=note, tags=tags,
        )
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.custom_route("/growth/blocks", methods=["POST"])
async def http_growth_blocks(request: Request) -> JSONResponse:
    user = _user_of(request)
    if not user:
        return JSONResponse({"ok": False, "error": "invalid or missing api key"}, status_code=401)
    body = await request.json()
    try:
        return JSONResponse(await asyncio.to_thread(
            growth.growth_block_add,
            user["id"],
            str(body.get("said", "")),
            str(body.get("activity_path", "")),
            str(body.get("start_at", "")),
            str(body.get("end_at", "")),
            str(body.get("status", "实做")),
            str(body.get("note", "")),
            body.get("tags") or None,
        ))
    except Exception as e:
        return _fail(e)


async def _session_or_error(request: Request) -> tuple[dict[str, Any] | None, JSONResponse | None]:
    who = await keys_svc.session_user(request)
    if "error" in who:
        # 本地模式（MEM_REQUIRE_KEY=0，DSH 插件自己托管的那份）：没有企业登录态，
        # 用默认账号管 key 就够了；一旦开了 REQUIRE_KEY，就必须走真会话。
        if not REQUIRE_KEY:
            return {"id": DEFAULT_USER, "label": DEFAULT_USER}, None
        return None, JSONResponse(
            {"ok": False, "error": who["error"]}, status_code=int(who.get("status", 401))
        )
    return who, None


@mcp.custom_route("/keys", methods=["GET"])
async def http_keys_list(request: Request) -> JSONResponse:
    who, error = await _session_or_error(request)
    if error:
        return error
    rows = await asyncio.to_thread(keys_svc.list_keys, who["id"])
    return JSONResponse({
        "ok": True,
        "user": {"id": who["id"], "label": who["label"]},
        "keys": rows,
        "max_keys": keys_svc.MAX_KEYS,
        "mcp_url": keys_svc.PUBLIC_MCP_URL,
    })


@mcp.custom_route("/keys", methods=["POST"])
async def http_keys_create(request: Request) -> JSONResponse:
    who, error = await _session_or_error(request)
    if error:
        return error
    body: dict[str, Any] = {}
    try:
        parsed = await request.json()
        if isinstance(parsed, dict):
            body = parsed
    except Exception:
        body = {}
    try:
        created = await asyncio.to_thread(
            keys_svc.create_key, who["id"], str(body.get("name", ""))
        )
    except ValueError as exc:
        return _fail(exc)
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)
    return JSONResponse({"ok": True, **created, "mcp_url": keys_svc.PUBLIC_MCP_URL}, status_code=201)


@mcp.custom_route("/keys/revoke", methods=["POST"])
async def http_keys_revoke(request: Request) -> JSONResponse:
    who, error = await _session_or_error(request)
    if error:
        return error
    body: dict[str, Any] = {}
    try:
        parsed = await request.json()
        if isinstance(parsed, dict):
            body = parsed
    except Exception:
        body = {}
    removed = await asyncio.to_thread(
        keys_svc.revoke_key, who["id"], str(body.get("id", ""))
    )
    if not removed:
        return JSONResponse({"ok": False, "error": "没有找到这把 Key"}, status_code=404)
    return JSONResponse({"ok": True})


# 审核（review）**不在 MCP 面暴露**：agent 自己写、自己批 = 闸门形同虚设。
# 参考 memory-eternal 的做法：MCP 面对审核只读，批准只能走管理端 + 独立 admin token。
# 管理端：POST /admin/review（header: x-review-token: $MEM_REVIEW_TOKEN）
@mcp.custom_route("/admin/review", methods=["POST"])
async def http_admin_review(request: Request) -> JSONResponse:
    import hmac as _hmac
    import os as _os
    expected = (REVIEW_TOKEN or "").strip()
    got = (request.headers.get("x-review-token") or "").strip()
    if not expected or not got or not _hmac.compare_digest(got, expected):
        return JSONResponse({"ok": False, "error": "unauthorized"}, status_code=401)
    try:
        body = await request.json()
        doc_id = str(body.get("doc_id") or "").strip()
        if not doc_id:
            return JSONResponse({"ok": False, "error": "doc_id required"}, status_code=400)
        user = _user_of(request)
        uid = user["id"] if user else (body.get("user_id") or "owner")
        res = await asyncio.to_thread(
            service.review, uid, doc_id,
            str(body.get("decision") or "pass"), str(body.get("reason") or ""), "admin",
        )
        return JSONResponse(res)
    except Exception as exc:  # 把栈带进响应体，别再留「偶发 500」过夜
        import traceback
        return JSONResponse({"ok": False, "error": f"{type(exc).__name__}: {exc}",
                             "trace": traceback.format_exc()[-1200:]}, status_code=500)


# 管理端：POST /admin/supersede（header: x-review-token: $MEM_REVIEW_TOKEN）
# 语义：把 superseded_id 从检索面隐藏（不是删除），并记一条 doc_history event=supersede。
@mcp.custom_route("/admin/supersede", methods=["POST"])
async def http_admin_supersede(request: Request) -> JSONResponse:
    import hmac as _hmac
    import os as _os
    expected = (REVIEW_TOKEN or "").strip()
    got = (request.headers.get("x-review-token") or "").strip()
    if not expected or not got or not _hmac.compare_digest(got, expected):
        return JSONResponse({"ok": False, "error": "unauthorized"}, status_code=401)
    try:
        body = await request.json()
        sid = str(body.get("superseded_id") or "").strip()
        by_id = str(body.get("by_id") or "").strip()
        if not sid or not by_id:
            return JSONResponse({"ok": False, "error": "superseded_id / by_id required"},
                                status_code=400)
        from . import supersede as _sup
        res = _sup.add(sid, by_id, str(body.get("reason") or ""), "admin")
        return JSONResponse(res)
    except Exception as exc:
        import traceback
        return JSONResponse({"ok": False, "error": f"{type(exc).__name__}: {exc}",
                             "trace": traceback.format_exc()[-1200:]}, status_code=500)


@mcp.tool
def pending() -> dict[str, Any]:
    """Pending backlog: how many memories wait for review and how old the oldest one is."""
    try:
        user = _need_user()
        return service.pending_summary(user["id"])
    except Exception as e:
        return {"error": str(e)}

@mcp.tool
def doc_history(doc_id: str, limit: int = 20) -> dict[str, Any]:
    """Read one document's change timeline (append-only JSONL + hash chain, v3 雏形)."""
    try:
        from . import history as _history
        return _history.for_doc(doc_id, limit)
    except Exception as e:
        return {"error": str(e)}


@mcp.tool
def history_verify() -> dict[str, Any]:
    """Verify the whole doc_history hash chain; returns first_bad when someone tampered with a line."""
    try:
        from . import history as _history
        return _history.verify()
    except Exception as e:
        return {"error": str(e)}

@mcp.tool
def feedback(doc_id: str, useful: bool, note: str = "",
             relevance: int | None = None, completeness: int | None = None,
             freshness: int | None = None) -> dict[str, Any]:
    """Record whether a memory doc was useful (P3, append-only JSONL). Shows up as stats().feedback_7d.

    P2：除了 useful，还可选 0-5 分项评分 relevance（相关性）/ completeness（完整性）/ freshness（时效性）。
    """
    try:
        from . import quality as _quality
        return _quality.add_feedback(doc_id, useful, note,
                                     relevance=relevance, completeness=completeness,
                                     freshness=freshness)
    except Exception as e:
        return {"ok": False, "error": str(e)}
@mcp.tool
def core(doc_id: str = "", action: str = "list") -> dict[str, Any]:
    """Mark a memory as always-on in gate() (P5, zero-DDL JSONL registry).

    action='add' marks doc_id as core (max 20, least-recently-hit evicted);
    action='remove' unmarks; action='list' shows the current core set.
    """
    try:
        from . import core as _core
        if action == "list":
            return _core.listing()
        if action not in ("add", "remove"):
            return {"ok": False, "error": "action must be add/remove/list"}
        return _core.mark(doc_id, action == "add")
    except Exception as e:
        return {"ok": False, "error": str(e)}


@mcp.tool
def observation(obs_id: str = "", action: str = "list") -> dict[str, Any]:
    """Inspect the Observation store (2026-11-18): what is active, superseded, and why.

    action='list'  → 当前 active 的 Observation（含证据条数、何时更新）
    action='stats' → 总数 / active / superseded / 事件数
    action='get'   → 单条（含 status、evidence[]、supersedes、superseded_by），obs_id 必填
    action='history' → 单条的全部事件（什么时候建、补过几次证据、被谁取代），obs_id 必填
    """
    try:
        from . import observation as _obs
        user = _need_user()
        if action == "stats":
            return {"ok": True, **_obs.stats(user["id"])}
        if action in ("get", "history"):
            if not obs_id:
                return {"ok": False, "error": "obs_id 必填"}
            if action == "history":
                return {"ok": True, "obs_id": obs_id, "events": _obs.history(obs_id)}
            got = _obs.get(obs_id, user["id"])
            return {"ok": bool(got), "observation": got}
        rows = _obs.active(user["id"])
        rows.sort(key=lambda r: r.get("updated_at") or "", reverse=True)
        return {"ok": True, "count": len(rows), "items": rows}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ---------------------------------------------------------------------------
# 多源调研（N5，2026-12-09）：research MCP 工具
# 口径：只读、无密钥；外部抓取的限速/缓存/降级全部沿用 tools/research_sources.py
# 现有实现，本工具只做编排与统一结构。优先 import 该模块（进程内直调 run_source，
# 缓存共享）；import 不可用（例如容器镜像未带 tools/ 目录）时退 subprocess CLI
# --json。同步编排放 asyncio.to_thread，不阻塞事件循环。
# ---------------------------------------------------------------------------

_RESEARCH_ALIAS = {"bing": "daemon"}  # bing=open-websearch daemon（engines 含 bing）
_RESEARCH_KNOWN = ("bili", "youtube", "github", "skills", "daemon", "google", "wechat")
_RESEARCH_TIER = {"github": "code", "bili": "video", "youtube": "video",
                  "daemon": "web", "google": "web", "wechat": "wechat",
                  "skills": "skills"}
_RESEARCH_BROWSER_SOURCES = {"google", "wechat"}  # Playwright sync API 不能换线程
_RESEARCH_SINGLE_TIMEOUT = 30.0  # 单源超时（秒）
_RESEARCH_TOTAL_TIMEOUT = 90.0   # 总超时（秒）


def _research_norm_sources(sources: str) -> list[str]:
    """解析 sources：别名展开（bing→daemon）、去重保序；all=全部；空/未知 → ValueError。"""
    raw = str(sources or "").strip().lower()
    if raw == "all":
        return list(_RESEARCH_KNOWN)
    names: list[str] = []
    for part in raw.split(","):
        name = part.strip().lower()
        if not name:
            continue
        name = _RESEARCH_ALIAS.get(name, name)
        if name not in _RESEARCH_KNOWN:
            raise ValueError("未知来源 %r（可选：%s）" % (name, ",".join(_RESEARCH_KNOWN)))
        if name not in names:
            names.append(name)
    if not names:
        raise ValueError("sources 不能为空")
    return names


def _research_import_sources():
    """优先 import tools/research_sources（命名空间包，无需 __init__.py）；失败返回 None。"""
    try:
        import tools.research_sources as rs  # noqa: F401
        return rs
    except Exception:
        try:
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            if root not in sys.path:
                sys.path.insert(0, root)
            import tools.research_sources as rs  # noqa: F401
            return rs
        except Exception:
            return None


def _research_normalize(name: str, raw: Any) -> tuple[list[dict], dict[str, str]]:
    """research_sources 的 {source,count,items:[{title,url,desc,meta}]} → MCP 统一结构。

    返回 (results 项列表, errors dict)；raw 非 dict 或带 error 字段都如实记录，不伪造。
    """
    items: list[dict] = []
    if isinstance(raw, dict):
        for it in (raw.get("items") or []):
            if not isinstance(it, dict):
                continue
            items.append({
                "source": name,
                "tier": _RESEARCH_TIER.get(name, "web"),
                "title": str(it.get("title") or ""),
                "url": str(it.get("url") or ""),
                "snippet": str(it.get("desc") or ""),
                "meta": it.get("meta") if isinstance(it.get("meta"), dict) else {},
            })
    errors: dict[str, str] = {}
    if isinstance(raw, dict) and raw.get("error"):
        errors[name] = str(raw["error"])
    elif not isinstance(raw, dict):
        errors[name] = str(raw)
    return items, errors


def _research_subprocess_one(module_path: str, name: str, query: str,
                             limit: int, timeout: float) -> dict:
    """subprocess 兜底：单源一个进程，--json 输出；超时由 subprocess.run 强杀。"""
    cmd = [sys.executable, module_path, query,
           "--sources", name, "--limit", str(limit), "--json"]
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)
    report = json.loads(proc.stdout)
    return (report or {}).get("results", {}).get(name) or {}


def _research_absorb(name: str, raw: Any, results: list[dict],
                     errors: dict[str, str]) -> None:
    """把一个源的产出并入统一结构（单源失败只记 errors，不抛）。"""
    items, errs = _research_normalize(name, raw)
    results.extend(items)
    errors.update(errs)


def _research_collect(query: str, sources: str, limit: int) -> dict[str, Any]:
    """同步编排（调用方放 asyncio.to_thread）：多源调研。

    单源失败只进 errors，不影响其它源；单源 ≤30s、总 ≤90s，超时如实记 error。
    import 路径：线程池并发非浏览器源，浏览器源（google/wechat）串行——Playwright
    sync API 不能换线程，沿用 research_sources.main 的分工。超时后放弃等待的源，
    其后台线程无法强杀，会自然结束，不阻塞返回。
    """
    started = time.monotonic()
    norm = _research_norm_sources(sources)
    results: list[dict] = []
    errors: dict[str, str] = {}
    rs = _research_import_sources()
    if rs is not None:
        pool = [n for n in norm if n not in _RESEARCH_BROWSER_SOURCES]
        browser = [n for n in norm if n in _RESEARCH_BROWSER_SOURCES]
        if pool:
            # 注意：不用 with（它退出时 wait=True会把超时未结束的源又等回来）；
            # wait=False 放弃等待的源，后台线程自然结束，不阻塞工具返回。
            ex = ThreadPoolExecutor(max_workers=max(len(pool), 1))
            try:
                futs = {ex.submit(rs.run_source, n, query, limit): n
                        for n in pool}
                for fut, name in futs.items():
                    remaining = _RESEARCH_TOTAL_TIMEOUT - (time.monotonic() - started)
                    if remaining <= 0:
                        errors[name] = "总超时（>%.0fs）" % _RESEARCH_TOTAL_TIMEOUT
                        continue
                    try:
                        raw = fut.result(timeout=min(_RESEARCH_SINGLE_TIMEOUT, remaining))
                    except TimeoutError:
                        raw = {"error": "单源超时（>%.0fs）" % _RESEARCH_SINGLE_TIMEOUT}
                    except Exception as e:  # 源内部异常：如实记录，不中断其它源
                        raw = {"error": "%s: %s" % (type(e).__name__, e)}
                    _research_absorb(name, raw, results, errors)
            finally:
                ex.shutdown(wait=False)
        for name in browser:  # 浏览器源串行（Playwright 限制）
            remaining = _RESEARCH_TOTAL_TIMEOUT - (time.monotonic() - started)
            if remaining <= 0:
                errors[name] = "总超时（>%.0fs）" % _RESEARCH_TOTAL_TIMEOUT
                continue
            try:
                raw = rs.run_source(name, query, limit)
            except Exception as e:
                raw = {"error": "%s: %s" % (type(e).__name__, e)}
            _research_absorb(name, raw, results, errors)
    else:
        module_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "tools", "research_sources.py")
        for name in norm:  # subprocess 兜底：每源一个进程，天然隔离
            remaining = _RESEARCH_TOTAL_TIMEOUT - (time.monotonic() - started)
            if remaining <= 0:
                errors[name] = "总超时（>%.0fs）" % _RESEARCH_TOTAL_TIMEOUT
                continue
            try:
                raw = _research_subprocess_one(module_path, name, query, limit,
                                               min(_RESEARCH_SINGLE_TIMEOUT, remaining))
            except subprocess.TimeoutExpired:
                raw = {"error": "单源超时（>%.0fs）" % _RESEARCH_SINGLE_TIMEOUT}
            except Exception as e:
                raw = {"error": "%s: %s" % (type(e).__name__, e)}
            _research_absorb(name, raw, results, errors)
    ok = bool(results) or len(errors) < len(norm)
    return {"ok": ok, "query": query, "results": results, "errors": errors}


@mcp.tool
async def research(query: str, sources: str = "bing,bili,youtube,github",
                  limit: int = 5) -> dict[str, Any]:
    """多源调研：一次调用并发搜多个外部源（B站/YouTube/GitHub/…，只读、无密钥）。

    参数：
      query 必填，搜索词；
      sources 逗号分隔，默认 bing,bili,youtube,github；bing=open-websearch daemon
              （engines 含 bing）；另可选 skills / google / wechat，或 all=全部七源；
      limit 每源条数，默认 5，范围 1~10（越界收敛：>10→10，<1→5）。
    返回 {"ok": true, "query": ..., "results": [{source,tier,title,url,snippet,meta}],
          "errors": {source: msg}}；单源失败只进 errors，不影响其它源；
          ok=false 仅当参数非法或所有源都失败。
    实现：优先 import tools/research_sources.run_source（限速/缓存/降级全沿用现有
      实现）；import 不可用（如容器镜像未带 tools/）时退 subprocess CLI --json。
      同步编排放 asyncio.to_thread，不阻塞事件循环；单源≤30s、总≤90s。
    鉴权：user_id 由 x-api-key 解析（与其他工具一致）。
    """
    try:
        _need_user()
        q = str(query or "").strip()
        if not q:
            return {"ok": False, "error": "query 必填"}
        lim = limit if isinstance(limit, int) else 5
        if lim < 1:
            lim = 5
        elif lim > 10:
            lim = 10
        return await asyncio.to_thread(_research_collect, q, sources, lim)
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ---------------------------------------------------------------------------
# 事项实体（2026-11-18）：HTTP 只读接口 + 四格工作台首页
# 口径见 app/issues.py 顶部；这里是薄薄的传输层，判定逻辑一律不放路由里。
# ---------------------------------------------------------------------------

@mcp.custom_route("/sessions", methods=["GET"])
async def http_sessions(request: Request) -> JSONResponse:
    """会话状态查询：?state=classified&limit=50

    2026-11-20：状态机口径见 app/sessions.py（unclassified → classified →
    reviewed → merged）。默认返回全部状态，便于看「已归类/已合并/已复盘」的分布。
    """
    try:
        from . import sessions as _sessions

        state = str(request.query_params.get("state") or "")
        try:
            limit = _qint(request, "limit", 50, lo=1)
        except _ParamError as e:
            return _fail(e)
        return JSONResponse(await asyncio.to_thread(_sessions.list_sessions, state, limit))
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@mcp.custom_route("/sessions/stats", methods=["GET"])
async def http_sessions_stats(request: Request) -> JSONResponse:
    try:
        from . import sessions as _sessions

        return JSONResponse(await asyncio.to_thread(_sessions.stats))
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@mcp.custom_route("/sessions/classify", methods=["POST"])
async def http_sessions_classify(request: Request) -> JSONResponse:
    """按证据推进会话状态（dry_run=true 只算不写）。只推到 classified。"""
    try:
        from . import sessions as _sessions

        body = await request.json() if await request.body() else {}
        dry = bool(body.get("dry_run")) if isinstance(body, dict) else False
        user = _user_of(request)
        uid = user["id"] if user else DEFAULT_USER
        return JSONResponse(await asyncio.to_thread(
            _sessions.auto_classify, uid, dry))
    except Exception as exc:
        import traceback
        return JSONResponse({"ok": False, "error": f"{type(exc).__name__}: {exc}",
                             "trace": traceback.format_exc()[-1200:]}, status_code=500)


@mcp.tool
def memory_maintain(dry_run: bool = False) -> dict[str, Any]:
    """跑一轮记忆维护：会话归类 → 树整理 → 树清理 →（可选）AI 策展。

    什么时候调：gate 上下文里出现「记忆维护欠账」提示时。**做完手头任务再调**，
    不要为了维护打断用户当前的问题。返回每一步的摘要（改了几条、跳过哪些）。
    """
    try:
        from . import maintenance as _maint

        user = _need_user()
        return _maint.run_once(user["id"], bool(dry_run))
    except Exception as e:
        return {"error": str(e)}


@mcp.tool
def memory_actions() -> dict[str, Any]:
    """看每个自动动作的时机、开关、最近一次执行与成功率（动作面板的数据源）。

    想确认「某个动作是不是在跑、上次成没成功、能不能关」时调它。
    """
    try:
        from . import actions as _actions

        return _actions.list_actions()
    except Exception as e:
        return {"error": str(e)}


@mcp.tool
def memory_attach(issue_id: str, path: str, reason: str = "") -> dict[str, Any]:
    """把一条已存在的事项挂到事项树的某个分支（语义归位）。

    什么时候调：gate 上下文出现「记忆维护欠账」、列出碎片事项时，你直接判断
    它该归哪一支，用这个工具落位。**不需要额外调模型——判断由你自己做。**

    只能挂到已存在的节点（用 memory_actions 或树结构查），防止编造路径。
    path 用「父/子」形式，例如 工作/编程/智枢。
    """
    try:
        from . import issues as _issues

        target = (path or "").strip()
        if not target:
            return {"ok": False, "error": "path 不能为空"}
        nodes = _issues.tree()["nodes"]
        if target not in nodes:
            return {"ok": False, "error": f"节点不存在：{target}",
                    "available": sorted(nodes.keys())[:40]}
        if issue_id not in _issues.load_issues(include_archived=True):
            return {"ok": False, "error": f"事项不存在：{issue_id}"}
        leaf = _issues._leaf_name(  # noqa: SLF001
            _issues.load_issues()[issue_id].get("title") or "", issue_id)
        full = f"{target}/{leaf}"
        _issues.set_path(issue_id, full, reason=(reason or "对话内语义归位")[:120])
        return {"ok": True, "issue_id": issue_id, "path": full}
    except Exception as e:
        return {"error": str(e)}


@mcp.tool
def memory_tree() -> dict[str, Any]:
    """看事项树的当前结构（path / 标题 / 挂了多少条），判断碎片该归哪一支时用。"""
    try:
        from . import issues as _issues

        t = _issues.tree()
        return {"ok": True, "total": t["total"], "roots": t["roots"],
                "nodes": [{"path": p, "title": n.get("title") or p, "count": n.get("count") or 0}
                          for p, n in sorted(t["nodes"].items())]}
    except Exception as e:
        return {"error": str(e)}


@mcp.tool
def memory_review_mark(summary: str = "") -> dict[str, Any]:
    """复盘完成后记一笔（每天定时复盘的最后一步）。

    用途：gate 靠这个时间判断「多久没复盘了」，≥2 天没开电脑时会在对话里直接提示。
    summary 写一句话结论，便于以后翻看复盘历史。
    """
    try:
        from . import actions as _actions

        return _actions.mark_reviewed({"summary": (summary or "")[:200]}, by="review")
    except Exception as e:
        return {"error": str(e)}


@mcp.custom_route("/actions/ui", methods=["GET"])
async def http_actions_ui(request: Request) -> JSONResponse:
    """动作面板页面（自包含 HTML）。浏览器直接打开即可看/改/审计。"""
    from starlette.responses import HTMLResponse

    from .actions_ui import PAGE

    return HTMLResponse(PAGE)


@mcp.custom_route("/actions", methods=["GET"])
async def http_actions(request: Request) -> JSONResponse:
    """动作面板主数据：每个自动动作的时机、开关、最近执行、成功率。

    2026-11-20 用户要求：把触发动作和时机做到面板里，可改可关，默认全自动，
    每次执行都有日志可审计。这个端点就是那三件事的数据源。
    """
    try:
        from . import actions as _actions

        return JSONResponse(await asyncio.to_thread(_actions.list_actions))
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@mcp.custom_route("/actions/toggle", methods=["POST"])
async def http_actions_toggle(request: Request) -> JSONResponse:
    """开关一个动作：{"id": "classify", "enabled": false}。"""
    try:
        from . import actions as _actions

        body = await request.json()
        aid = str(body.get("id") or "").strip()
        if not aid:
            return JSONResponse({"ok": False, "error": "id required"}, status_code=400)
        return JSONResponse(await asyncio.to_thread(
            _actions.set_enabled, aid, bool(body.get("enabled"))))
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@mcp.custom_route("/actions/log", methods=["GET"])
async def http_actions_log(request: Request) -> JSONResponse:
    """审计日志：?action=classify&limit=50。合并服务端与插件侧两类记录。"""
    try:
        from . import actions as _actions

        aid = str(request.query_params.get("action") or "")
        try:
            limit = _qint(request, "limit", 50, lo=1)
        except _ParamError as e:
            return _fail(e)
        return JSONResponse(await asyncio.to_thread(_actions.logs, aid, limit))
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@mcp.custom_route("/actions/run", methods=["POST"])
async def http_actions_run(request: Request) -> JSONResponse:
    """马上跑一轮维护动作（= /maintenance/run，语义更贴近面板按钮）。"""
    try:
        from . import maintenance as _maint

        body = await request.json() if await request.body() else {}
        dry = bool(body.get("dry_run")) if isinstance(body, dict) else False
        user = _user_of(request)
        uid = user["id"] if user else DEFAULT_USER
        return JSONResponse(await asyncio.to_thread(_maint.run_once, uid, dry))
    except Exception as exc:
        import traceback
        return JSONResponse({"ok": False, "error": f"{type(exc).__name__}: {exc}",
                             "trace": traceback.format_exc()[-1200:]}, status_code=500)


@mcp.custom_route("/maintenance/run", methods=["POST"])
async def http_maintenance_run(request: Request) -> JSONResponse:
    """手动跑一轮维护：会话归类 → 树整理 → 树清理。

    body: {"dry_run": true} 只看不改。后台每小时也会自动跑一次。
    """
    try:
        from . import maintenance as _maint

        body = await request.json() if await request.body() else {}
        dry = bool(body.get("dry_run")) if isinstance(body, dict) else False
        user = _user_of(request)
        uid = user["id"] if user else DEFAULT_USER
        return JSONResponse(await asyncio.to_thread(_maint.run_once, uid, dry))
    except Exception as exc:
        import traceback
        return JSONResponse({"ok": False, "error": f"{type(exc).__name__}: {exc}",
                             "trace": traceback.format_exc()[-1200:]}, status_code=500)


@mcp.custom_route("/issues", methods=["GET"])
async def http_issues(request: Request) -> JSONResponse:
    try:
        from . import issues as _issues
        status = request.query_params.get("status", "active")
        project = request.query_params.get("project", "")
        limit = int(request.query_params.get("limit", 50))
        return JSONResponse(await asyncio.to_thread(_issues.list_issues, status, project, "", limit))
    except Exception as exc:
        return _fail(exc)


@mcp.custom_route("/issues/assign", methods=["POST"])
async def http_issue_assign(request: Request) -> JSONResponse:
    """干跑一次判定（不写任何东西），用来复现「这句话会被归到哪」。"""
    try:
        from . import issues as _issues
        body = await request.json()
        text = str(body.get("text") or "")
        kind = str(body.get("kind") or "event")
        return JSONResponse({"ok": True, "verdict": _issues.decide_issue(text, kind)})
    except Exception as exc:
        return _fail(exc)


@mcp.custom_route("/issues/link", methods=["POST"])
async def http_issue_link(request: Request) -> JSONResponse:
    try:
        from . import issues as _issues
        body = await request.json()
        res = _issues.link(str(body.get("issue_id") or ""), str(body.get("entity_id") or ""),
                           str(body.get("relation") or "belongs"),
                           str(body.get("method") or "manual"),
                           float(body.get("confidence") or 1.0))
        return JSONResponse(res)
    except Exception as exc:
        return _fail(exc)


@mcp.custom_route("/issues/report", methods=["GET"])
async def http_issue_report(request: Request) -> JSONResponse:
    try:
        from . import issues as _issues
        return JSONResponse({"ok": True, "report": await asyncio.to_thread(_issues.degrade_report)})
    except Exception as exc:
        return _fail(exc)


@mcp.custom_route("/todo/query", methods=["POST"])
async def http_todo_query(request: Request) -> JSONResponse:
    """待办只读查询（方案 C：POST + body）。给工作台与外部脚本共用，没有写能力。

    body: {"status":"pending","owner":"ai","priority":1,"project":"zhishu","limit":100}
    → {"ok":true,"count":N,"todos":[{id,title,status,priority,due_at,project,detail,owner,created_at}],
       "by_priority":{"p0":..,"p1":..,"p2":..}}
    数据来自 growth.time_entry（kind='task'），与 MCP todo_add/list 同一张表。
    """
    user = _user_of(request)
    if not user:
        return JSONResponse({"ok": False, "error": "invalid or missing api key"}, status_code=401)
    body: dict[str, Any] = {}
    try:
        raw = await request.body()
        if raw:
            body = await request.json()
    except Exception:
        body = {}
    pr = body.get("priority")
    try:
        pr = int(pr) if pr not in (None, "") else None
    except Exception:
        pr = None
    try:
        res = await asyncio.to_thread(
            service.todo_query, user["id"],
            str(body.get("status") or ""), str(body.get("owner") or ""), pr,
            str(body.get("project") or ""), int(body.get("limit") or 100),
        )
        return JSONResponse({"ok": True, **res})
    except Exception as exc:
        return _fail(exc)


@mcp.custom_route("/workbench", methods=["GET"])
async def http_workbench(request: Request) -> JSONResponse:
    """首页就四格：汇集 → 抽取 → 关联 → 维护。点一格下钻列表，别一上来堆七八个列表。"""
    try:
        from . import issues as _issues
        data = await asyncio.to_thread(_issues.workbench)
        report = await asyncio.to_thread(_issues.degrade_report)
        issues = await asyncio.to_thread(_issues.list_issues, "active", "", "", 20)
        todos = await asyncio.to_thread(service.todo_query, "owner", "", "", None, "", 50)
        if (request.query_params.get("format") or "") == "json":
            return JSONResponse({"ok": True, "workbench": data,
                                 "report": report, "issues": issues, "todos": todos})
    except Exception as exc:
        return _fail(exc)

    c, e, l, m = data["collect"], data["extract"], data["link"], data["maintain"]
    tips = "".join(f"<li>{t}</li>" for t in report.get("tips") or [])
    rows = "".join(
        f"<tr><td>{i['title']}</td><td>{i.get('project') or '-'}</td>"
        f"<td>{i.get('status')}</td><td>{(i.get('updated_at') or '')[:19]}</td></tr>"
        for i in issues["items"]
    ) or "<tr><td colspan=4 class=muted>还没有事项</td></tr>"

    # 待办区块（2026-11-18 定：工作台必须看得到 todo，读 growth.time_entry，只读）
    t = todos or {"todos": [], "by_priority": {}}
    tp = t.get("by_priority") or {}
    trows = "".join(
        f"<tr><td>{x['id']}</td><td>{x['title']}</td><td>{x.get('project') or '-'}</td>"
        f"<td>{x.get('owner') or '-'}</td><td>{x.get('status')}</td>"
        f"<td>{(x.get('due_at') or '')[:10] or '-'}</td></tr>"
        for x in t["todos"]
    ) or "<tr><td colspan=6 class=muted>还没有待办</td></tr>"

    html = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>智枢工作台</title>
<style>
:root{{--bg:#f7f8fa;--card:#fff;--line:#e3e6eb;--ink:#1d2129;--ink2:#606770;--accent:#2f6fed;--warn:#b26a00;--good:#1f7a45}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:14px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif}}
header{{padding:14px 20px;background:var(--card);border-bottom:1px solid var(--line)}}
h1{{font-size:16px;margin:0}}h1 small{{color:var(--ink2);font-weight:400;margin-left:8px}}
.funnel{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;padding:16px 20px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}}
.card .step{{color:var(--ink2);font-size:12px}}.card .num{{font-size:30px;font-weight:600;margin:4px 0}}
.card .sub{{color:var(--ink2);font-size:12px}}.card a{{color:var(--accent);text-decoration:none;font-size:12px}}
section{{padding:0 20px 20px}}.panel{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}}
table{{width:100%;border-collapse:collapse}}th,td{{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);font-size:13px}}
th{{color:var(--ink2);font-weight:500}}.muted{{color:var(--ink2)}}ul{{margin:6px 0 0 18px;padding:0}}
</style></head><body>
<header><h1>智枢工作台<small>四步漏斗 · 只读 · 数据来自 memory-mcp</small></h1></header>
<div class="funnel">
  <div class="card"><div class="step">① 汇集</div><div class="num">{c['entities']}</div>
    <div class="sub">{c['note']}</div><a href="/issues?status=all">下钻：全部实体/事项 →</a></div>
  <div class="card"><div class="step">② 抽取</div><div class="num">{e['kinds']['issues']}</div>
    <div class="sub">事项 {e['kinds']['issues']} · 关联 {e['kinds']['links']} · 观测 {e['kinds']['observations']}</div>
    <a href="/issues/report">下钻：退化检查 →</a></div>
  <div class="card"><div class="step">③ 关联</div><div class="num">{l['reuse'] + l['create']}</div>
    <div class="sub">复用 {l['reuse']} · 新建 {l['create']} · 待归并 {l['orphan'] + l['ambiguous']}</div>
    <a href="/issues?status=active">下钻：active 事项 →</a></div>
  <div class="card"><div class="step">④ 维护</div><div class="num">{m['pending']}</div>
    <div class="sub">待审 {m['pending']} · 归档事项 {m['archived_issues']} · 退化命中 {sum(m['degrade'].values())}</div>
    <a href="/issues/report">下钻：退化报告 →</a></div>
</div>
<section><div class="panel"><strong>待办（来自 growth.time_entry，只读）</strong>
<div class="sub">共 {t.get('count', 0)} 条 · 高优先 {tp.get('p0', 0)} · 中 {tp.get('p1', 0)} · 低 {tp.get('p2', 0)} · 查询端点 POST /todo/query</div>
<table><thead><tr><th>#</th><th>标题</th><th>项目</th><th>owner</th><th>状态</th><th>到期</th></tr></thead><tbody>{trows}</tbody></table></div></section>
<section><div class="panel"><strong>最近 active 事项</strong>
<table><thead><tr><th>事项</th><th>项目</th><th>状态</th><th>更新</th></tr></thead><tbody>{rows}</tbody></table></div></section>
<section><div class="panel"><strong>维护提示</strong><ul>{tips}</ul></div></section>
</body></html>"""
    from starlette.responses import HTMLResponse
    return HTMLResponse(html)
