"""工作模式单一真源：自由模式 free / 决策模式 decision（t-20261207-63bca4）。

规则原文：cloud/owner/20261207-66a66295.md（2026-12-07 账号主定）
- free：账号主不在场（夜间/出差/「你看着办」）。能做的直接做，遇决策点登记即走、不阻塞，
  通知排队等外发通道（M3 邮件）；高风险项（花钱/改他人行为/不可逆）仍只登记不执行。
- decision（默认档）：遇决策点先请示并等回复，不答复就停在该决策点。

落点（TABLE_REUSE_FIRST，不新建表）：
    mem.item_state(subject_type='work_mode', subject_id='owner')
      state      = free | decision
      reason     = 生效原因（谁为什么切）
      changed_by = 切换者（ai_id / page:xxx / auto:until）
      changed_at = 最近切换时刻
      until_at   = 到期时间（可空；到期后读路径自动回落 decision 并注明）
为什么用 item_state：它本来就是「某对象当前处于什么状态」的通用台账（app/task_board.py:103），
再建一张 work_mode 表只会造出第二个真源。until_at 是 2026-12-07 补的可空列，
只给 work_mode 用，其他 subject_type 不受影响（见 migrations/2026-12-07-work-mode.sql）。

留痕：每次 set 都往 mem.collab_event 写一条 type='note'、task_id='work_mode' 的事件
（collab_event 枚举里没有 finish/progress，只有 note 这类通用型，实测 2026-12-07）。

边界：
- 状态只认 free/decision，别的一律拒（避免 "auto" 之类第三种值偷偷进库）。
- 读路径 fail-safe：库不可达/读失败时按 decision 返回（阻塞优先，不能因为读不到模式就放水）。
- 只加字段不改 ask 既有字段：annotate_ask 由 app/asks.py:create_ask 调用。
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from starlette.requests import Request

from .config import DEFAULT_USER
from .json_out import SafeJSONResponse as JSONResponse
from .task_board import _exec, _one, write_auth

log = logging.getLogger("dsh-zhishu-memory.work_mode")

SUBJECT_TYPE = "work_mode"
SUBJECT_ID = "owner"
VALID_STATES = ("free", "decision")
DEFAULT_STATE = "decision"
SOURCE = "mem.item_state:work_mode/owner"
TZ_OFFSET = timedelta(hours=8)

# 与 migrations/2026-12-07-work-mode.sql 同一套 DDL：应用侧自建只为本地跑测/容器首启，
# 生产以迁移文件为准（都是 if not exists，重复执行不报错）。先例见 app/doc_version.py:39。
DDL = (
    "alter table mem.item_state add column if not exists until_at timestamptz",
)
_schema_ready = False


def ensure_schema() -> bool:
    """确保 until_at 列存在（幂等；失败只告警，由调用方决定怎么退化）。"""
    global _schema_ready
    if _schema_ready:
        return True
    try:
        for sql in DDL:
            _exec(sql)
        _schema_ready = True
    except Exception as exc:  # 只告警：读路径另有 fail-safe
        log.warning("work_mode DDL 未就绪（%s），until 将无法落库", exc)
    return _schema_ready


# ── 纯逻辑（不碰库，单测直接钉）────────────────────────────────────────────
def validate_state(raw: Any) -> tuple[str, str]:
    """state 只认 free/decision；空值不当默认，直接拒（写错模式比不写更危险）。"""
    state = str(raw or "").strip().lower()
    if state not in VALID_STATES:
        return "", f"state 只允许 {'/'.join(VALID_STATES)}，收到：{raw!r}"
    return state, ""


def parse_until(raw: Any) -> tuple[datetime | None, str]:
    """until 解析：空=长期有效；ISO8601（可带 Z/+08:00）；纯日期=当日 23:59:59（本地）。

    不带时区的按 Asia/Shanghai（+08:00）解释——账号主只在这一个时区活动。
    """
    txt = str(raw or "").strip()
    if not txt:
        return None, ""
    s = txt.replace("Z", "+00:00").replace("z", "+00:00")
    try:
        if len(s) == 10:
            day = date.fromisoformat(s)
            dt = datetime.combine(day, time(23, 59, 59))
        else:
            dt = datetime.fromisoformat(s)
    except ValueError:
        return None, ("until 不是合法时间（ISO8601，如 2026-12-08T08:00:00+08:00；"
                      "或日期 2026-12-08 = 当日 23:59）")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone(TZ_OFFSET))
    return dt, ""


def _local_str(dt: datetime | None) -> str:
    if not dt:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (dt.astimezone(timezone.utc) + TZ_OFFSET).strftime("%Y-%m-%d %H:%M")


def _iso_str(dt: datetime | None) -> str:
    if not dt:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def shape(row: dict[str, Any] | None) -> dict[str, Any]:
    """把 item_state 行整形为对外返回体（纯函数；过期回落由调用方先处理）。"""
    if not row:
        return {
            "ok": True, "mode": DEFAULT_STATE, "state": DEFAULT_STATE,
            "reason": "未设置，默认决策模式", "changed_by": "", "changed_at": "",
            "changed_at_iso": "", "until": "", "until_iso": "",
            "expired": False, "default": True, "source": SOURCE,
        }
    state = str(row.get("state") or "").strip().lower()
    if state not in VALID_STATES:
        state = DEFAULT_STATE
    until_at = row.get("until_at")
    return {
        "ok": True, "mode": state, "state": state,
        "reason": str(row.get("reason") or ""),
        "changed_by": str(row.get("changed_by") or ""),
        "changed_at": _local_str(row.get("changed_at")),
        "changed_at_iso": _iso_str(row.get("changed_at")),
        "until": _local_str(until_at), "until_iso": _iso_str(until_at),
        "expired": bool(row.get("expired")),
        "expired_from": str(row.get("expired_from") or ""),
        "default": False, "source": SOURCE,
    }


# ── 读 ────────────────────────────────────────────────────────────────────
def get_mode() -> dict[str, Any]:
    """读当前模式；until 到期 → 落库回落 decision 并注明（读一次只回写一次）。"""
    try:
        ensure_schema()
        row = _one(
            """select state, reason, changed_by, changed_at, until_at,
                      (until_at is not null and until_at <= now()) as expired
                 from mem.item_state
                where subject_type = %s and subject_id = %s""",
            (SUBJECT_TYPE, SUBJECT_ID),
        )
    except Exception as exc:
        log.warning("work_mode 读取失败（fail-safe=decision）：%s", exc)
        return {
            "ok": False, "mode": DEFAULT_STATE, "state": DEFAULT_STATE,
            "reason": f"读取失败，按决策模式处理：{exc}", "changed_by": "",
            "changed_at": "", "changed_at_iso": "", "until": "", "until_iso": "",
            "expired": False, "default": True, "error": str(exc), "source": SOURCE,
        }
    if row and row.get("expired") and str(row.get("state") or "") in VALID_STATES:
        row = _fallback_to_decision(row)
    return shape(row)


def _fallback_to_decision(row: dict[str, Any]) -> dict[str, Any]:
    """until 到期自动回落：state=decision，reason 记一笔，until_at 置空防重复触发。"""
    prev = str(row.get("state") or "")
    prev_until = _local_str(row.get("until_at"))
    note = f"自动回落：until {prev_until or '—'} 到期，由 {prev} 回落 {DEFAULT_STATE}"
    new_reason = f"{row.get('reason') or ''}｜{note}" if row.get("reason") else note
    try:
        updated = _one(
            """update mem.item_state
                  set state = %s, reason = %s, changed_by = 'auto:until',
                      changed_at = now(), until_at = null
                where subject_type = %s and subject_id = %s
                returning state, reason, changed_by, changed_at, until_at""",
            (DEFAULT_STATE, new_reason, SUBJECT_TYPE, SUBJECT_ID),
        )
        _event({
            "action": "auto_fallback", "from": prev, "to": DEFAULT_STATE,
            "until": prev_until, "source": SOURCE, "auto": True,
        })
        if updated:
            updated["expired"] = True
            updated["expired_from"] = prev
            return updated
    except Exception as exc:
        log.warning("work_mode 到期回落写库失败：%s", exc)
    row = dict(row)
    row.update({"state": DEFAULT_STATE, "reason": new_reason, "until_at": None,
                "expired": True, "expired_from": prev})
    return row


# ── 写 ────────────────────────────────────────────────────────────────────
def set_mode(state: str, reason: str = "", until: str = "", by: str = "") -> dict[str, Any]:
    """切换模式并留痕；返回切换后的完整状态（与 get 同形）。

    by 记谁切的（ai_id / page:owner / auto）。state 非 free/decision、until 非法一律拒。
    """
    st, err = validate_state(state)
    if err:
        return {"ok": False, "error": err, "mode": get_mode().get("mode", DEFAULT_STATE)}
    until_dt, err = parse_until(until)
    if err:
        return {"ok": False, "error": err, "mode": get_mode().get("mode", DEFAULT_STATE)}
    if not ensure_schema():
        return {"ok": False, "error": "until_at 列不可用（迁移未应用？），拒绝写入以免状态不一致"}
    actor = str(by or "").strip()[:120] or "auto"
    why = str(reason or "").strip()[:1000]
    prev = _one(
        "select state from mem.item_state where subject_type = %s and subject_id = %s",
        (SUBJECT_TYPE, SUBJECT_ID),
    )
    prev_state = str((prev or {}).get("state") or "")
    try:
        _exec(
            """insert into mem.item_state
                   (subject_type, subject_id, state, reason, changed_by, changed_at, until_at)
               values (%s, %s, %s, %s, %s, now(), %s)
               on conflict (subject_type, subject_id) do update
                  set state = excluded.state,
                      reason = excluded.reason,
                      changed_by = excluded.changed_by,
                      changed_at = now(),
                      until_at = excluded.until_at""",
            (SUBJECT_TYPE, SUBJECT_ID, st, why, actor, until_dt),
        )
    except Exception as exc:
        log.warning("work_mode 写库失败：%s", exc)
        return {"ok": False, "error": f"写库失败：{exc}", "mode": prev_state or DEFAULT_STATE}
    _event({
        "action": "set", "from": prev_state, "to": st, "reason": why,
        "until": _iso_str(until_dt), "by": actor, "changed": prev_state != st, "source": SOURCE,
    })
    out = get_mode()
    if isinstance(out, dict):
        out["changed"] = prev_state != st
        out["prev"] = prev_state
    return out


def _event(payload: dict[str, Any]) -> None:
    """切换留痕：mem.collab_event(type='note', task_id='work_mode')，失败不阻断主流程。"""
    try:
        _exec(
            """insert into mem.collab_event (user_id, type, from_ai, task_id, payload)
               values (%s, 'note', %s, 'work_mode', %s::jsonb)""",
            (DEFAULT_USER, str(payload.get("by") or payload.get("action") or "work_mode"),
             json.dumps(payload, ensure_ascii=False)),
        )
    except Exception as exc:
        log.warning("work_mode 留痕失败（忽略）：%s", exc)


# ── ask 分支（app/asks.py:create_ask 调用）────────────────────────────────
def annotate_ask(res: dict[str, Any], mode_info: dict[str, Any] | None = None) -> dict[str, Any]:
    """给请示返回体加模式语义（只加字段，不改既有字段名/值）。

    free：blocking=false + notify='pending'（登记即走，外发由 M3 邮件通道接手），
          并把 mem.ask.result.notify 标成 pending，M3 可直接扫；
    decision：blocking=true + notify='none'，原语义不变（照旧等拍板）。
    失败（建单被拒）时只附 mode，不附 blocking，免得调用方误判。
    """
    if not isinstance(res, dict):
        return res
    cur = mode_info if isinstance(mode_info, dict) else get_mode()
    mode = str(cur.get("mode") or DEFAULT_STATE)
    if mode not in VALID_STATES:
        mode = DEFAULT_STATE
    out = dict(res)
    out["mode"] = mode
    if not res.get("ok"):
        return out
    if mode == "free":
        out["blocking"] = False
        out["notify"] = "pending"
        out["mode_reason"] = str(cur.get("reason") or "")
        out["notify_persisted"] = _mark_notify_pending(res)
        out["mode_note"] = ("自由模式：请示已登记，不阻塞调用方；邮件推送待 M3 通道接入，"
                            "在此之前台账保持 notify=pending，绝不静默丢弃")
    else:
        out["blocking"] = True
        out["notify"] = "none"
        out["mode_note"] = "决策模式：请示已登记并等待拍板（原阻塞语义不变）"
    return out


def _mark_notify_pending(res: dict[str, Any]) -> bool:
    """把「待通知」落到 mem.ask.result.notify（M3 扫这条发邮件；失败不影响建单）。"""
    ask_id = ((res.get("row") or {}) if isinstance(res.get("row"), dict) else {}).get("id")
    if not ask_id:
        return False
    try:
        _exec(
            """update mem.ask
                  set result = jsonb_set(coalesce(result, '{}'::jsonb), '{notify}',
                                         to_jsonb('pending'::text), true),
                      updated_at = now()
                where id = %s""",
            (ask_id,),
        )
        return True
    except Exception as exc:
        log.warning("ask notify=pending 标记失败（忽略）：%s", exc)
        return False


# ── MCP 工具 ──────────────────────────────────────────────────────────────
def register_work_mode_tools(mcp, need_user) -> None:  # noqa: ANN001
    """MCP 读写口：work_mode_get / work_mode_set（need_user 由 mcp_server 传入）。"""

    @mcp.tool
    def work_mode_get() -> dict[str, Any]:
        """读当前工作模式（只读）：free=能做的直接做、决策点登记即走；decision=决策点阻塞等回复。

        返回 mode/state、生效原因 reason、切换者 changed_by、切换时刻 changed_at、
        到期时间 until、是否过期 expired。until 到期会在此刻自动回落 decision 并注明
        （expired=true、expired_from=原模式）。默认档 decision；库读不到时 fail-safe 也按 decision。
        """
        need_user()
        return get_mode()

    @mcp.tool
    def work_mode_set(state: str, reason: str = "", until: str = "", by: str = "") -> dict[str, Any]:
        """切换工作模式（写，立即生效）：state 只认 free/decision。

        reason 写为什么切（谁在什么场景下定的）；until 可空，给了就到点自动回落 decision
        （ISO8601，如 2026-12-08T08:00:00+08:00；纯日期 2026-12-08 = 当日 23:59）；
        by 写谁切的（ai_id / opencode / page:owner），缺省 auto。
        每次切换都往 mem.collab_event(type='note', task_id='work_mode') 留痕。
        state 非 free/decision、until 非法 → 直接报错不改库。
        """
        user = need_user()
        return set_mode(state, reason, until, by or f"mcp:{user['id']}")


# ── REST 镜像（面板顶部模式条 M2 用；GET 同看板只读口径，POST 走写鉴权）──────
async def http_work_mode_get(request: Request) -> JSONResponse:  # noqa: ARG001
    return JSONResponse(get_mode())


async def http_work_mode_set(request: Request) -> JSONResponse:
    ok, err = write_auth(request)
    if not ok:
        return JSONResponse({"ok": False, "error": f"需要登录会话或 x-review-token（{err}）"},
                            status_code=401)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "请求体不是合法 JSON"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"ok": False, "error": "请求体不是 JSON 对象"}, status_code=400)
    res = set_mode(
        str(body.get("state") or ""),
        str(body.get("reason") or ""),
        str(body.get("until") or ""),
        str(body.get("by") or "page"),
    )
    if not res.get("ok"):
        return JSONResponse(res, status_code=400)
    return JSONResponse(res)


def register_work_mode(mcp) -> None:  # noqa: ANN001
    mcp.custom_route("/console/api/work-mode", methods=["GET"])(http_work_mode_get)
    mcp.custom_route("/console/api/work-mode", methods=["POST"])(http_work_mode_set)
