"""多 AI 协作指挥台（2026-12-01 用户定）。

三件事住进库内真源，供面板在线维护、供派单器与探针在动手前查询：
  1. mem.ai_roster       AI 工具画像 + 派单优先级顺序（不设固定主控，按顺序+能力派单）
  2. mem.allow_deny_rule 动作黑白名单（authorize 判定 allow / deny / ask）
  3. mem.sys_message    系统通知（AI/探针写；面板打开时把未读且 modal 的弹模态框）

约定同 skills.py：DB 走 console._rows/_count 与 task_board._exec；路由用 mcp.custom_route，
/console/api/* 由 ConsoleAuthMiddleware 统一鉴权，这里不额外加装饰器。
"""

from __future__ import annotations

import fnmatch
import inspect
import json
import logging
import os
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from starlette.requests import Request

from .config import DEFAULT_USER, MEM_DSN
from .console import _conn, _count, _one, _rows
from .task_board import _exec

log = logging.getLogger("dsh-zhishu-memory.collab")

_VALID_ROLE = ("worker", "arbiter", "human")
_VALID_HEALTH = ("ok", "degraded", "down", "unknown")
_VALID_LEVEL = ("info", "warn", "critical")
_VALID_EFFECT = ("allow", "deny")
_VALID_SCOPE = ("action", "command", "path", "tool", "domain")
_VALID_MATCH = ("exact", "prefix", "glob", "regex")


def _jsonb(v: Any) -> str:
    return json.dumps(v if v is not None else [], ensure_ascii=False)


def _coerce_struct(v: Any, as_list: bool = False) -> Any:
    """把「JSON 字符串 / 纯文本 / 已是结构」统一成可入 jsonb 的值（t-20261207-1a0c21）。

    事故背景：调用方把纯文本（如 "自测结果，待独立验收"）传给
    acceptance_result/done_items，上游 json.loads 抛错导致整单收口失败（已连续 3 次）。
    容错口径：
      - None / 空串 → None（沿用现有默认值）
      - dict/list/数字/布尔 → 原样返回
      - 能 json.loads 的字符串 → 解析后的结构
      - 解析不了 → as_list=True 包成 [文本]，否则包成 {"text": 文本}——绝不整单失败
    """
    if v is None:
        return None
    if isinstance(v, (dict, list, bool, int, float)):
        return v
    if isinstance(v, (bytes, bytearray)):
        v = v.decode("utf-8", "replace")
    if not isinstance(v, str):
        v = str(v)
    s = v.strip()
    if not s:
        return None
    try:
        return json.loads(s)
    except (TypeError, ValueError):
        return [s] if as_list else {"text": s}


# ── AI 画像 roster ────────────────────────────────────────────────────────────

def roster_list(user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    rows = _rows(
        """select id, name, model, vendor, pros, cons, scenarios, capabilities,
                  entrypoint, is_free, is_preferred, preferred_order, enabled, role,
                  health_status, health_note, last_health_at, current_task_id,
                  meta, created_at, updated_at
           from mem.ai_roster where user_id=%s
           order by preferred_order asc, id asc""",
        (uid,),
    )
    return {"ok": True, "roster": rows}


def roster_save(ai_id: str, name: str = "", model: str = "", vendor: str = "",
                pros: str = "", cons: str = "", scenarios: str = "",
                capabilities: Any = None, entrypoint: str = "",
                is_free: bool | None = None, is_preferred: bool | None = None,
                preferred_order: int | None = None, enabled: bool | None = None,
                role: str | None = None, health_status: str | None = None,
                health_note: str = "", current_task_id: str = "",
                meta: Any = None, user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    aid = (ai_id or "").strip().lower()
    if not aid:
        raise ValueError("id 不能为空")
    if len(aid) > 96:
        raise ValueError("id 最长 96 字符")
    role_v = (role or "worker").strip()
    if role_v not in _VALID_ROLE:
        raise ValueError(f"role 只能是 {'/'.join(_VALID_ROLE)}")
    health_v = (health_status or "unknown").strip()
    if health_v not in _VALID_HEALTH:
        raise ValueError(f"health_status 只能是 {'/'.join(_VALID_HEALTH)}")

    old = _rows("select id from mem.ai_roster where user_id=%s and id=%s", (uid, aid))
    tags = capabilities if isinstance(capabilities, list) else []
    _exec(
        """
        insert into mem.ai_roster
            (id, user_id, name, model, vendor, pros, cons, scenarios, capabilities,
             entrypoint, is_free, is_preferred, preferred_order, enabled, role,
             health_status, health_note, current_task_id, meta, updated_at)
        values (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,
                coalesce(%s,false), coalesce(%s,false), coalesce(%s,100), coalesce(%s,true),
                %s, %s, %s, %s, coalesce(%s,'{}'::jsonb), now())
        on conflict (id) do update set
            name=excluded.name, model=excluded.model, vendor=excluded.vendor,
            pros=excluded.pros, cons=excluded.cons, scenarios=excluded.scenarios,
            capabilities=excluded.capabilities, entrypoint=excluded.entrypoint,
            is_free=coalesce(%s, mem.ai_roster.is_free),
            is_preferred=coalesce(%s, mem.ai_roster.is_preferred),
            preferred_order=coalesce(%s, mem.ai_roster.preferred_order),
            enabled=coalesce(%s, mem.ai_roster.enabled),
            role=excluded.role, health_status=excluded.health_status,
            health_note=excluded.health_note, current_task_id=excluded.current_task_id,
            meta=coalesce(%s, mem.ai_roster.meta), updated_at=now()
        """,
        (aid, uid, (name or aid).strip(), model or "", vendor or "", pros or "", cons or "",
         scenarios or "", _jsonb(tags), entrypoint or "",
         is_free, is_preferred, preferred_order, enabled, role_v, health_v, health_note or "",
         current_task_id or "", meta,
         is_free, is_preferred, preferred_order, enabled, meta),
    )
    log.info("roster saved id=%s order=%s enabled=%s", aid, preferred_order, enabled)
    return {"ok": True, "id": aid}


def roster_delete(ai_id: str, user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    n = _exec("delete from mem.ai_roster where user_id=%s and id=%s", (uid, ai_id))
    return {"ok": True, "id": ai_id, "deleted": n}


def roster_reorder(orders: Any, user_id: str | None = None) -> dict[str, Any]:
    """批量改派单顺序：orders = {ai_id: order, ...}。"""
    uid = user_id or DEFAULT_USER
    items = orders if isinstance(orders, dict) else {}
    for aid, order in items.items():
        _exec("update mem.ai_roster set preferred_order=%s, updated_at=now() "
              "where user_id=%s and id=%s", (int(order), uid, str(aid)))
    return {"ok": True, "updated": len(items)}


# ── 黑白名单 + 授权判定 ──────────────────────────────────────────────────────

def rules_list(user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    rows = _rows(
        """select id, effect, scope, pattern, match, ai_id, reason, enabled,
                  created_at, updated_at
           from mem.allow_deny_rule where user_id=%s order by effect desc, id asc""",
        (uid,),
    )
    allow_n = sum(1 for r in rows if r["effect"] == "allow")
    return {"ok": True, "rules": rows, "counts": {"allow": allow_n, "deny": len(rows) - allow_n}}


def rule_save(rule_id: str = "", effect: str = "deny", scope: str = "action",
              pattern: str = "", match: str = "glob", ai_id: str = "",
              reason: str = "", enabled: bool = True,
              user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    eff = (effect or "deny").strip()
    scp = (scope or "action").strip()
    mth = (match or "glob").strip()
    if eff not in _VALID_EFFECT:
        raise ValueError(f"effect 只能是 {'/'.join(_VALID_EFFECT)}")
    if scp not in _VALID_SCOPE:
        raise ValueError(f"scope 只能是 {'/'.join(_VALID_SCOPE)}")
    if mth not in _VALID_MATCH:
        raise ValueError(f"match 只能是 {'/'.join(_VALID_MATCH)}")
    pat = (pattern or "").strip()
    if not pat:
        raise ValueError("pattern 不能为空")
    rid = (rule_id or "").strip()
    if rid:
        n = _exec(
            """update mem.allow_deny_rule set effect=%s, scope=%s, pattern=%s, match=%s,
                    ai_id=%s, reason=%s, enabled=%s, updated_at=now()
               where user_id=%s and id=%s""",
            (eff, scp, pat, mth, ai_id or "", reason or "", bool(enabled), uid, rid),
        )
        if n == 0:
            raise ValueError(f"规则 {rid} 不存在")
        return {"ok": True, "id": rid, "updated": n}
    _exec(
        """insert into mem.allow_deny_rule (user_id, effect, scope, pattern, match, ai_id, reason, enabled)
           values (%s,%s,%s,%s,%s,%s,%s,%s)""",
        (uid, eff, scp, pat, mth, ai_id or "", reason or "", bool(enabled)),
    )
    return {"ok": True, "created": True}


def rule_delete(rule_id: str, user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    n = _exec("delete from mem.allow_deny_rule where user_id=%s and id=%s", (uid, rule_id))
    return {"ok": True, "id": rule_id, "deleted": n}


def _matched(kind: str, pattern: str, target: str) -> bool:
    t = target or ""
    p = pattern or ""
    try:
        if kind == "exact":
            return t == p
        if kind == "prefix":
            return t.startswith(p)
        if kind == "regex":
            return re.search(p, t) is not None
        return fnmatch.fnmatchcase(t, p)  # glob（默认）
    except re.error:
        log.warning("allow_deny regex 非法 pattern=%s", p)
        return False


def authorize(ai_id: str, scope: str, target: str,
              user_id: str | None = None) -> dict[str, Any]:
    """动手前判定：deny 一票否决 > 具体 AI 的白名单 > 全体白名单 > 默认 ask。"""
    uid = user_id or DEFAULT_USER
    rows = _rows(
        """select id, effect, scope, pattern, match, ai_id, reason
           from mem.allow_deny_rule
           where user_id=%s and enabled
             and scope=%s and (ai_id='' or ai_id=%s)
           order by (ai_id='') asc, id asc""",
        (uid, scope, (ai_id or "").strip()),
    )
    allowed = None
    for r in rows:
        if not _matched(str(r["match"]), str(r["pattern"]), target or ""):
            continue
        if r["effect"] == "deny":
            return {"ok": True, "decision": "deny", "rule_id": r["id"],
                    "reason": r["reason"] or "命中黑名单"}
        if allowed is None:
            allowed = r
    if allowed is not None:
        return {"ok": True, "decision": "allow", "rule_id": allowed["id"],
                "reason": allowed["reason"] or "命中白名单"}
    return {"ok": True, "decision": "ask", "rule_id": None,
            "reason": "未命中任何白名单，默认转人工确认"}


# ── 系统通知 sys_message ─────────────────────────────────────────────────────

def message_list(unread: bool | None = None, modal: bool | None = None,
                 limit: int = 50, user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    where = ["user_id=%s", "active=true", "(expires_at is null or expires_at>now())"]
    params: list[Any] = [uid]
    if unread is True:
        where.append("acked=false")
    elif unread is False:
        where.append("acked=true")
    if modal is not None:
        where.append("modal=%s")
        params.append(bool(modal))
    sql = ("select id, level, title, body, source, modal, acked, acked_at, created_at "
           "from mem.sys_message where " + " and ".join(where) +
           " order by created_at desc limit %s")
    params.append(max(1, min(int(limit), 200)))
    rows = _rows(sql, tuple(params))
    unread_n = _count(
        """select count(*) as n from mem.sys_message
           where user_id=%s and active=true and acked=false
             and (expires_at is null or expires_at>now())""", (uid,))
    return {"ok": True, "messages": rows, "unread": int(unread_n or 0)}


def message_create(title: str, body: str = "", level: str = "info", source: str = "",
                   modal: bool = False, expires_at: str = "",
                   user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    lvl = (level or "info").strip()
    if lvl not in _VALID_LEVEL:
        raise ValueError(f"level 只能是 {'/'.join(_VALID_LEVEL)}")
    t = (title or "").strip()
    if not t:
        raise ValueError("title 不能为空")
    exp = (expires_at or "").strip() or None
    _exec(
        """insert into mem.sys_message (user_id, level, title, body, source, modal, expires_at)
           values (%s,%s,%s,%s,%s,%s,%s)""",
        (uid, lvl, t[:200], body or "", source or "", bool(modal), exp),
    )
    log.info("sys_message created level=%s source=%s modal=%s title=%s", lvl, source, modal, t)
    return {"ok": True}


def message_read(ids: Any = None, mark_all: bool = False,
                 user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    if mark_all:
        n = _exec("update mem.sys_message set acked=true, acked_at=now() "
                  "where user_id=%s and acked=false", (uid,))
        return {"ok": True, "acked": n}
    want = [str(i) for i in (ids or []) if str(i).isdigit()]
    if not want:
        return {"ok": True, "acked": 0}
    placeholders = ",".join(["%s"] * len(want))
    n = _exec(
        f"update mem.sys_message set acked=true, acked_at=now() "
        f"where user_id=%s and acked=false and id in ({placeholders})",
        (uid, *want),
    )
    return {"ok": True, "acked": n}


# ── 聚合视图：一屏看「谁在干什么」 ────────────────────────────────────────────

def overview(user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    roster = _rows(
        """select r.*, coalesce(c.running,0) as running, coalesce(c.waiting,0) as waiting,
                  c.oldest_wait
           from mem.ai_roster r
           left join (
             select payload->>'ai_id' as ai_id,
                    count(*) filter (where col='running') as running,
                    count(*) filter (where col='waiting') as waiting,
                    min(created_at) filter (where col='waiting') as oldest_wait
             from mem.task_board
             where user_id=%s and col in ('running','waiting')
             group by 1
           ) c on c.ai_id = r.id
           where r.user_id=%s order by r.preferred_order asc, r.id asc""",
        (uid, uid),
    )
    counts = _rows(
        """select col, count(*) as n from mem.task_board
           where user_id=%s group by col""", (uid,))
    cmap = {c["col"]: int(c["n"]) for c in counts}
    unread = _count(
        """select count(*) as n from mem.sys_message
           where user_id=%s and active=true and acked=false
             and (expires_at is null or expires_at>now())""", (uid,))
    trows = _rows("select state, count(*) as n from mem.collab_task where user_id=%s group by state", (uid,))
    tmap = {c["state"]: int(c["n"]) for c in trows}
    recent_events = events_list(limit=8, user_id=uid)["events"]
    rules = rules_list(uid)
    return {
        "ok": True,
        "roster": roster,
        "counts": {
            "running": cmap.get("running", 0),
            "waiting": cmap.get("waiting", 0),
            "attention": cmap.get("attention", 0),
            "done": cmap.get("done", 0),
            "plan": cmap.get("plan", 0),
            "review": cmap.get("review", 0),
        },
        "collab_tasks": {k: tmap.get(k, 0) for k in
                          ("pending", "dispatched", "claimed", "running",
                           "done", "failed", "reassigned", "escalated")},
        "recent_events": recent_events,
        "unread_messages": int(unread or 0),
        "rules_counts": rules.get("counts", {"allow": 0, "deny": 0}),
    }


# ── 协作任务 / 事件流 / 自动派单 / 超时改派 / 探针上报（第二批） ──────────────

HEARTBEAT_TIMEOUT_MIN = max(1, int(os.getenv("COLLAB_HEARTBEAT_TIMEOUT_MIN") or "20"))

# 自动派单在线窗口（t-20261209-87167d）：last_seen_at 超过这个时间没心跳的渠道
# 视为离线，不参与自动派单/超时改派。事故靶子：trae-cn health_status 长期 ok
# 但实际长期离线，_pick_ai 只看 health_status 把它反复选中。
AI_ONLINE_WINDOW = timedelta(hours=2)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _event(type_: str, from_ai: str = "", to_ai: str = "", task_id: str = "",
           payload: Any = None, user_id: str | None = None) -> None:
    _exec(
        """insert into mem.collab_event (user_id, type, from_ai, to_ai, task_id, payload)
           values (%s,%s,%s,%s,%s,%s::jsonb)""",
        (user_id or DEFAULT_USER, type_, from_ai or "", to_ai or "", task_id or "",
         json.dumps(payload if payload is not None else {}, ensure_ascii=False)),
    )


def _roster_meta(ai_id: str, user_id: str | None = None) -> dict[str, str]:
    """从 ai_roster 取模型/供应商/工具来源（日志 payload 规范写入点）。"""
    uid = user_id or DEFAULT_USER
    row = _one("select model, vendor, tool_type from mem.ai_roster "
               "where user_id=%s and id=%s", (uid, (ai_id or "").strip()))
    if not row:
        return {"model": "", "vendor": "", "tool": ""}
    return {"model": str(row.get("model") or ""), "vendor": str(row.get("vendor") or ""),
            "tool": str(row.get("tool_type") or "")}


def _run_log(task_id: str, event: str, ai_id: str = "", state_before: str = "",
             state_after: str = "", model: str = "", vendor: str = "", tool: str = "",
             via: str = "", note: str = "", anchor: str = "",
             done_items: Any = None, undone_items: Any = None,
             acceptance: Any = None, user_id: str | None = None,
             run_id: str = "", ended: bool = False) -> int:
    """任务执行日志写入（t-20261202-6a183f）：每次状态迁移落一行。

    done_items/undone_items/acceptance 走 _coerce_struct 容错（t-20261207-1a0c21）：
    纯文本自动包成 [] / {"text": ...}，不因 json.loads 失败丢整条 run_log。
    """
    done_items = _coerce_struct(done_items, as_list=True)
    undone_items = _coerce_struct(undone_items, as_list=True)
    acceptance = _coerce_struct(acceptance)
    _exec(
        """insert into mem.task_run_log
             (user_id, task_id, run_id, seq, ai_id, model, vendor, tool, via, event,
              state_before, state_after, done_items, undone_items,
              acceptance_result, anchor, note, started_at, ended_at)
           values (%s,%s,%s,
             (select coalesce(max(seq),0)+1 from mem.task_run_log
               where user_id=%s and task_id=%s),
             %s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s,
             now(), case when %s then now() else null end)""",
        (user_id or DEFAULT_USER, task_id, run_id,
         user_id or DEFAULT_USER, task_id,
         (ai_id or "")[:100], (model or "")[:100], (vendor or "")[:100],
         (tool or "")[:100], (via or "")[:20], event,
         (state_before or "")[:30], (state_after or "")[:30],
         _jsonb(done_items), _jsonb(undone_items), _jsonb(acceptance),
         (anchor or "")[:300], (note or "")[:500], bool(ended)),
    )
    return 1


def _pick_ai(capability: str = "", exclude: set[str] | None = None,
             user_id: str | None = None) -> dict[str, Any] | None:
    """自动主控选人（t-20261209-87167d 修复）：只派在线渠道。

    过滤口径：enabled + health_status='ok' + not manual_only +
    last_seen_at 在 AI_ONLINE_WINDOW 内（last_seen_at 为空=从未被认领/心跳过，
    视为不可自动派）。无候选返回 None（调用方留 pending/升级，不硬派）。
    事故靶子：trae-cn health_status 长期 ok 但实际离线，worker 干完活
    progress/finish 被归属校验拒绝，卡永远挂 dispatched。
    """
    uid = user_id or DEFAULT_USER
    skip = exclude or set()
    since = _utcnow() - AI_ONLINE_WINDOW
    cands = [r for r in _rows(
        """select * from mem.ai_roster
            where user_id=%s and enabled and health_status='ok'
              and not manual_only
              and last_seen_at is not null and last_seen_at > %s
            order by preferred_order asc, id asc""",
        (uid, since))
        if r["id"] not in skip]
    if not cands:
        return None
    if capability:
        want = [c for c in cands if capability in (c.get("capabilities") or [])]
        if want:
            return want[0]
    return cands[0]


def _parse_dt(s: Any) -> datetime | None:
    s = str(s or "").strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def _roi_calc(importance: int, urgency: int) -> tuple[float, str]:
    """四象限/ROI 算分（口径 cloud/owner/roi-model-20261202.md）：
    roi_score = round(importance*2 + urgency*1.5, 1)；
    Q1 imp>=4&urg>=4 / Q2 imp>=4&urg<4 / Q3 imp<4&urg>=4 / Q4 其余。"""
    imp = max(1, min(5, int(importance or 3)))
    urg = max(1, min(5, int(urgency or 3)))
    roi = round(imp * 2.0 + urg * 1.5, 1)
    if imp >= 4 and urg >= 4:
        q = "Q1"
    elif imp >= 4:
        q = "Q2"
    elif urg >= 4:
        q = "Q3"
    else:
        q = "Q4"
    return roi, q


def _heuristic_roi(title: str, kind: str, deadline: Any) -> tuple[int, int]:
    """缺省启发式初值（t-20261202-a23843）：标题含 地基/阻塞/返修/P0 → imp5/urg4；
    48h 内截止 → urg+1；其余 imp3/urg3。调用方收到 heuristics=true 自行复核。"""
    t = (title or "").lower()
    imp, urg = 3, 3
    if any(k in t for k in ("地基", "阻塞", "返修", "p0", "闭环")):
        imp, urg = 5, 4
    if _parse_dt(deadline):
        import datetime as _dt

        try:
            dl = _parse_dt(deadline)
            hours = (dl - _dt.datetime.now(_dt.timezone.utc)).total_seconds() / 3600
            if 0 < hours <= 72:
                urg = min(5, urg + 1)
        except Exception:  # noqa: BLE001
            pass
    return imp, urg


def role_preflight_block(post: dict[str, Any] | None) -> str:
    """角色前提块（t-20261202-54432b③，54432b/4262c5 共用拼接口径）：
    以职能角色 mem.post 为前提拼块（name/duties/rules_refs/context_pack_path/handover_doc_path），
    工具通道只作绑定提示——不再拿工具名当角色。post 缺省返回空串（向后兼容）。"""
    if not post:
        return ""
    refs = post.get("rules_refs") or []
    ref_txt = "、".join(
        (r.get("path") if isinstance(r, dict) else str(r)) for r in refs if r) or "无"
    return "\n".join([
        "## 角色前提（职能 post，身份以此为准；工具只决定通道）",
        f"- post: {post.get('id') or ''}（{post.get('name') or ''}）",
        f"- 职责: {post.get('duties') or '见交接包'}",
        f"- 规则引用: {ref_txt}",
        f"- 上下文包: {post.get('context_pack_path') or '无'}",
        f"- 交接文档: {post.get('handover_doc_path') or '无'}",
        f"- 绑定工具通道: {post.get('bound_tool') or '未绑定'}",
    ])


def task_create(title: str, kind: str = "task", capability: str = "",
requirement: str = "", parent_card: str = "", brief: Any = None,
deadline: Any = None, want_ai: str = "", want_model: str = "",
want_post: str = "",
importance: int = 0, urgency: int = 0,
user_id: str | None = None) -> dict[str, Any]:
    """brief=交底包 {background,constraints[],do[],dont[],acceptance[],acceptance_check,handoff_hint,review_by}；
    deadline=ISO 时间串。让承接 AI 0 上下文也能开工、知道怎么验收、超时找谁。
    want_post=承接职能角色（mem.post.id，如 post:java-backend）；want_ai=承接工具通道。
    want_post 优先：dispatch 按 post.bound_tool 落通道；留空则沿用 want_ai/自动选。
    importance/urgency 缺省时按标题/截止启发式取初值（返回 heuristics=true 提示复核）。"""
    uid = user_id or DEFAULT_USER
    t = (title or "").strip()
    if not t:
        raise ValueError("title 不能为空")
    # 模板 v1 必填校验（t-20261202-34da4e）：MCP register 显式传 brief_json 时生效；
    # console /collab/task/create 与旧调用方不传 → 跳过，保持向后兼容。
    _ex = inspect.stack()[1]
    bjson = str((_ex.frame.f_locals or {}).get("brief_json") or "")
    # 显式给了 brief_json 就必须过 v1 必填（MCP register）；console /task/create 不传 → 跳过。
    if bjson.strip() and isinstance(brief, dict):
        miss = validate_card_brief(brief)
        if miss:
            raise ValueError("任务卡模板 v1 缺项：" + ",".join(miss))
    wp = str(want_post or "").strip()
    if wp:
        prow = _one("select * from mem.post where user_id=%s and id=%s", (uid, wp))
        if not prow:
            raise ValueError(f"指定的职能角色不存在: {wp}")
        if not prow["enabled"]:
            raise ValueError(f"指定的职能角色已停用: {wp}")
    tid = "t-" + datetime.now().strftime("%Y%m%d") + "-" + secrets.token_hex(3)
    if importance and urgency:
        imp, urg, heuristics = int(importance), int(urgency), False
    else:
        imp, urg = _heuristic_roi(t, kind, deadline)
        heuristics = True
    roi, quad = _roi_calc(imp, urg)
    _exec(
        """insert into mem.collab_task
             (id, user_id, title, kind, capability, requirement, parent_card, state, brief, deadline,
              want_ai, want_model, want_post, importance, urgency, roi_score, quadrant)
           values (%s,%s,%s,%s,%s,%s,%s,'pending',%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (tid, uid, t[:200], kind or "task", capability or "", requirement or "", parent_card or "",
         json.dumps(brief if isinstance(brief, dict) else {}, ensure_ascii=False), _parse_dt(deadline),
         str(want_ai or "")[:60], str(want_model or "")[:200], wp[:60], imp, urg, roi, quad))
    _event("note", to_ai="", task_id=tid, payload={"title": t, "kind": kind or "task",
                                                   "roi": roi, "quadrant": quad}, user_id=uid)
    log.info("collab task created %s kind=%s roi=%.1f quadrant=%s heuristics=%s",
             tid, kind, roi, quad, heuristics)
    # MCP 回执附带角色前提块（54432b③）：want_post 有值时以 post 拼块，供转发话术直接用。
    post_block = ""
    if wp:
        prow = _one("select * from mem.post where user_id=%s and id=%s", (uid, wp))
        post_block = role_preflight_block(prow)
    return {"ok": True, "id": tid, "roi_score": roi, "quadrant": quad,
            "importance": imp, "urgency": urg, "heuristics": heuristics,
            "want_post": wp, "post_block": post_block}


CARD_BRIEF_REQUIRED = ("task_id", "type", "priority", "references",
                       "handoff_brief", "acceptance")


def validate_card_brief(brief: dict[str, Any]) -> list[str]:
    """任务卡模板 v1 必填校验（t-20261202-34da4e）：返回缺项列表，空=通过。

    兼容：deliverables/acceptance 可为列表或换行字符串；references 可为列表或字符串；
    background/goal/scope_do/scope_not/references/acceptance 正文允许在任意一层（顶层）。
    """
    if not isinstance(brief, dict) or not brief:
        return ["brief 为空"]
    miss = [k for k in CARD_BRIEF_REQUIRED if k not in brief]
    return miss


_TASK_META_FIELDS = ("id", "title", "kind", "capability", "requirement", "state",
                     "ai_id", "attempt", "max_attempt", "created_at", "updated_at",
                     "deadline", "importance", "urgency", "roi_score", "quadrant",
                     "want_ai", "want_post", "want_model", "parent_card")


def _task_public_row(t: dict[str, Any]) -> dict[str, Any]:
    """固定字段集 + brief 交底包（t-20261202-34da4e）：不再裸倒整行。"""
    row = {k: t.get(k) for k in _TASK_META_FIELDS}
    b = t.get("brief") or {}
    if isinstance(b, str):
        try:
            b = json.loads(b)
        except Exception:  # noqa: BLE001
            b = {}
    row["background"] = (b or {}).get("background") or ""
    row["references"] = (b or {}).get("references") or []
    row["deliverables"] = (b or {}).get("deliverables") or []
    row["acceptance"] = (b or {}).get("acceptance") or []
    row["handoff_brief"] = (b or {}).get("handoff_brief") or ""
    row["review_by"] = (b or {}).get("review_by") or ""
    row["missing_refs"] = not bool(row["references"])
    return row


def task_list(state: str = "", limit: int = 100, sort: str = "roi",
              quadrant: str = "", parent_card: str = "",
              user_id: str | None = None) -> dict[str, Any]:
    """任务列表：state 过滤；sort=roi（默认，roi_score desc, created_at asc）或 deadline；
    quadrant=Q1..Q4 过滤；parent_card=父任务 id（传父=只拉该父的子级，树视图懒加载用；
    不传=根级全量）。返回固定元信息字段 + 交底包关键字段（不裸倒 brief_jsonb）。"""
    uid = user_id or DEFAULT_USER
    lim = max(1, min(int(limit), 500))
    where = ["user_id=%s"]
    params: list[Any] = [uid]
    if state:
        where.append("state=%s")
        params.append(state)
    if quadrant and quadrant in ("Q1", "Q2", "Q3", "Q4"):
        where.append("quadrant=%s")
        params.append(quadrant)
    if parent_card:
        where.append("parent_card=%s")
        params.append(parent_card)
    wsql = " and ".join(where)
    order = ("roi_score desc, created_at asc" if sort == "roi" else "deadline asc nulls last, created_at asc")
    rows = _rows(f"select * from mem.collab_task where {wsql} order by {order} limit %s",
                 (*params, lim))
    tasks = [_task_public_row(r) for r in rows]
    return {"ok": True, "count": len(tasks),
            "missing_refs_count": sum(1 for x in tasks if x["missing_refs"]),
            "tasks": tasks}


def events_list(limit: int = 80, task_id: str = "",
                user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    lim = max(1, min(int(limit), 300))
    if task_id:
        rows = _rows("select * from mem.collab_event where user_id=%s and task_id=%s "
                     "order by ts desc limit %s", (uid, task_id, lim))
    else:
        rows = _rows("select * from mem.collab_event where user_id=%s "
                     "order by ts desc limit %s", (uid, lim))
    return {"ok": True, "events": rows}


def dispatch(task_id: str, capability: str | None = None, ai_id: str | None = None,
             user_id: str | None = None, force: bool = False) -> dict[str, Any]:
    """派单：显式 ai_id > want_post→post.bound_tool > 任务 want_ai > 按能力/顺序自动选。

    重复派单防线（t-20261203-f68264）：run_log 已有 finish 痕迹（任意时间）或近 24h
    progress/heartbeat 痕迹 → 拒绝派单并返回既有证据摘要（blocked 留痕，
    fail_code=duplicate_dispatch）；force=true 应急旁路（dispatch_forced 留痕）。
    依赖前置校验（t-20261202-b2f346）：任一 depends-on 前置非 done → 拒绝派单并提示前置 id；
    force=true 应急旁路（留痕 run_log）。主流程语义不变，只加两道阻塞闸。
    """
    uid = user_id or DEFAULT_USER
    t = _one("select * from mem.collab_task where user_id=%s and id=%s", (uid, task_id))
    if not t:
        raise ValueError(f"任务 {task_id} 不存在")
    # 闸一：重复派单防线（t-20261203-f68264）——先看执行痕迹，再看依赖。
    ev = _recent_evidence(task_id, uid)
    if ev["count"]:
        if not force:
            msg = ("派单被拒：该卡已有执行痕迹（finish 或近 24h progress/heartbeat），"
                   "疑似重复派单；先核对既有交付再决定，确需重派用 force=true 并留痕。")
            _run_log(task_id, "blocked", ai_id=str(t.get("ai_id") or ""),
                     state_before=str(t.get("state") or ""), state_after=str(t.get("state") or ""),
                     note=msg, user_id=uid)
            _event("blocked", from_ai="dispatcher", task_id=task_id,
                   payload={"fail_code": "duplicate_dispatch",
                            "evidence": ev["rows"][:5]}, user_id=uid)
            return {"ok": False, "fail_code": "duplicate_dispatch", "error": msg,
                    "evidence": ev["rows"]}
        _run_log(task_id, "dispatch_forced", ai_id=str(t.get("ai_id") or ""),
                 state_before=str(t.get("state") or ""),
                 note=f"force 旁路：已有执行痕迹 {ev['count']} 条仍重派", user_id=uid)
    pending = _pending_deps(task_id, uid)
    if pending and not force:
        msg = "前置未完成：" + ",".join(pending)
        _run_log(task_id, "blocked", ai_id=str(t.get("ai_id") or ""),
                 state_before=str(t.get("state") or ""), state_after=str(t.get("state") or ""),
                 note="派单被拒：" + msg, user_id=uid)
        _event("blocked", from_ai="dispatcher", task_id=task_id,
               payload={"pending": pending}, user_id=uid)
        return {"ok": False, "error": msg, "blocked_by": pending}
    if pending and force:
        _run_log(task_id, "dispatch_forced", ai_id=str(t.get("ai_id") or ""),
                 state_before=str(t.get("state") or ""),
                 note="force 旁路派单：前置未完成 " + ",".join(pending), user_id=uid)
    cap = t["capability"] if capability is None else capability
    # 双轨解析（t-20261202-54432b）：显式 ai_id > want_post→post.bound_tool > want_ai > 自动选。
    chosen = ""
    wp = str(t.get("want_post") or "").strip()
    if wp and not str(ai_id or "").strip():
        prow = _one("select * from mem.post where user_id=%s and id=%s and enabled", (uid, wp))
        if prow:
            chosen = str(prow["bound_tool"] or "").strip()
    if not chosen:
        chosen = str((ai_id or "")).strip() or str(t.get("want_ai") or "").strip()
    if chosen:
        row = _one("select * from mem.ai_roster where user_id=%s and id=%s", (uid, chosen))
        if not row:
            raise ValueError(f"指定的 AI 不存在: {chosen}")
        if not row["enabled"]:
            raise ValueError(f"指定的 AI 已停用: {chosen}")
        if row["health_status"] == "down":
            raise ValueError(f"指定的 AI 健康=down，换一个或先救援: {chosen}")
        ai = row
    else:
        ai = _pick_ai(cap, exclude={t["ai_id"]} if t["ai_id"] else set(), user_id=uid)
    nxt = int(t["attempt"]) + 1
    if not ai:
        _exec("update mem.collab_task set state='escalated', fail_code='no_ai', "
              "fail_msg='无可用 AI', updated_at=now() where user_id=%s and id=%s", (uid, task_id))
        _event("escalate", from_ai="dispatcher", task_id=task_id,
               payload={"reason": "无可用 AI"}, user_id=uid)
        return {"ok": False, "error": "无可用 AI，已升级"}
    _exec("""update mem.collab_task set state='dispatched', ai_id=%s, attempt=%s,
            fail_code='', fail_msg='', heartbeat_at=null, updated_at=now()
            where user_id=%s and id=%s""", (ai["id"], nxt, uid, task_id))
    _event("dispatch", from_ai="dispatcher", to_ai=ai["id"], task_id=task_id,
           payload={"capability": cap, "attempt": nxt, "want_model": str(t.get("want_model") or ""),
                     "forced": bool(chosen)}, user_id=uid)
    # 双表对账（t-20261207-1a0c21）：dispatch 成功后 run_log 必须留一行，
    # 否则事件流有 dispatch、执行日志没有，事后无法按 run_log 复盘到「谁派的」。
    meta = _roster_meta(str(ai["id"]), uid)
    _run_log(task_id, "dispatch", ai_id=str(ai["id"]),
             state_before=str(t.get("state") or ""), state_after="dispatched",
             model=meta["model"], vendor=meta["vendor"], tool=meta["tool"], via="dispatcher",
             note=(f"attempt={nxt} want_ai={str(t.get('want_ai') or '') or '-'} "
                   f"want_post={str(t.get('want_post') or '') or '-'} "
                   f"capability={cap or '-'} forced={bool(chosen)}")[:500],
             user_id=uid)
    log.info("dispatch %s -> %s (attempt=%d)", task_id, ai["id"], nxt)
    return {"ok": True, "id": task_id, "ai_id": ai["id"], "name": ai["name"], "attempt": nxt}


def _raw_task_id(task_id: str) -> str:
    """依赖边里的节点 id 形如 `task:t-xxx`，工具传入多为裸 `t-xxx`——统一成裸 id。"""
    t = (task_id or "").strip()
    return t[len("task:"):] if t.startswith("task:") else t


_EDGE_RELATIONS = ("derives", "plan", "splits-to", "governed-by",
                   "depends-on", "refs", "references", "related", "evidence",
                   "implements", "executed-by", "part-of", "blocks")


def _edge_rel_err(rel: str) -> str:
    return f"relation 只允许 {'/'.join(_EDGE_RELATIONS)}（收到：{rel or '空'}）"


# 节点 id 前缀白名单：必须是「已知实体类型」或「<user_id>:topic:<主题>」。
_EDGE_ID_TYPES = ("task", "doc", "rule", "idea", "agent", "ask", "run",
                   "board_card", "project")


def _edge_node_kind(node_id: str, user_id: str) -> tuple[str, str]:
    """解析 node_id → (类型, 主键值)。

    支持两种写法：
      - 带类型前缀：`task:t-xxx` / `doc:cloud/owner/x.md` / `project:zhishu-web` /
        `owner:topic:默认公开`
      - doc/rule 直接用路径（历史 edge 里大量如此，兼容）：`cloud/owner/x.md`、`projects/yyy.md#L1`
    裸 id（既非已知前缀、也不像路径）一律拒绝。
    """
    nid = (node_id or "").strip()
    if not nid:
        return "", ""
    head, sep, tail = nid.partition(":")
    if sep and head in _EDGE_ID_TYPES:
        return head, tail
    # topic：`<user_id>:topic:<主题>`（三段式，service.remember 写的就是这个形态）
    parts = nid.split(":", 2)
    if len(parts) == 3 and parts[0] == user_id and parts[1] == "topic" and parts[2].strip():
        return "topic", parts[2]
    # doc/rule 路径形态：含 "/" 或 ".md" 视为文档路径
    if "/" in nid or nid.endswith(".md"):
        return "doc", nid
    return "", ""


def _entity_exists(kind: str, key: str, user_id: str) -> bool:
    """节点是否为库内真实实体（防悬空边）。"""
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            if kind == "task":
                cur.execute("select 1 from mem.collab_task where user_id=%s and id=%s limit 1",
                            (user_id, key))
            elif kind in ("doc", "rule"):
                cur.execute("select 1 from mem.doc where user_id=%s and path=%s limit 1",
                            (user_id, key))
            elif kind == "idea":
                cur.execute("select 1 from mem.idea where user_id=%s and id=%s limit 1",
                            (user_id, key))
            elif kind == "agent":
                cur.execute("select 1 from mem.ai_roster where user_id=%s and id=%s limit 1",
                            (user_id, key))
            elif kind == "ask":
                cur.execute("select 1 from mem.ask where user_id=%s and ask_key=%s limit 1",
                            (user_id, key))
            elif kind == "run":
                cur.execute("select 1 from mem.task_run_log where user_id=%s and run_id=%s "
                            "limit 1", (user_id, key))
            elif kind == "board_card":
                cur.execute("select 1 from mem.task_board where user_id=%s and card_key=%s "
                            "limit 1", (user_id, key))
            elif kind == "project":
                # 项目实体存 mem.entity，id 形态 project:<key>（防悬空边）
                cur.execute("select 1 from mem.entity where user_id=%s and id=%s limit 1",
                            (user_id, f"project:{key}"))
            elif kind == "topic":
                cur.execute("select 1 from mem.entity where user_id=%s and id=%s limit 1",
                            (user_id, f"{user_id}:topic:{key}"))
            else:
                return False
            return cur.fetchone() is not None


def _check_edge_nodes(relation: str, s: str, d: str,
                      user_id: str) -> dict[str, Any] | None:
    """建边前校验：节点可解析 + 库内存在 + depends-on 两端必须都是任务。

    返回 None=通过；否则返回 {"ok": False, "error": ...}。
    """
    sk, sk_key = _edge_node_kind(s, user_id)
    dk, dk_key = _edge_node_kind(d, user_id)
    for tag, nid, kind in (("src", s, sk), ("dst", d, dk)):
        if not kind:
            return {"ok": False,
                    "error": f"{tag} 无法识别为已知实体（需 type: 前缀或文档路径）：{nid}"}
    # 硬约束（t-20261202-6b2333）：depends-on 只许指向 collab_task，
    # 指向 automation 等会永久 blocked（事故样本 t-20261203-2a7c00）。
    if relation == "depends-on":
        if sk != "task" or dk != "task":
            return {"ok": False,
                    "error": "depends-on 两端必须都是 task（指向非任务会导致该卡永久 blocked）"}
    miss = []
    for tag, kind, key in (("src", sk, sk_key), ("dst", dk, dk_key)):
        try:
            if not _entity_exists(kind, key, user_id):
                miss.append(f"{tag}={kind}:{key}")
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"实体校验查询失败（{tag}）：{exc}"}
    if miss:
        return {"ok": False, "error": "悬空边：这些节点在库内不存在 → " + ", ".join(miss)}
    return None


def rel_link(user_id: str, relation: str, src: str, dst: str,
             weight: int = 1) -> dict[str, Any]:
    """建一条实体关系边（t-20261202-34da4e；词表与校验补强 t-20261202-6b2333）。

    语义：src --relation--> dst。node_id 带 type: 前缀（task:/doc:/rule:/board_card: 等），
    也兼容 doc 路径直写（历史数据形态）。重复建边只更新不新增。
    校验：relation 必须在词表内；两端必须能解析且库内存在（禁悬空）；
    depends-on 两端必须都是 task。
    """
    rel = (relation or "").strip()
    if rel not in _EDGE_RELATIONS:
        return {"ok": False, "error": _edge_rel_err(rel)}
    s, d = (src or "").strip(), (dst or "").strip()
    bad = _check_edge_nodes(rel, s, d, user_id)
    if bad:
        return bad
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(
                """insert into mem.edge (src,dst,relation,weight,user_id,updated_at)
                   values (%s,%s,%s,%s,%s,now())
                   on conflict (src,dst,relation)
                   do update set weight=excluded.weight, updated_at=now()
                   returning src,dst,relation,weight""",
                (s, d, rel, max(0, min(int(weight or 1), 10)), user_id),
            )
            row = cur.fetchone()
    return {"ok": True, "src": row[0], "dst": row[1], "relation": row[2],
            "weight": row[3]}


def rel_update(user_id: str, src: str, dst: str, relation: str = "",
               new_relation: str = "", weight: int | None = None) -> dict[str, Any]:
    """改边（t-20261202-6b2333）：只改 relation / weight，端点不可变。

    要换端点请 unlink + link（避免误改语义）。relation 用于定位；留空=取这对端点
    最近一条边。new_relation 给了会跑完整校验（词表 + depends-on + 实体存在性）。
    """
    s, d = (src or "").strip(), (dst or "").strip()
    rel = (relation or "").strip()
    if not s or not d:
        return {"ok": False, "error": "src 与 dst 必填（本工具只改 relation/weight，不改端点）"}
    if rel and rel not in _EDGE_RELATIONS:
        return {"ok": False, "error": _edge_rel_err(rel)}
    nr = (new_relation or "").strip()
    if nr and nr not in _EDGE_RELATIONS:
        return {"ok": False, "error": _edge_rel_err(nr)}
    if not nr and weight is None:
        return {"ok": False, "error": "没给 new_relation 也没给 weight：没有可执行的修改"}

    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            if rel:
                cur.execute("select relation, weight from mem.edge where user_id=%s and "
                            "src=%s and dst=%s and relation=%s", (user_id, s, d, rel))
            else:
                cur.execute("select relation, weight from mem.edge where user_id=%s and "
                            "src=%s and dst=%s order by updated_at desc limit 1",
                            (user_id, s, d))
            row = cur.fetchone()
            if not row:
                return {"ok": False,
                        "error": f"找不到这条边：{s} → {d}（relation={rel or '任意'}）"}
            old_rel, old_w = row[0], row[1]

            target_rel = nr or old_rel
            target_w = max(0, min(int(weight), 10)) if weight is not None else int(old_w)

            if nr and nr != old_rel:
                bad = _check_edge_nodes(nr, s, d, user_id)
                if bad:
                    return bad
                cur.execute("update mem.edge set relation=%s, weight=%s, updated_at=now() "
                            "where user_id=%s and src=%s and dst=%s and relation=%s",
                            (nr, target_w, user_id, s, d, old_rel))
            else:
                cur.execute("update mem.edge set weight=%s, updated_at=now() "
                            "where user_id=%s and src=%s and dst=%s and relation=%s",
                            (target_w, user_id, s, d, old_rel))
            n = cur.rowcount
    return {"ok": True, "src": s, "dst": d, "relation_before": old_rel,
            "relation_after": target_rel, "weight_before": old_w,
            "weight_after": target_w, "updated": n}


def rel_unlink(user_id: str, src: str, dst: str, relation: str = "") -> dict[str, Any]:
    """删边（relation 留空=删这对节点间所有 relation）。"""
    s, d = (src or "").strip(), (dst or "").strip()
    rel = (relation or "").strip()
    if rel and rel not in _EDGE_RELATIONS:
        return {"ok": False, "error": _edge_rel_err(rel)}
    if rel:
        sql = "delete from mem.edge where user_id=%s and src=%s and dst=%s and relation=%s"
        args = (user_id, s, d, rel)
    else:
        sql = "delete from mem.edge where user_id=%s and src=%s and dst=%s"
        args = (user_id, s, d)
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(sql, args)
            n = cur.rowcount
    return {"ok": True, "deleted": n}


def rel_list(user_id: str, node_id: str = "", relation: str = "",
             limit: int = 50, src: str = "", dst: str = "") -> dict[str, Any]:
    """列边（t-20261202-34da4e；过滤扩展 t-20261202-6b2333）：node/src/dst/relation。"""
    rel = (relation or "").strip()
    if rel and rel not in _EDGE_RELATIONS:
        return {"ok": False, "error": _edge_rel_err(rel)}
    lim = max(1, min(int(limit), 500))
    where = ["user_id=%s"]
    args: list[Any] = [user_id]
    nid = (node_id or "").strip()
    if nid:
        where.append("(src=%s or dst=%s)")
        args += [nid, nid]
    s = (src or "").strip()
    if s:
        where.append("src=%s")
        args.append(s)
    d = (dst or "").strip()
    if d:
        where.append("dst=%s")
        args.append(d)
    if rel:
        where.append("relation=%s")
        args.append(rel)
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute("select src,dst,relation,weight from mem.edge where " +
                        " and ".join(where) + " order by updated_at desc limit %s",
                        (*args, lim))
            rows = [dict(zip([d.name for d in cur.description], r)) for r in cur.fetchall()]
    return {"ok": True, "count": len(rows), "edges": rows}


def depends_on(task_id: str, user_id: str | None = None) -> dict[str, Any]:
    """任务依赖（口径 t-20261202-7169f3，执行 t-20261202-b2f346）。

    mem.edge relation='depends-on'：A depends-on B = B done 后才能 claim A；
    blocks 为反向展示（哪些卡依赖我）。并行=无边；done 才算解除，blocked/escalated 不算。
    边里的节点 id 形如 `task:t-xxx`，这里裸/前缀两种写法都认。
    """
    uid = user_id or DEFAULT_USER
    raw = _raw_task_id(task_id)
    # 用 case 而不是 like：psycopg 会把 SQL 里的 % 当占位符。
    norm = "case when strpos({c},'task:')=1 then substr({c},6) else {c} end"
    deps = _rows(
        f"""select {norm.format(c='e.dst')} as dep_id, t.state, t.title
              from mem.edge e
              left join mem.collab_task t
                     on t.user_id=e.user_id and t.id = {norm.format(c='e.dst')}
             where e.user_id=%s and (e.src=%s or e.src=%s) and e.relation='depends-on'
             order by e.dst""",
        (uid, raw, "task:" + raw))
    blocks = _rows(
        f"""select {norm.format(c='e.src')} as task_id, t.state, t.title
              from mem.edge e
              left join mem.collab_task t
                     on t.user_id=e.user_id and t.id = {norm.format(c='e.src')}
             where e.user_id=%s and (e.dst=%s or e.dst=%s) and e.relation='depends-on'
             order by e.src""",
        (uid, raw, "task:" + raw))
    pending = [str(r["dep_id"]) for r in deps if str(r.get("state") or "") != "done"]
    return {"task_id": raw, "depends_on": deps, "blocks": blocks,
            "pending": pending, "blocked": bool(pending)}


def _recent_evidence(task_id: str, uid: str) -> dict[str, Any]:
    """重复派单防线证据摘要（t-20261203-f68264）：finish 痕迹（任意时间）+
    近 24h progress/heartbeat 痕迹。事故靶子 t-20261203-2154a0：交付报告+2×progress
    后 state 停 dispatched 被重复派单——派单方在动手前必须先看这份摘要。"""
    rows = _rows(
        """select seq, event, ai_id, started_at, note, anchor
             from mem.task_run_log
            where user_id=%s and task_id=%s
              and (event='finish'
                   or (event in ('progress','heartbeat')
                       and started_at > now() - interval '24 hours'))
            order by started_at desc, seq desc
            limit 10""",
        (uid, task_id))
    clean = [{"seq": int(r.get("seq") or 0), "event": str(r.get("event") or ""),
              "ai_id": str(r.get("ai_id") or ""),
              "started_at": str(r.get("started_at") or ""),
              "note": str(r.get("note") or "")[:200],
              "anchor": str(r.get("anchor") or "")[:200]} for r in rows]
    return {"count": len(clean), "rows": clean}


def _has_run_event(task_id: str, uid: str, events: tuple[str, ...]) -> bool:
    """run_log 是否存在指定事件（finish 写回校验用，t-20261203-f68264）。"""
    slots = ",".join(["%s"] * len(events))
    return bool(_one(
        f"""select 1 as hit from mem.task_run_log
             where user_id=%s and task_id=%s and event in ({slots}) limit 1""",
        (uid, task_id, *events)))


def _pending_deps(task_id: str, uid: str) -> list[str]:
    """被依赖阻塞的前置 id 列表（一次 join 查询，t-20261202-b2f346）。"""
    raw = _raw_task_id(task_id)
    norm = "case when strpos(e.dst,'task:')=1 then substr(e.dst,6) else e.dst end"
    rows = _rows(
        f"""select {norm} as dep_id from mem.edge e
              left join mem.collab_task t
                     on t.user_id=e.user_id and t.id = {norm}
             where e.user_id=%s and (e.src=%s or e.src=%s) and e.relation='depends-on'
               and (t.state is null or t.state <> 'done')""",
        (uid, raw, "task:" + raw))
    return [str(r["dep_id"]) for r in rows]


def claim(task_id: str, ai_id: str, user_id: str | None = None,
          via: str = "", model: str = "", vendor: str = "", tool: str = "",
          force: bool = False) -> dict[str, Any]:
    """认领任务（原子防重，t-20261202-6a183f；依赖前置校验，t-20261202-b2f346）。

    数据库层条件更新：仅当任务处于 pending/dispatched（或尚无归属）时才能认领；
    rowcount=0 即冲突（已被别的 AI 认领/进行中/已完成），返回明确错误，不覆盖。
    认领成功写 run_log claim 行（model/vendor/tool 取自 ai_roster，via 为接入方式）。
    依赖：任一 depends-on 前置非 done → 拒绝并提示前置 id（run_log 记 blocked 行）；
    force=true 应急旁路，记 claim_forced 行（留痕）。
    """
    uid = user_id or DEFAULT_USER
    t = _one("select * from mem.collab_task where user_id=%s and id=%s", (uid, task_id))
    if not t:
        raise ValueError(f"任务 {task_id} 不存在")
    aid = (ai_id or "").strip()
    if not aid:
        raise ValueError("ai_id 不能为空")
    cur_state = str(t.get("state") or "")
    pending = _pending_deps(task_id, uid)
    if pending:
        if not force:
            msg = "前置未完成：" + ",".join(pending)
            _run_log(task_id, "blocked", ai_id=aid, state_before=cur_state,
                     state_after=cur_state, note=msg, via=via, user_id=uid)
            _event("blocked", from_ai=aid, task_id=task_id,
                   payload={"pending": pending}, user_id=uid)
            raise ValueError(msg)
        _run_log(task_id, "claim_forced", ai_id=aid, state_before=cur_state,
                 note="force 旁路：前置未完成 " + ",".join(pending), via=via, user_id=uid)
    n = _exec(
        """update mem.collab_task set state='claimed', ai_id=%s, claimed_at=now(),
            heartbeat_at=now(), updated_at=now()
          where user_id=%s and id=%s
            and state in ('pending','dispatched')
            and (ai_id='' or ai_id=%s)""",
        (aid, uid, task_id, aid),
    )
    if n != 1:
        raise ValueError(
            f"认领冲突：任务 {task_id} 当前状态={cur_state or '未知'}，"
            f"已被 {t.get('ai_id') or '无'} 认领/进行中，不能重复认领")
    # 在线心跳（t-20261209-87167d）：认领即视为渠道在线，刷新 last_seen_at，
    # 供 _pick_ai 的 2h 在线窗口判定。
    _exec("update mem.ai_roster set last_seen_at=now() where user_id=%s and id=%s",
          (uid, aid))
    meta = _roster_meta(aid, uid)
    run_id = f"run-{secrets.token_hex(6)}"
    _run_log(task_id, "claim", ai_id=aid, state_before=cur_state, state_after="claimed",
             model=model or meta["model"], vendor=vendor or meta["vendor"],
             tool=tool or meta["tool"], via=via, run_id=run_id, ended=False, user_id=uid)
    _event("claim", from_ai=aid, task_id=task_id, user_id=uid)
    return {"ok": True, "id": task_id, "ai_id": aid, "run_id": run_id,
            "model": meta["model"], "vendor": meta["vendor"], "tool": meta["tool"]}


def heartbeat(task_id: str, ai_id: str = "", note: str = "",
              user_id: str | None = None, via: str = "") -> dict[str, Any]:
    """心跳：仅当任务处于 claimed/running 且归属匹配（或未指定 ai_id）时刷新。"""
    uid = user_id or DEFAULT_USER
    t = _one("select * from mem.collab_task where user_id=%s and id=%s", (uid, task_id))
    if not t:
        raise ValueError(f"任务 {task_id} 不存在")
    aid = (ai_id or "").strip()
    cur_state = str(t.get("state") or "")
    owner = str(t.get("ai_id") or "")
    if aid and owner and aid != owner:
        raise ValueError(
            f"归属校验失败：任务 {task_id} 由 {owner} 执行，{aid} 不能发心跳")
    if cur_state not in ("claimed", "running"):
        raise ValueError(f"任务 {task_id} 当前状态={cur_state or '未知'}，不能发心跳")
    n = _exec(
        """update mem.collab_task set state='running', heartbeat_at=now(), updated_at=now()
          where user_id=%s and id=%s and state in ('claimed','running')
            and (ai_id='' or ai_id=%s)""",
        (uid, task_id, aid),
    )
    if n != 1:
        raise ValueError(f"心跳冲突：任务 {task_id} 状态已变化，请重新 claim")
    _exec("update mem.ai_roster set last_seen_at=now() where user_id=%s and id=%s",
          (uid, aid or owner))
    _run_log(task_id, "heartbeat", ai_id=aid or owner, state_before=cur_state,
             state_after="running", note=note, via=via, user_id=uid)
    _event("heartbeat", from_ai=aid or t["ai_id"], task_id=task_id,
           payload={"note": note[:200]}, user_id=uid)
    return {"ok": True, "id": task_id}


def _fail_task(t: dict[str, Any], code: str, msg: str,
               user_id: str | None = None, reclaim: bool = False) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    # 依赖未解除的卡不改派（t-20261202-b2f346）：改派了也跑不动，跳过并留痕。
    pending = _pending_deps(t["id"], uid)
    if pending:
        _run_log(t["id"], "blocked", ai_id=str(t.get("ai_id") or ""),
                 state_before=str(t.get("state") or ""), state_after=str(t.get("state") or ""),
                 note="自动改派跳过：前置未完成 " + ",".join(pending), user_id=uid)
        return {"ok": False, "skipped": True, "reason": "deps_pending", "pending": pending}
    cap = t.get("capability") or ""
    old_ai = t.get("ai_id") or ""
    if reclaim:
        # 超时回收（t-20261209-87167d）：先把任务回收为 pending（attempt 不变），
        # 只有存在在线候选才改派；否则留 pending 并通知主控人工派单。
        # 事故靶子：旧逻辑超时后 _pick_ai 挑中离线渠道（health_status=ok 但实际
        # 长期离线），卡被改派给收不到心跳的渠道，worker 干完活写不回。
        _exec("""update mem.collab_task set state='pending', ai_id='', heartbeat_at=null,
                 fail_code='', fail_msg='', updated_at=now()
               where user_id=%s and id=%s""", (uid, t["id"]))
        _run_log(t["id"], "reclaim", ai_id=old_ai,
                 state_before=str(t.get("state") or ""), state_after="pending",
                 note=f"超时回收：{msg}", user_id=uid)
        _event("reclaim", from_ai=old_ai, task_id=t["id"],
               payload={"reason": code, "msg": (msg or "")[:300]}, user_id=uid)
        ai = _pick_ai(cap, exclude={old_ai}, user_id=uid)
        if ai:
            _exec("""update mem.collab_task set state='dispatched', ai_id=%s,
                     heartbeat_at=null, updated_at=now()
                   where user_id=%s and id=%s""", (ai["id"], uid, t["id"]))
            _run_log(t["id"], "reassign", ai_id=old_ai, state_before="pending",
                     state_after="dispatched",
                     note="回收后改派在线渠道 " + ai["id"], user_id=uid)
            _event("reassign", from_ai=old_ai, to_ai=ai["id"], task_id=t["id"],
                   payload={"reason": code, "via": "reclaim"}, user_id=uid)
            return {"ok": True, "state": "dispatched", "ai_id": ai["id"],
                    "attempt": int(t["attempt"])}
        message_create(f"协作任务超时回收待人工派单：{t['title']}",
                       f"{code}: {msg}；无在线渠道可自动接手，已回收为 pending 等主控派单",
                       level="warn", source="dispatcher", modal=False, user_id=uid)
        return {"ok": False, "state": "pending", "reason": "no_online_ai"}
    nxt = int(t["attempt"]) + 1
    if nxt <= max(2, int(t.get("max_attempt") or 2)):
        ai = _pick_ai(cap, exclude={old_ai}, user_id=uid)
        if ai:
            _exec("""update mem.collab_task set state='dispatched', ai_id=%s, attempt=%s,
                    fail_code=%s, fail_msg=%s, heartbeat_at=null, updated_at=now()
                    where user_id=%s and id=%s""", (ai["id"], nxt, code, (msg or "")[:300], uid, t["id"]))
            _run_log(t["id"], "reassign", ai_id=old_ai, state_before=str(t.get("state") or ""),
                     state_after="dispatched", note=msg, user_id=uid)
            _event("reassign", from_ai=old_ai, to_ai=ai["id"], task_id=t["id"],
                   payload={"reason": code, "msg": (msg or "")[:300], "attempt": nxt}, user_id=uid)
            return {"ok": True, "state": "dispatched", "ai_id": ai["id"], "attempt": nxt}
        _exec("update mem.collab_task set state='escalated', updated_at=now() "
              "where user_id=%s and id=%s", (uid, t["id"]))
        _run_log(t["id"], "escalate", ai_id=old_ai, state_before=str(t.get("state") or ""),
                 state_after="escalated", note=msg, user_id=uid)
        _event("escalate", from_ai=old_ai, task_id=t["id"],
               payload={"reason": "无可用 AI 接手"}, user_id=uid)
        message_create(f"协作任务需人工接手：{t['title']}", f"{code}: {msg}",
                       level="warn", source="dispatcher", modal=True, user_id=uid)
        return {"ok": False, "state": "escalated"}
    _exec("update mem.collab_task set state='escalated', fail_code=%s, fail_msg=%s, "
          "updated_at=now() where user_id=%s and id=%s", (code, (msg or "")[:300], uid, t["id"]))
    _run_log(t["id"], "escalate", ai_id=old_ai, state_before=str(t.get("state") or ""),
             state_after="escalated", note=msg, user_id=uid)
    _event("escalate", from_ai=old_ai, task_id=t["id"],
           payload={"reason": code, "msg": (msg or "")[:300], "attempt": nxt}, user_id=uid)
    message_create(f"协作任务多次失败，转人工：{t['title']}",
                   f"{code}: {msg}（已尝试 {nxt} 次）", level="critical",
                   source="dispatcher", modal=True, user_id=uid)
    return {"ok": False, "state": "escalated"}


def finish(task_id: str, ok: bool = True, anchor: str = "", msg: str = "",
           ai_id: str = "", user_id: str | None = None, via: str = "",
           done_items: Any = None, undone_items: Any = None,
           acceptance_result: Any = None, run_id: str = "",
           force: bool = False) -> dict[str, Any]:
    """收口任务：ok=True 原子置 done 并写 run_log finish 行（携带验收结构）。

    归属校验：任务须处于 claimed/running；若指定 ai_id 必须与任务归属一致。
    写回校验（t-20261203-f68264）：run_log 缺 claim 或 progress 记录 → 拒绝置 done
    （报错带 fail_code=missing_progress 与补写路径；blocked 留痕）；force=true 人工代收口
    旁路（finish 行 note 前缀标记）。历史旧卡不回溯补写——补 progress 即可过闸。
    主控强制收口（t-20261209-87167d）：force=true 且 uid=owner 时，执行方失联
    （卡挂 dispatched/claimed）但工作已完成，可直接置 done——run_log 事件
    force_close（携带 reason），不走普通 finish 行。
    ok=False 走 _fail_task（handoff 失败路径，写 fail/reassign 日志）。
    """
    uid = user_id or DEFAULT_USER
    t = _one("select * from mem.collab_task where user_id=%s and id=%s", (uid, task_id))
    if not t:
        raise ValueError(f"任务 {task_id} 不存在")
    aid = (ai_id or "").strip()
    owner = str(t.get("ai_id") or "")
    cur_state = str(t.get("state") or "")
    if aid and owner and aid != owner:
        raise ValueError(f"归属校验失败：任务 {task_id} 由 {owner} 执行，{aid} 不能收口")
    if force and uid != DEFAULT_USER:
        raise ValueError(
            f"[fail_code=not_owner] force 强制收口仅 owner 可用（当前 uid={uid}）")
    forced_close = False
    if ok and cur_state not in ("claimed", "running"):
        # 主控强制收口（t-20261209-87167d）：执行方失联（卡挂 dispatched/claimed）
        # 但工作已完成时，仅 owner 可 force 置 done，走 force_close 事件留痕。
        if not (force and uid == DEFAULT_USER):
            raise ValueError(f"任务 {task_id} 当前状态={cur_state or '未知'}，不能置 done")
        forced_close = True
    forced_note = ""
    if ok:
        # 写回校验（t-20261203-f68264）：每次动作必须成对写 state+run_log，
        # finish 是终态动作，必须有 claim（谁在做）+ progress（做过什么）两行佐证。
        missing = [e for e in ("claim", "progress")
                   if not _has_run_event(task_id, uid, (e,))]
        if missing:
            if not force:
                guide = ("补写路径：状态 claimed/running 时先调 progress(task_id, "
                         "done_items=[...], note='补写过程') 再 finish；从未 claim 的先 claim "
                         "再补；历史旧卡不回溯补写。人工代收口确需跳过用 force=true 并在 msg 说明。")
                _run_log(task_id, "blocked", ai_id=aid or owner,
                         state_before=cur_state, state_after=cur_state,
                         note="finish 被拒：缺 " + ",".join(missing) + " 记录", user_id=uid)
                raise ValueError(
                    f"[fail_code=missing_progress] 任务 {task_id} 缺 {'/'.join(missing)} "
                    f"记录，不能置 done。{guide}")
            forced_note = f"force 跳过写回校验（缺 {'/'.join(missing)}）；"
        if forced_close:
            # 主控强制收口：执行方失联但工作已完成，owner 直接置 done（不限状态）。
            n = _exec(
                """update mem.collab_task set state='done', finished_at=now(), anchor=%s,
                     fail_code='', fail_msg='', updated_at=now()
                   where user_id=%s and id=%s""",
                ((anchor or "")[:300], uid, task_id))
            if n != 1:
                raise ValueError(f"收口冲突：任务 {task_id} 状态已变化，不能置 done")
            acc = _coerce_struct(acceptance_result)
            if acc is None:
                acc = {"passed": True, "evidence": (anchor or "")[:300]}
            _run_log(task_id, "force_close", ai_id=aid or uid,
                     state_before=cur_state, state_after="done", anchor=anchor,
                     note=forced_note + (msg or ""),
                     done_items=done_items, undone_items=undone_items,
                     acceptance=acc, run_id=run_id, ended=True, user_id=uid)
            _event("force_close", from_ai=aid or uid, task_id=task_id,
                   payload={"done": True, "state": "done", "reason": (msg or "")[:300],
                            "anchor": (anchor or "")[:300],
                            "acceptance_result": acc,
                            "done_items": _coerce_struct(done_items, as_list=True),
                            "undone_items": _coerce_struct(undone_items, as_list=True)},
                   user_id=uid)
            return {"ok": True, "state": "done", "forced": True}
        # force 旁路（缺 claim/progress 但 force=true）：状态闸保留，归属闸放宽
        # （人工代收口人不一定是执行 AI）；普通路径仍要求 ai_id 与任务归属一致。
        ai_cond = "" if (force and missing) else " and (ai_id='' or ai_id=%s)"
        n = _exec(
            f"""update mem.collab_task set state='done', finished_at=now(), anchor=%s,
                 fail_code='', fail_msg='', updated_at=now()
               where user_id=%s and id=%s and state in ('claimed','running'){ai_cond}""",
            ((anchor or "")[:300], uid, task_id) + (() if (force and missing) else (aid,)),
        )
        if n != 1:
            raise ValueError(f"收口冲突：任务 {task_id} 状态已变化，不能置 done")
        acc = _coerce_struct(acceptance_result)
        if acc is None:
            acc = {"passed": True, "evidence": (anchor or "")[:300]}
        _run_log(task_id, "finish", ai_id=aid or owner, state_before=cur_state,
                 state_after="done", anchor=anchor, note=forced_note + (msg or ""),
                 done_items=done_items, undone_items=undone_items,
                 acceptance=acc, run_id=run_id, ended=True, user_id=uid)
        # 事件流写 type=finish（t-20261207-1a0c21）：此前只能写 note+{done:true}，
        # 事件流里查不到「收口」这一动作，写回四件套第 1 项因此对不上账。
        _event("finish", from_ai=aid or t["ai_id"], task_id=task_id,
               payload={"done": True, "state": "done", "anchor": (anchor or "")[:300],
                        "acceptance_result": acc,
                        "done_items": _coerce_struct(done_items, as_list=True),
                        "undone_items": _coerce_struct(undone_items, as_list=True)},
               user_id=uid)
        return {"ok": True, "state": "done"}
    return _fail_task(t, "handoff", msg or "执行方报错", uid)


def progress(task_id: str, ai_id: str = "", done_items: Any = None,
             undone_items: Any = None, note: str = "",
             user_id: str | None = None, via: str = "") -> dict[str, Any]:
    """过程进度上报（t-20261202-452fa5）：追加 run_log progress 行。

    归属校验同 heartbeat：指定 ai_id 必须与任务归属一致。
    done_items/undone_items 为完成项/未完成项（JSON 数组），随进度滚动更新。
    """
    uid = user_id or DEFAULT_USER
    t = _one("select * from mem.collab_task where user_id=%s and id=%s", (uid, task_id))
    if not t:
        raise ValueError(f"任务 {task_id} 不存在")
    aid = (ai_id or "").strip()
    owner = str(t.get("ai_id") or "")
    if aid and owner and aid != owner:
        raise ValueError(f"归属校验失败：任务 {task_id} 由 {owner} 执行，{aid} 不能报进度")
    cur_state = str(t.get("state") or "")
    if cur_state not in ("claimed", "running"):
        raise ValueError(f"任务 {task_id} 当前状态={cur_state or '未知'}，不能报进度")
    _exec("update mem.ai_roster set last_seen_at=now() where user_id=%s and id=%s",
          (uid, aid or owner))
    _run_log(task_id, "progress", ai_id=aid or owner, state_before=cur_state,
             state_after=cur_state, done_items=done_items, undone_items=undone_items,
             note=note, via=via, user_id=uid)
    # 事件流写 type=progress（t-20261207-1a0c21）：此前 progress 只落 run_log 不落事件，
    # 事件流看不到过程交付，双表对不上。
    _event("progress", from_ai=aid or owner, task_id=task_id,
           payload={"note": (note or "")[:300],
                    "done_items": _coerce_struct(done_items, as_list=True),
                    "undone_items": _coerce_struct(undone_items, as_list=True)},
           user_id=uid)
    return {"ok": True, "id": task_id}


def handoff(task_id: str, reason: str, from_ai: str = "",
            user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    t = _one("select * from mem.collab_task where user_id=%s and id=%s", (uid, task_id))
    if not t:
        raise ValueError(f"任务 {task_id} 不存在")
    _run_log(task_id, "handoff", ai_id=from_ai or t.get("ai_id") or "",
             state_before=str(t.get("state") or ""), state_after="failed",
             note=reason, user_id=uid)
    _event("handoff", from_ai=from_ai or t["ai_id"], task_id=task_id,
           payload={"reason": (reason or "")[:300]}, user_id=uid)
    return _fail_task(t, "handoff", reason, uid)


def timeout_sweep(user_id: str | None = None) -> dict[str, Any]:
    """把心跳超时的 running/claimed 任务判超时并按规则改派或升级。"""
    uid = user_id or DEFAULT_USER
    cutoff = _utcnow() - timedelta(minutes=HEARTBEAT_TIMEOUT_MIN)
    rows = _rows(
        """select * from mem.collab_task where user_id=%s and (
             (state='running' and heartbeat_at is not null and heartbeat_at < %s)
             or (state='claimed' and claimed_at is not null and claimed_at < %s))""",
        (uid, cutoff, cutoff))
    n = 0
    for t in rows:
        if _pending_deps(t["id"], uid):
            _run_log(t["id"], "timeout_skip", ai_id=str(t.get("ai_id") or ""),
                     state_before=str(t.get("state") or ""), state_after=str(t.get("state") or ""),
                     note="前置未完成，跳过超时改派", user_id=uid)
            continue
        _run_log(t["id"], "timeout", ai_id=str(t.get("ai_id") or ""),
                 state_before=str(t.get("state") or ""), state_after="pending",
                 note=f"心跳超时 > {HEARTBEAT_TIMEOUT_MIN} 分钟（回收为 pending）", user_id=uid)
        _event("timeout", from_ai=t["ai_id"], task_id=t["id"],
               payload={"heartbeat_at": str(t.get("heartbeat_at")),
                        "threshold_min": HEARTBEAT_TIMEOUT_MIN}, user_id=uid)
        _fail_task(t, "timeout", f"心跳超时 > {HEARTBEAT_TIMEOUT_MIN} 分钟", uid,
                   reclaim=True)
        n += 1
    if n:
        log.warning("collab timeout_sweep: %d task(s) timed out", n)
    return {"ok": True, "timed_out": n}


COLLAB_SWEEP_INTERVAL_SEC = max(10, int(os.getenv("COLLAB_SWEEP_INTERVAL_SEC") or "60"))
COLLAB_SWEEP_DELAY_SEC = max(0, int(os.getenv("COLLAB_SWEEP_DELAY_SEC") or "45"))
_sweep_thread: threading.Thread | None = None


def start_timeout_sweep_loop(user_id: str | None = None) -> threading.Thread | None:
    """超时巡检上调度（t-20261207-1a0c21）。

    问题：timeout_sweep 有代码、只有面板按钮（/console/api/collab/sweep）能触发，
    事件流里的 timeout 全靠手动点——等于没调度。
    做法：复用仓库既有调度模式（maintenance.start_loop 的 daemon 线程 + env 开关），
    不新增常驻进程、不引入新调度器。启动后先等 COLLAB_SWEEP_DELAY_SEC（默认 45s），
    之后每 COLLAB_SWEEP_INTERVAL_SEC（默认 60s）跑一轮；单轮异常只记日志不下线。
    开关：COLLAB_SWEEP_LOOP=0 整体关闭（默认开）。
    """
    global _sweep_thread
    if os.getenv("COLLAB_SWEEP_LOOP", "1").strip() == "0":
        log.info("collab timeout sweep loop disabled by COLLAB_SWEEP_LOOP=0")
        return None
    if _sweep_thread is not None and _sweep_thread.is_alive():
        return _sweep_thread

    def loop() -> None:
        time.sleep(COLLAB_SWEEP_DELAY_SEC)
        while True:
            try:
                res = timeout_sweep(user_id)
                if int(res.get("timed_out") or 0) == 0:
                    log.debug("collab timeout_sweep: 0 task(s) timed out")
            except Exception:  # noqa: BLE001 —— 巡检失败不许拖垮进程
                log.exception("collab timeout sweep round failed")
            time.sleep(COLLAB_SWEEP_INTERVAL_SEC)

    _sweep_thread = threading.Thread(target=loop, name="collab-timeout-sweep",
                                     daemon=True)
    _sweep_thread.start()
    log.info("collab timeout sweep loop started (initial %ss, interval %ss)",
             COLLAB_SWEEP_DELAY_SEC, COLLAB_SWEEP_INTERVAL_SEC)
    return _sweep_thread


def review_reject(task_id: str, reviewer_ai: str, reason: str, evidence: str = "",
                  user_id: str | None = None, via: str = "mcp") -> dict[str, Any]:
    """验收打回（t-20261202-cf9ae0）：独立验收方判不通过 → 留痕 + 生成修复子卡。

    独立性硬校验（rule cloud/owner/20261202-9796ccfe）：reviewer_ai 必须 ≠ 卡执行方 ai_id。
    动作三件：
      ① run_log 记 audit_reject（state_after=escalated，附 reason/evidence）；
      ② 生成修复子卡：parent_card=被验收卡，标题带【验收打回】，brief 写回原因与证据；
      ③ 原卡置 escalated——**done 也会被打回**，杜绝「自验自结」留在终态。
    幂等：同一验收方对同一卡重复打回时，若已存在未完成的打回子卡则直接返回它，不重复建卡。
    """
    uid = user_id or DEFAULT_USER
    t = _one("select * from mem.collab_task where user_id=%s and id=%s", (uid, task_id))
    if not t:
        raise ValueError(f"任务 {task_id} 不存在")
    rev = (reviewer_ai or "").strip()
    if not rev:
        raise ValueError("reviewer_ai 不能为空")
    owner = str(t.get("ai_id") or "")
    if rev == owner:
        raise ValueError(f"独立性校验失败：验收方 {rev} 与执行方相同（rule 9796ccfe）")
    # 幂等：已有未完成的打回子卡 → 直接返回
    dup = _one(
        """select id from mem.collab_task
            where user_id=%s and parent_card=%s and title like '【验收打回】%%'
              and state not in ('done','archived')
            order by id desc limit 1""", (uid, task_id))
    if dup:
        return {"ok": True, "skipped": True, "card_id": dup["id"], "reason": "打回子卡已存在"}
    brief = {
        "background": f"验收方 {rev} 对卡 {task_id} 判定不通过（reason: {reason}）。",
        "constraints": ["按验收报告逐条补齐", "不改执行侧状态机"],
        "do": ["按 evidence 修复验收报告列出的不达标项", "修复后重新提交验收"],
        "dont": ["不要自验自结"],
        "acceptance": ["原验收报告的不达标项全部补齐", "验收方复核通过"],
        "acceptance_check": f"对照验收报告 {task_id} 的不达标项逐条复现",
        "review_by": rev,
    }
    sub = task_create(
        title=f"【验收打回】{t.get('title') or task_id}",
        kind=str(t.get("kind") or "task"),
        capability=str(t.get("capability") or ""),
        parent_card=task_id,
        brief=brief,
        importance=int(t.get("importance") or 0),
        urgency=int(t.get("urgency") or 0),
        user_id=uid)
    sub_id = str((sub or {}).get("id") or "")
    _run_log(task_id, "audit_reject", ai_id=rev,
             state_before=str(t.get("state") or ""), state_after="escalated",
             note=(reason or "")[:300], anchor=(evidence or "")[:300],
             via=via, user_id=uid)
    _exec("""update mem.collab_task set state='escalated', fail_code='review_reject',
            fail_msg=%s, updated_at=now()
            where user_id=%s and id=%s""", ((reason or "")[:300], uid, task_id))
    _event("audit_reject", from_ai=rev, task_id=task_id,
           payload={"reason": (reason or "")[:300], "sub_card": sub_id}, user_id=uid)
    return {"ok": True, "card_id": task_id, "sub_card": sub_id,
            "state": "escalated", "reviewer": rev}


def probe_report(rows: Any, user_id: str | None = None) -> dict[str, Any]:
    """宿主探针上报健康：[{ai_id, ok, note}]。状态翻转时写 SOS/恢复事件并通知。"""
    uid = user_id or DEFAULT_USER
    items = rows if isinstance(rows, list) else []
    changed = []
    for r in items:
        ai = str((r or {}).get("ai_id") or "").strip()
        if not ai:
            continue
        ok = bool((r or {}).get("ok"))
        note = str((r or {}).get("note") or "")[:300]
        cur = _one("select health_status from mem.ai_roster where user_id=%s and id=%s", (uid, ai))
        if not cur:
            continue
        new = "ok" if ok else "down"
        _exec("""update mem.ai_roster set health_status=%s, health_note=%s, last_health_at=now(),
                updated_at=now() where user_id=%s and id=%s""", (new, note, uid, ai))
        if cur["health_status"] != new:
            changed.append({"ai_id": ai, "from": cur["health_status"], "to": new})
            if ok:
                _event("rescue_done", from_ai="probe", to_ai=ai, payload={"note": note}, user_id=uid)
            else:
                _event("sos", from_ai="probe", to_ai=ai, payload={"note": note}, user_id=uid)
                message_create(f"AI 健康检查未通过：{ai}", note or "宿主探针上报 down",
                               level="warn", source="probe", modal=True, user_id=uid)
    return {"ok": True, "updated": len(items), "changed": changed}


# ── 路由注册 ─────────────────────────────────────────────────────────────────

def tasks_detail(limit: int = 100, user_id: str | None = None,
                 sort: str = "roi", state: str = "") -> dict[str, Any]:
    """任务列表 + 每任务最近执行摘要（T3 面板聚合，只读）。

    每个任务附 last_run（run_log 最新一行：event/ai/model/vendor/via/ts/note），
    供面板展示「模型/最近执行」列与复制交底入口。
    sort（t-20261202-892b04）：roi（默认，roi_score desc, created_at asc）|
    updated（updated_at desc）| deadline（deadline asc nulls last）。与 task_list 口径一致。
    state 可过滤。
    """
    uid = user_id or DEFAULT_USER
    lim = max(1, min(int(limit), 500))
    order = {
        "roi": "t.roi_score desc, t.created_at asc",
        "updated": "t.updated_at desc",
        "deadline": "t.deadline asc nulls last, t.created_at asc",
    }.get(sort, "t.roi_score desc, t.created_at asc")
    where = "t.user_id=%s"
    params: list[Any] = [uid]
    if state:
        where += " and t.state=%s"
        params.append(state)
    rows = _rows(
        f"""select t.*, p.name as post_name, p.bound_tool as post_bound_tool,
                  p.duties as post_duties, p.rules_refs as post_rules_refs,
                  p.context_pack_path as post_context_pack_path,
                  p.handover_doc_path as post_handover_doc_path,
                  l.event as last_event, l.ai_id as last_ai, l.model as last_model,
                  l.vendor as last_vendor, l.tool as last_tool, l.via as last_via,
                  l.note as last_note, l.started_at as last_ts,
                  (select count(*) from mem.task_run_log r
                    where r.user_id=t.user_id and r.task_id=t.id) as run_count
           from mem.collab_task t
           left join mem.post p on p.user_id=t.user_id and p.id=t.want_post
           left join lateral (
               select * from mem.task_run_log l
                where l.user_id=t.user_id and l.task_id=t.id
                order by l.id desc limit 1
           ) l on true
           where {where}
           order by {order} limit %s""",
        (*params, lim),
    )
    return {"ok": True, "sort": sort, "state": state, "count": len(rows), "tasks": rows}


def task_get(task_id: str, user_id: str | None = None) -> dict[str, Any]:
    """单卡详情一步取回（t-20261202-22a75d，只读）。

    给执行 AI 新开会话用：一次拿全 mem.collab_task 整行（含 brief 交底包）
    + 岗位画像 + 最近 run_log + 依赖（depends-on/blocks）。
    边界：只读；不改状态；不展开文档正文（那是 task_context 的活）。
    """
    uid = user_id or DEFAULT_USER
    tid = _raw_task_id(task_id)
    t = _one(
        """select t.*, p.name as post_name, p.bound_tool as post_bound_tool,
                  p.duties as post_duties, p.context_pack_path as post_context_pack_path,
                  p.handover_doc_path as post_handover_doc_path,
                  (select count(*) from mem.task_run_log r
                    where r.user_id=t.user_id and r.task_id=t.id) as run_count
             from mem.collab_task t
             left join mem.post p on p.user_id=t.user_id and p.id=t.want_post
            where t.user_id=%s and t.id=%s""",
        (uid, tid))
    if not t:
        return {"ok": False, "error": f"任务不存在：{tid}"}
    runs = _rows(
        """select seq, event, ai_id, model, vendor, tool, via, note, started_at
             from mem.task_run_log
            where user_id=%s and task_id=%s order by id desc limit 8""",
        (uid, tid))
    deps = depends_on(tid, uid)
    return {"ok": True, "task": t, "run_count": int(t.get("run_count") or 0),
            "last_runs": runs, "depends_on": deps["depends_on"],
            "blocks": deps["blocks"], "pending_deps": deps["pending"],
            "blocked": deps["blocked"]}


def _clip_body(text: str, limit: int) -> tuple[str, bool]:
    body = text or ""
    if limit <= 0 or len(body) <= limit:
        return body, False
    return body[: max(1, limit - 1)] + "…", True


def task_context(task_id: str, user_id: str | None = None,
                 body_chars: int = 1200, max_docs: int = 8) -> dict[str, Any]:
    """任务详情 + 关联文档展开（t-20261202-22a75d，只读）。

    在 task_get 的基础上，把 mem.edge 里挂到本任务的节点（references/refs/
    derives/related/implements/governed-by 等）解析成实体；命中的 mem.doc
    取标题+正文摘要。**大 body 一律截断**（body_chars/篇、max_docs 篇），
    超出的只给 path 列表，避免撑爆上下文。
    边界：只读；不写库；不做采集/队列动作。
    """
    uid = user_id or DEFAULT_USER
    tid = _raw_task_id(task_id)
    base = task_get(tid, uid)
    if not base.get("ok"):
        return base

    src_id = f"task:{tid}"
    edges = _rows(
        """select src, dst, relation, weight from mem.edge
            where user_id=%s and (src=%s or dst=%s)
            order by relation, dst""",
        (uid, src_id, src_id))

    nodes: list[dict[str, Any]] = []
    seen: set[str] = set()
    for e in edges:
        out = e["src"] == src_id
        other = e["dst"] if out else e["src"]
        key = f"{'out' if out else 'in'}:{other}"
        if key in seen:
            continue
        seen.add(key)
        nodes.append({"node": other, "relation": e["relation"],
                      "direction": "out" if out else "in", "weight": e["weight"]})

    # 解析节点 → 实体类型（复用建边侧的口径，保持同一套前缀语义）
    docs: list[dict[str, Any]] = []
    doc_paths: list[str] = []
    skipped: list[str] = []
    per = max(200, min(int(body_chars), 8000))
    cap = max(1, min(int(max_docs), 20))
    for n in nodes:
        kind, key = _edge_node_kind(n["node"], uid)
        if kind not in ("doc", "rule"):
            continue
        if key in doc_paths:
            continue
        doc_paths.append(key)
        if len(docs) >= cap:
            skipped.append(key)
            continue
        d = _one(
            """select path, kind, title, body, updated_at from mem.doc
                where user_id=%s and path=%s""", (uid, key))
        if not d:
            skipped.append(key)
            continue
        body, clipped = _clip_body(str(d.get("body") or ""), per)
        docs.append({
            "path": d["path"], "kind": d["kind"], "title": d.get("title") or d["path"],
            "updated_at": str(d.get("updated_at") or ""),
            "relation": n["relation"], "direction": n["direction"],
            "body_chars": len(str(d.get("body") or "")),
            "snippet": body, "truncated": clipped,
        })

    total_chars = sum(len(x["snippet"]) for x in docs)
    return {
        "ok": True,
        "task": base["task"],
        "run_count": base["run_count"],
        "last_runs": base["last_runs"],
        "pending_deps": base["pending_deps"],
        "blocked": base["blocked"],
        "edges": edges,
        "related_nodes": nodes,
        "docs": docs,
        "truncated": bool(skipped),
        "skipped_doc_paths": skipped,
        "budget": {"body_chars_per_doc": per, "max_docs": cap, "returned_docs": len(docs),
                   "total_snippet_chars": total_chars},
        "notes": "大正文已按篇截断；只要路径不要正文时用 related_nodes/edges。",
    }


def task_update(task_id: str, importance: int | None = None, urgency: int | None = None,
                deadline: Any = None, title: str = "", note: str = "",
                ai_id: str = "", user_id: str | None = None) -> dict[str, Any]:
    """修改任务元信息（t-20261202-892b04）：任一 importance/urgency 写入即重算
    roi_score/quadrant 并刷 updated_at，两列表顺序即时反映。校验 imp/urg 1..5。

    不阻塞既有写入路径；只改显式传入的字段（None/空=不改）。
    """
    uid = user_id or DEFAULT_USER
    t = _one("select * from mem.collab_task where user_id=%s and id=%s", (uid, task_id))
    if not t:
        raise ValueError(f"任务 {task_id} 不存在")
    imp = t["importance"]
    urg = t["urgency"]
    if importance is not None:
        if not (1 <= int(importance) <= 5):
            raise ValueError("importance 必须在 1..5")
        imp = int(importance)
    if urgency is not None:
        if not (1 <= int(urgency) <= 5):
            raise ValueError("urgency 必须在 1..5")
        urg = int(urgency)
    roi, quad = _roi_calc(imp, urg)
    ttl = (title or "").strip() or None
    dl = _parse_dt(deadline) if deadline else None
    _exec(
        """update mem.collab_task
              set importance=%s, urgency=%s, roi_score=%s, quadrant=%s,
                  deadline=coalesce(%s, deadline),
                  title=coalesce(%s, title),
                  updated_at=now()
            where user_id=%s and id=%s""",
        (imp, urg, roi, quad, dl, ttl, uid, task_id),
    )
    _run_log(task_id, "task_update", ai_id=ai_id or str(t.get("ai_id") or ""),
             state_before=str(t.get("state") or ""), state_after=str(t.get("state") or ""),
             note=note or f"imp={imp} urg={urg} → roi={roi} {quad}", user_id=uid)
    _event("task_update", from_ai=ai_id, task_id=task_id,
           payload={"importance": imp, "urgency": urg, "roi_score": roi, "quadrant": quad},
           user_id=uid)
    return {"ok": True, "id": task_id, "importance": imp, "urgency": urg,
            "roi_score": roi, "quadrant": quad, "heuristics": False}


def decision_related(doc_path: str, user_id: str | None = None) -> dict[str, Any]:
    """决策关联聚合（只读，T-decision-modal 用）：按 relation 词表六类分组。"""
    uid = user_id or DEFAULT_USER
    path = (doc_path or "").strip()
    if not path:
        return {"ok": False, "error": "doc_path 必填"}
    rows = _rows(
        """select dst, relation from mem.edge
          where user_id=%s and src=%s
            and relation in ('implements','answers','references','executed-by',
                           'logged-in','derives')
          order by relation, dst""",
        (uid, path))
    cats = {"tasks": [], "asks": [], "docs": [], "agents": [],
            "run_logs": [], "ideas": []}
    KEY = {"implements": "tasks", "answers": "asks", "references": "docs",
           "executed-by": "agents", "logged-in": "run_logs", "derives": "ideas"}
    for r in rows:
        cats[KEY[r["relation"]]].append(r["dst"])
    return {"ok": True, "path": path, "counts": {k: len(v) for k, v in cats.items()},
            "related": cats}


def plans_list(q: str = "", limit: int = 50, user_id: str | None = None) -> dict[str, Any]:
    """历史 AI 方案列表（只读，面板「方案」页 t-20261202-29eace）。

    数据源：mem.doc 中 path 以 projects/ 开头的方案类文档（含 idea→plan→doc 的产物）。
    每条附「来源」：idea（谁想出来的，经 edge relation='plan' 反查）、
    任务（implements）、文档（references）、规则（governed-by）。
    纯读，不新造数据。
    """
    uid = user_id or DEFAULT_USER
    lim = max(1, min(int(limit), 200))
    docs = _rows(
        """select path, kind, title, updated_at
             from mem.doc
            where user_id=%s and path like 'projects/%%'
              and (%s = '' or title ilike %s or path ilike %s)
            order by updated_at desc limit %s""",
        (uid, (q or "").strip(), f"%{q or ''}%", f"%{q or ''}%", lim))
    out = []
    for d in docs:
        p = d["path"]
        srcs = _rows(
            """select src, relation, dst from mem.edge
                where user_id=%s and src=%s
                  and relation in ('implements','references','governed-by','derives')
                order by relation, dst""", (uid, p))
        ideas = [r["src"] for r in _rows(
            """select src from mem.edge
                where user_id=%s and dst=%s and relation='plan' and src like 'idea:%%'""",
            (uid, p))]
        out.append({
            "path": p, "kind": d["kind"], "title": d["title"],
            "updated_at": (d["updated_at"].isoformat() if d.get("updated_at") else None),
            "sources": {
                "ideas": ideas,
                "tasks": [r["dst"] for r in srcs if r["relation"] == "implements"],
                "docs": [r["dst"] for r in srcs if r["relation"] == "references"],
                "rules": [r["dst"] for r in srcs if r["relation"] == "governed-by"],
                "derives": [r["dst"] for r in srcs if r["relation"] == "derives"],
            },
        })
    total = _count("select count(*) from mem.doc where user_id=%s and path like 'projects/%%'", (uid,))
    return {"ok": True, "total": total, "count": len(out), "plans": out}


def task_deps_map(user_id: str | None = None) -> dict[str, Any]:
    """全量任务依赖图（只读，t-69d70a 面板依赖视图用）。

    数据源：mem.edge relation in ('depends-on','blocks')；口径见
    projects/task-dependency-spec-v1.md（7169f3）——done 才解除，
    references 不算依赖。节点统一去掉 'task:' 前缀，返回裸 id 便于前端跳转。
    """
    uid = user_id or DEFAULT_USER
    edges = _rows(
        """select src, relation, dst from mem.edge
          where user_id=%s and relation in ('depends-on','blocks')
          order by relation, src, dst""", (uid,))
    states = _rows(
        """select id, left(title, 120) as title, state from mem.collab_task
          where user_id=%s""", (uid,))
    smap = {r["id"]: r for r in states}

    def bare(v: str) -> str:
        return str(v or "").strip().removeprefix("task:")

    # upstream[A] = A 的前置（A depends-on B → B；C blocks A → C）
    upstream: dict[str, list[str]] = {}
    downstream: dict[str, list[str]] = {}
    norm = []
    for e in edges:
        a, b = bare(e["src"]), bare(e["dst"])
        if e["relation"] == "depends-on":
            u, v = a, b          # a 依赖 b
        else:                     # blocks: src 挡住 dst
            u, v = b, a          # dst 依赖 src
        if not u or not v:
            continue
        norm.append({"src": u, "relation": e["relation"], "dst": v})
        upstream.setdefault(u, []).append(v)
        downstream.setdefault(v, []).append(u)

    blocked = {}
    for tid, ups in upstream.items():
        pending = [x for x in ups if (smap.get(x) or {}).get("state") != "done"]
        if pending:
            blocked[tid] = pending
    return {
        "ok": True,
        "edges": norm,
        "states": {k: {"title": v["title"], "state": v["state"]} for k, v in smap.items()},
        "upstream": upstream,
        "downstream": downstream,
        "blocked": blocked,
        "counts": {"edges": len(norm), "blocked_tasks": len(blocked)},
    }


def task_deps(task_id: str, user_id: str | None = None) -> dict[str, Any]:
    """单任务依赖详情（只读）：前置（含状态/就绪）/后续（可跳转）。"""
    uid = user_id or DEFAULT_USER
    tid = (task_id or "").strip().removeprefix("task:")
    if not tid:
        return {"ok": False, "error": "task_id 必填"}
    m = task_deps_map(uid)
    states = m["states"]
    ups = m["upstream"].get(tid, [])
    downs = m["downstream"].get(tid, [])
    pre = [{"id": x, "title": (states.get(x) or {}).get("title") or x,
            "state": (states.get(x) or {}).get("state") or "unknown",
            "ready": (states.get(x) or {}).get("state") == "done"} for x in ups]
    nxt = [{"id": x, "title": (states.get(x) or {}).get("title") or x,
            "state": (states.get(x) or {}).get("state") or "unknown"} for x in downs]
    blockers = m["blocked"].get(tid, [])
    return {"ok": True, "task_id": tid, "upstream": pre, "downstream": nxt,
            "blocked_by": blockers, "ready": not blockers,
            "blocked_label": f"被 {', '.join(blockers)} 阻塞" if blockers else ""}


def decision_timeline(task_id: str, user_id: str | None = None) -> dict[str, Any]:
    """任务执行日志流（只读，三级下钻 L3）。"""
    uid = user_id or DEFAULT_USER
    rows = _rows(
        """select id, run_id, seq, ai_id, model, vendor, tool, via, event,
                  state_before, state_after, done_items, undone_items,
                  acceptance_result, anchor, note, started_at
             from mem.task_run_log
            where user_id=%s and task_id=%s
            order by id asc""",
        (uid, (task_id or "").strip()))
    return {"ok": True, "task_id": task_id, "logs": rows}


# ── 跨实体摘要（t-20261202-029fb5 面板穿透）────────────────────────────────
# 面板里 task:/doc:/rule:/idea:/agent:/ask:/run: 编码点击后统一到这里取详情。
# 只读、复用既有表，不新建图存储、不改 relation 语义。
_ENTITY_TYPES = ("task", "doc", "rule", "idea", "agent", "ask", "run")


def entity_brief(type_: str, node_id: str, user_id: str | None = None) -> dict[str, Any]:
    """跨实体摘要（只读）：一次返回某实体的标题/状态/关键字段/正文摘要。

    id 可带前缀（task:xxx）也可裸值；找不到返回 found=False（不报错、不白屏）。
    """
    uid = user_id or DEFAULT_USER
    t = (type_ or "").strip().lower()
    nid = (node_id or "").strip()
    if t not in _ENTITY_TYPES:
        return {"ok": False, "error": f"未知类型 {type_}（支持 {', '.join(_ENTITY_TYPES)}）"}
    if not nid:
        return {"ok": False, "error": "id 必填"}
    head, _, tail = nid.partition(":")
    if head == t and tail:
        nid = tail

    if t == "task":
        r = _one("""select id,title,state,importance,urgency,roi_score,quadrant,
                           ai_id,anchor,updated_at
                      from mem.collab_task where user_id=%s and id=%s""", (uid, nid))
        if not r:
            return {"ok": True, "type": t, "id": nid, "found": False}
        return {"ok": True, "type": t, "id": nid, "found": True,
                "title": r["title"], "status": r["state"],
                "fields": {"状态": r["state"], "象限": r["quadrant"],
                           "ROI": str(r["roi_score"]), "重要度": r["importance"],
                           "紧急度": r["urgency"], "执行 AI": r["ai_id"] or "—"},
                "summary": r["anchor"] or "", "updated_at": r["updated_at"]}

    if t in ("doc", "rule"):
        r = _one("""select path,title,kind,body,updated_at from mem.doc
                     where user_id=%s and path=%s""", (uid, nid))
        if not r:
            return {"ok": True, "type": t, "id": nid, "found": False}
        body = r["body"] or ""
        return {"ok": True, "type": t, "id": nid, "found": True,
                "title": r["title"] or r["path"], "status": r["kind"],
                "fields": {"路径": r["path"], "类型": r["kind"], "字数": len(body)},
                "summary": body[:1500], "updated_at": r["updated_at"]}

    if t == "idea":
        r = _one("""select id,title,status,priority,decision,body,updated_at
                      from mem.idea where user_id=%s and id=%s""", (uid, nid))
        if not r:
            return {"ok": True, "type": t, "id": nid, "found": False}
        return {"ok": True, "type": t, "id": nid, "found": True,
                "title": r["title"], "status": r["status"],
                "fields": {"状态": r["status"], "优先级": r["priority"],
                           "关联决策": r["decision"] or "—"},
                "summary": (r["body"] or "")[:1200], "updated_at": r["updated_at"]}

    if t == "agent":
        r = _one("""select id,name,model,vendor,role,enabled,health_status
                      from mem.ai_roster where user_id=%s and id=%s""", (uid, nid))
        if not r:
            return {"ok": True, "type": t, "id": nid, "found": False}
        return {"ok": True, "type": t, "id": nid, "found": True,
                "title": r["name"] or r["id"], "status": "启用" if r["enabled"] else "停用",
                "fields": {"模型": r["model"] or "—", "厂商": r["vendor"] or "—",
                           "角色": r["role"], "健康": r["health_status"]},
                "summary": "", "updated_at": ""}

    if t == "ask":
        r = _one("""select ask_key,title,status,priority,body,created_at
                      from mem.ask where user_id=%s and ask_key=%s""", (uid, nid))
        if not r:
            return {"ok": True, "type": t, "id": nid, "found": False}
        return {"ok": True, "type": t, "id": nid, "found": True,
                "title": r["title"], "status": r["status"],
                "fields": {"请示键": r["ask_key"], "状态": r["status"],
                           "优先级": r["priority"]},
                "summary": (r["body"] or "")[:1200], "updated_at": r["created_at"]}

    # run:<run_id>：聚合该次运行的事件数与最近时间
    r = _one("""select count(*) as n, max(started_at) as last, min(task_id) as task_id
                  from mem.task_run_log where user_id=%s and run_id=%s""", (uid, nid))
    if not r or not r["n"]:
        return {"ok": True, "type": t, "id": nid, "found": False}
    return {"ok": True, "type": t, "id": nid, "found": True,
            "title": f"执行运行 {nid}", "status": "已完成",
            "fields": {"事件数": r["n"], "任务": r["task_id"] or "—"},
            "summary": "", "updated_at": r["last"]}


def test_report_save(task_id: str, kind: str = "unit", env: str = "",
                      cases: Any = None, summary: str = "", issues: Any = None,
                      avoid_tips: str = "", rebuild_required: bool = False,
                      rebuild_reason: str = "",
                      user_id: str | None = None) -> dict[str, Any]:
    """保存测试报告（写）。cases/issues 为 JSON 数组。"""
    import json as _json

    uid = user_id or DEFAULT_USER
    tid = (task_id or "").strip()
    if not tid:
        raise ValueError("task_id 不能为空")
    if kind not in ("unit", "integration", "browser", "regression", "smoke"):
        raise ValueError("kind 只能是 unit/integration/browser/regression/smoke")
    if rebuild_required and not (rebuild_reason or "").strip():
        raise ValueError("rebuild_required=true 需附 rebuild_reason")
    cases_arr = cases if isinstance(cases, list) else []
    issues_arr = issues if isinstance(issues, list) else []
    _exec(
        """insert into mem.test_report
             (user_id, task_id, kind, env, cases, summary, issues, avoid_tips,
              manual_review, rebuild_required, rebuild_reason)
           values (%s,%s,%s,%s,%s::jsonb,%s,%s::jsonb,%s,
             '{"status":"pending"}'::jsonb, %s, %s)""",
        (uid, tid, kind, env or "",
         _json.dumps(cases_arr, ensure_ascii=False), summary or "",
         _json.dumps(issues_arr, ensure_ascii=False), avoid_tips or "",
         bool(rebuild_required), (rebuild_reason or "")[:500]),
    )
    return {"ok": True, "task_id": tid, "saved": True}


def test_report_get(task_id: str = "", user_id: str | None = None) -> dict[str, Any]:
    """测试报告全文（只读）。"""
    uid = user_id or DEFAULT_USER
    rows = _rows(
        """select id, user_id, task_id, kind, env, cases, summary, issues,
                  avoid_tips, manual_review, rebuild_required, rebuild_reason,
                  created_at
             from mem.test_report
            where user_id=%s and (%s::text='' or task_id=%s)
            order by id desc limit 20""",
        (uid, (task_id or "").strip(), (task_id or "").strip()),
    )
    return {"ok": True, "reports": rows}


def agent_coverage(user_id: str | None = None) -> dict[str, Any]:
    """智能体编排台：全局规则 vs 各 AI 覆盖比对（红绿）。

    全局规则 = preset_registry kind=rule（强制规则）+ ai_roster rules_refs 引用的 cloud/owner 规则。
    各 AI 覆盖 = 其 rules_refs 实际引用的规则数。
    覆盖数 < 全局数 → 红（缺口）；= 全局数 → 绿。
    """
    uid = user_id or DEFAULT_USER
    # 全局规则：preset kind=rule + 各 AI rules_refs 去重
    global_rules = _rows(
        "select key, note from mem.preset_registry where kind='rule' order by key", ())
    global_rule_keys = {r["key"] for r in global_rules} | set()
    # 各 AI rules_refs 引用的 cloud/owner 规则 path
    ai_rows = _rows(
        """select id, name, role, rules_refs from mem.ai_roster
          where user_id=%s and enabled order by id""", (uid,))
    # 收集所有 cloud/owner 规则 path（全局）
    all_cloud_rules = set()
    for a in ai_rows:
        refs = a.get("rules_refs") or []
        if isinstance(refs, str):
            import json as _json
            try: refs = _json.loads(refs)
            except: refs = []
        for r in refs:
            p = r.get("path", "") if isinstance(r, dict) else str(r)
            if p.startswith("cloud/owner/"):
                all_cloud_rules.add(p)
    global_set = global_rule_keys | all_cloud_rules
    agents = []
    for a in ai_rows:
        refs = a.get("rules_refs") or []
        if isinstance(refs, str):
            import json as _json
            try: refs = _json.loads(refs)
            except: refs = []
        ai_paths = {r.get("path", "") if isinstance(r, dict) else str(r) for r in refs}
        ai_paths = {p for p in ai_paths if p}
        covered = ai_paths & global_set
        missing = global_set - ai_paths
        agents.append({
            "id": a["id"], "name": a["name"], "role": a["role"],
            "global_count": len(global_set),
            "covered_count": len(covered),
            "missing_count": len(missing),
            "covered": sorted(covered),
            "missing": sorted(missing),
            "status": "green" if not missing else "red",
        })
    return {"ok": True, "global_rules": sorted(global_set),
            "global_count": len(global_set), "agents": agents}


def coverage_recent(limit: int = 7, user_id: str | None = None) -> dict[str, Any]:
    """每日规则覆盖巡检：最近 N 篇台账摘要（t-20261205-265c6a，只读）。

    只读 mem.doc coverage/daily-*；不碰 agent_coverage 既有语义，不写任何配置。
    供编排台「最近巡检」小节展示：一致 X/Y、跳过 Z 项、notice 列表。
    """
    uid = user_id or DEFAULT_USER
    limit = max(1, min(int(limit or 7), 30))
    rows = _rows(
        """select path, title, body,
                  to_char(updated_at at time zone 'Asia/Shanghai','YYYY-MM-DD HH24:MI') as updated_at
             from mem.doc
            where user_id=%s and path like 'coverage/daily-%%'
              and path not like '%%-FAIL.md'
            order by path desc limit %s""",
        (uid, limit),
    )
    out = []
    for r in rows:
        meta = {}
        body = r.get("body") or ""
        _m = re.search(r"<!--\s*coverage-check:v1\s*(\{.*?\})\s*-->", body, re.S)
        if _m:
            try:
                meta = json.loads(_m.group(1))
            except Exception:
                meta = {}
        out.append({
            "path": r["path"], "title": r["title"], "updated_at": r["updated_at"],
            "date": meta.get("date", ""), "consistent": meta.get("consistent"),
            "diffs": len(meta.get("diffs") or []),
            "notices": meta.get("notices") or [],
            "url": f"/console/api/doc?path={r['path']}",
        })
    return {"ok": True, "items": out, "count": len(out)}


def agent_coverage_fill(agent_id: str, dry_run: bool = True,
                        user_id: str | None = None) -> dict[str, Any]:
    """一键增量补齐：把全局规则写入该 AI 的 rules_refs（dry_run 先预览）。"""
    uid = user_id or DEFAULT_USER
    cov = agent_coverage(uid)
    agent = next((a for a in cov["agents"] if a["id"] == agent_id), None)
    if not agent:
        return {"ok": False, "error": f"agent not found: {agent_id}"}
    if not agent["missing"]:
        return {"ok": True, "dry_run": dry_run, "filled": 0, "note": "已全覆盖，无需补齐"}
    # 查当前 rules_refs
    row = _one("select rules_refs from mem.ai_roster where user_id=%s and id=%s",
               (uid, agent_id))
    import json as _json
    try:
        refs = _json.loads(row["rules_refs"]) if row and row["rules_refs"] else []
    except Exception:
        refs = []
    if isinstance(refs, str):
        refs = []
    existing_paths = {r.get("path", "") if isinstance(r, dict) else str(r) for r in refs}
    # 构造补齐条目
    fill_items = []
    for p in agent["missing"]:
        if p not in existing_paths:
            fill_items.append({"path": p, "note": "全局规则增量补齐"})
    if dry_run:
        return {"ok": True, "dry_run": True, "agent_id": agent_id,
                "to_fill": len(fill_items), "items": fill_items}
    # 写入
    new_refs = refs + fill_items
    from .task_board import _exec
    _exec("update mem.ai_roster set rules_refs=%s::jsonb, updated_at=now() where user_id=%s and id=%s",
          (_json.dumps(new_refs, ensure_ascii=False), uid, agent_id))
    return {"ok": True, "dry_run": False, "agent_id": agent_id,
            "filled": len(fill_items), "note": "已补齐，复验变绿"}


def flows_board(user_id: str | None = None) -> dict[str, Any]:
    """流程聚合（只读，T-flow-page 用）：每个流程的全量节点+边+状态。"""
    uid = user_id or DEFAULT_USER
    flows = _rows(
        """select f.id, f.title, f.description, f.status, f.owner_post, f.source_doc,
                  f.updated_at,
                  coalesce((select jsonb_agg(jsonb_build_object(
                        'seq', n.seq, 'title', n.title, 'executor', n.executor,
                        'gate', n.gate, 'artifact', n.artifact, 'status', n.status,
                        'source', n.source) order by n.seq)
                      from mem.flow_node n where n.flow_id=f.id), '[]'::jsonb) as nodes,
                  coalesce((select jsonb_agg(jsonb_build_object(
                        'from_seq', e.from_seq, 'to_seq', e.to_seq,
                        'relation', e.relation, 'note', e.note) order by e.id)
                      from mem.flow_edge e where e.flow_id=f.id), '[]'::jsonb) as edges
           from mem.flow_process f
          where f.user_id=%s
          order by (f.status='active') desc, f.updated_at desc""",
        (uid,),
    )
    return {"ok": True, "flows": flows}


def flow_detail(flow_id: str, user_id: str | None = None) -> dict[str, Any]:
    """单流程详情（只读）：节点序列+边（同 flows_board 的单条）。"""
    uid = user_id or DEFAULT_USER
    fid = (flow_id or "").strip()
    proc = _one("select * from mem.flow_process where user_id=%s and id=%s", (uid, fid))
    if not proc:
        return {"ok": False, "error": f"流程不存在：{flow_id}"}
    nodes = _rows(
        "select seq, title, executor, gate, artifact, status, source "
        "from mem.flow_node where flow_id=%s order by seq", (fid,))
    edges = _rows(
        "select from_seq, to_seq, relation, note from mem.flow_edge "
        "where flow_id=%s order by id", (fid,))
    return {"ok": True, "flow": proc, "nodes": nodes, "edges": edges}


def flow_runtime(flow_id: str, user_id: str | None = None) -> dict[str, Any]:
    """流程运行态（t-20261202-d1a8ef）：数据来源 collab_task 状态分布 +
    task_run_log 最近执行事件（不假造状态）。"""
    uid = user_id or DEFAULT_USER
    fid = (flow_id or "").strip()
    proc = _one("select * from mem.flow_process where user_id=%s and id=%s", (uid, fid))
    if not proc:
        return {"ok": False, "error": f"流程不存在：{flow_id}"}
    # 关联执行：collab_task 状态分布（流程是模板，执行池=当前任务）
    state_dist = _rows(
        """select state, count(*) as n from mem.collab_task
          where user_id=%s and state in ('pending','dispatched','claimed','running')
          group by state order by n desc""", (uid,))
    # 最近执行事件（task_run_log）
    recent = _rows(
        """select task_id, event, ai_id, state_before, state_after, started_at
             from mem.task_run_log
            where user_id=%s
            order by id desc limit 10""", (uid,))
    return {"ok": True, "flow": proc, "state_dist": state_dist,
            "recent_events": recent,
            "source_note": "运行态来源：collab_task 状态分布 + task_run_log 执行事件（真实数据）"}


def flow_duplicate(flow_id: str, new_title: str = "",
                  user_id: str | None = None) -> dict[str, Any]:
    """复刻为新流程：生成独立副本（不共享 id）。"""
    uid = user_id or DEFAULT_USER
    fid = (flow_id or "").strip()
    src = _one("select * from mem.flow_process where user_id=%s and id=%s", (uid, fid))
    if not src:
        return {"ok": False, "error": f"流程不存在：{flow_id}"}
    import secrets as _sec
    new_id = "flow:" + _sec.token_hex(4)
    title = (new_title or "").strip() or f"{src['title']}（副本）"
    _exec(
        """insert into mem.flow_process (id, user_id, title, description, status, owner_post, source_doc)
           values (%s,%s,%s,%s,'active',%s,%s)""",
        (new_id, uid, title[:200], src["description"] or "", src["owner_post"] or "",
         src["source_doc"] or ""))
    # 复制节点与连线
    nodes = _rows("select seq, title, executor, gate, artifact, status, source from mem.flow_node where flow_id=%s order by seq", (fid,))
    edges = _rows("select from_seq, to_seq, relation, note from mem.flow_edge where flow_id=%s order by id", (fid,))
    for n in nodes:
        _exec(
            """insert into mem.flow_node (flow_id, seq, title, executor, gate, artifact, status, source)
               values (%s,%s,%s,%s,%s,%s,%s,%s)""",
            (new_id, n["seq"], n["title"], n["executor"], n["gate"], n["artifact"],
             n["status"], n["source"]))
    for e in edges:
        _exec(
            """insert into mem.flow_edge (flow_id, from_seq, to_seq, relation, note)
               values (%s,%s,%s,%s,%s)""",
            (new_id, e["from_seq"], e["to_seq"], e["relation"], e["note"] or ""))
    return {"ok": True, "id": new_id, "title": title, "copied_nodes": len(nodes),
            "copied_edges": len(edges), "note": "已生成独立副本（不共享 id）"}


def flow_save_edit(flow_id: str, nodes: Any = None, edges: Any = None,
                   title: str = "", description: str = "",
                   user_id: str | None = None) -> dict[str, Any]:
    """增量维护：增删改节点/连线（nodes=[{seq,title,...}] 全量替换；edges 同）。"""
    uid = user_id or DEFAULT_USER
    fid = (flow_id or "").strip()
    proc = _one("select id from mem.flow_process where user_id=%s and id=%s", (uid, fid))
    if not proc:
        return {"ok": False, "error": f"流程不存在：{flow_id}"}
    import json as _json
    if title.strip():
        _exec("update mem.flow_process set title=%s, updated_at=now() where id=%s",
              (title[:200], fid))
    if description.strip():
        _exec("update mem.flow_process set description=%s, updated_at=now() where id=%s",
              (description[:2000], fid))
    if nodes is not None:
        if not isinstance(nodes, list):
            return {"ok": False, "error": "nodes 必须是数组"}
        # 全量替换（删旧插新）
        _exec("delete from mem.flow_node where flow_id=%s", (fid,))
        for n in nodes:
            if not isinstance(n, dict):
                continue
            _exec(
                """insert into mem.flow_node (flow_id, seq, title, executor, gate, artifact, status, source)
                   values (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (fid, int(n.get("seq", 0)), str(n.get("title", ""))[:200],
                 str(n.get("executor", ""))[:100], str(n.get("gate", ""))[:100],
                 str(n.get("artifact", ""))[:200], str(n.get("status", "pending"))[:30],
                 str(n.get("source", ""))[:300]))
    if edges is not None:
        if not isinstance(edges, list):
            return {"ok": False, "error": "edges 必须是数组"}
        _exec("delete from mem.flow_edge where flow_id=%s", (fid,))
        for e in edges:
            if not isinstance(e, dict):
                continue
            _exec(
                """insert into mem.flow_edge (flow_id, from_seq, to_seq, relation, note)
                   values (%s,%s,%s,%s,%s)""",
                (fid, int(e.get("from_seq", 0)), int(e.get("to_seq", 0)),
                 str(e.get("relation", "flow_next"))[:30], str(e.get("note", ""))[:300]))
    return {"ok": True, "id": fid, "note": "增量维护已保存"}


def posts_board(user_id: str | None = None) -> dict[str, Any]:
    """岗位聚合（只读，T4 面板用）：每个岗位的全量档案 + 未结任务数/事件数/
    最近执行 + 交接包摘要。复用 handover_tools._aggregate 口径。"""
    from .handover_tools import _aggregate

    uid = user_id or DEFAULT_USER
    posts = _rows(
        """select id, name, post_title, duties, rules_refs, context_pack_path,
                  handover_doc_path, exclusive, role, model, vendor, enabled,
                  health_status, health_note, preferred_order, is_free,
                  is_preferred, tool_type, base_url, current_task_id
           from mem.ai_roster where user_id=%s
           order by case when exclusive then 0 else 1 end, preferred_order, id""",
        (uid,),
    )
    out = []
    for p in posts:
        a = _aggregate(uid, p["id"])
        if not a.get("ok"):
            continue
        out.append({
            **{k: p[k] for k in ("id", "name", "post_title", "duties", "rules_refs",
                                "context_pack_path", "handover_doc_path", "exclusive",
                                "role", "model", "vendor", "enabled", "health_status",
                                "health_note", "preferred_order", "is_free",
                                "is_preferred", "tool_type", "base_url",
                                "current_task_id")},
            "open_tasks": len(a["open_tasks"]),
            "pending_asks": len(a["pending_asks"]),
            "pending_docs": len(a["pending_docs"]),
            "open_task_ids": [t["id"] for t in a["open_tasks"][:5]],
            "handover_path": p["handover_doc_path"] or "",
            "conv_scoped": {c["source"]: c["n"] for c in a["conv_counts"]},
        })
    return {"ok": True, "posts": out}


def run_log_stream(task_id: str, user_id: str | None = None) -> dict[str, Any]:
    """单任务执行日志流（只读）：时间线 run_log 全量行。"""
    uid = user_id or DEFAULT_USER
    rows = _rows(
        """select id, run_id, seq, ai_id, model, vendor, tool, via, event,
                  state_before, state_after, done_items, undone_items,
                  acceptance_result, anchor, note, started_at, ended_at
             from mem.task_run_log
            where user_id=%s and task_id=%s
            order by id asc""",
        (uid, task_id),
    )
    return {"ok": True, "task_id": task_id, "logs": rows}


def register_collab(mcp) -> None:  # noqa: ANN001
    from .json_out import SafeJSONResponse as JSONResponse

    def _uid(request: Request) -> str:
        u = getattr(request.state, "user", None) or request.query_params.get("user") or DEFAULT_USER
        return str(u)

    def collab_overview(request: Request) -> JSONResponse:
        return JSONResponse(overview(_uid(request)))

    def collab_roster(request: Request) -> JSONResponse:
        return JSONResponse(roster_list(_uid(request)))

    async def collab_roster_save(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            return JSONResponse(roster_save(
                str(body.get("id", "")), name=str(body.get("name", "")),
                model=str(body.get("model", "")), vendor=str(body.get("vendor", "")),
                pros=str(body.get("pros", "")), cons=str(body.get("cons", "")),
                scenarios=str(body.get("scenarios", "")),
                capabilities=body.get("capabilities") or [],
                entrypoint=str(body.get("entrypoint", "")),
                is_free=body.get("is_free"), is_preferred=body.get("is_preferred"),
                preferred_order=body.get("preferred_order"),
                enabled=body.get("enabled"), role=body.get("role"),
                health_status=body.get("health_status"),
                health_note=str(body.get("health_note", "")),
                current_task_id=str(body.get("current_task_id", "")),
                meta=body.get("meta"), user_id=_uid(request)))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def collab_roster_delete(request: Request) -> JSONResponse:
        body = await request.json()
        return JSONResponse(roster_delete(str(body.get("id", "")), _uid(request)))

    async def collab_roster_reorder(request: Request) -> JSONResponse:
        body = await request.json()
        return JSONResponse(roster_reorder(body.get("orders") or {}, _uid(request)))

    def collab_rules(request: Request) -> JSONResponse:
        return JSONResponse(rules_list(_uid(request)))

    async def collab_rule_save(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            return JSONResponse(rule_save(
                rule_id=str(body.get("id", "")), effect=str(body.get("effect", "deny")),
                scope=str(body.get("scope", "action")), pattern=str(body.get("pattern", "")),
                match=str(body.get("match", "glob")), ai_id=str(body.get("ai_id", "")),
                reason=str(body.get("reason", "")), enabled=bool(body.get("enabled", True)),
                user_id=_uid(request)))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def collab_rule_delete(request: Request) -> JSONResponse:
        body = await request.json()
        return JSONResponse(rule_delete(str(body.get("id", "")), _uid(request)))

    def collab_authorize(request: Request) -> JSONResponse:
        ai = request.query_params.get("ai", "")
        scope = request.query_params.get("scope", "action")
        target = request.query_params.get("target", "")
        return JSONResponse(authorize(ai, scope, target, _uid(request)))

    def collab_messages(request: Request) -> JSONResponse:
        unraw = request.query_params.get("unread")
        unread = None if unraw in (None, "") else unraw in ("1", "true", "True", "yes")
        modal_raw = request.query_params.get("modal")
        modal = None if modal_raw in (None, "") else modal_raw in ("1", "true", "True", "yes")
        try:
            limit = int(request.query_params.get("limit", "50"))
        except ValueError:
            limit = 50
        return JSONResponse(message_list(unread=unread, modal=modal, limit=limit,
                                         user_id=_uid(request)))

    async def collab_message_create(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            return JSONResponse(message_create(
                title=str(body.get("title", "")), body=str(body.get("body", "")),
                level=str(body.get("level", "info")), source=str(body.get("source", "")),
                modal=bool(body.get("modal", False)),
                expires_at=str(body.get("expires_at", "")), user_id=_uid(request)))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def collab_message_read(request: Request) -> JSONResponse:
        body = await request.json()
        return JSONResponse(message_read(ids=body.get("ids") or [],
                                         mark_all=bool(body.get("all", False)),
                                         user_id=_uid(request)))

    mcp.custom_route("/console/api/collab/overview", methods=["GET"])(collab_overview)
    mcp.custom_route("/console/api/collab/roster", methods=["GET"])(collab_roster)
    mcp.custom_route("/console/api/collab/roster/save", methods=["POST"])(collab_roster_save)
    mcp.custom_route("/console/api/collab/roster/delete", methods=["POST"])(collab_roster_delete)
    mcp.custom_route("/console/api/collab/roster/reorder", methods=["POST"])(collab_roster_reorder)

    mcp.custom_route("/console/api/collab/rules", methods=["GET"])(collab_rules)
    mcp.custom_route("/console/api/collab/rules/save", methods=["POST"])(collab_rule_save)
    mcp.custom_route("/console/api/collab/rules/delete", methods=["POST"])(collab_rule_delete)
    mcp.custom_route("/console/api/collab/rules/check", methods=["GET"])(collab_authorize)

    mcp.custom_route("/console/api/collab/messages", methods=["GET"])(collab_messages)
    mcp.custom_route("/console/api/collab/messages/create", methods=["POST"])(collab_message_create)
    mcp.custom_route("/console/api/collab/messages/read", methods=["POST"])(collab_message_read)

    # ── 第二批：协作任务 / 事件 / 派单 / 探针上报 ──
    def collab_tasks(request: Request) -> JSONResponse:
        st = request.query_params.get("state", "")
        try:
            lim = int(request.query_params.get("limit", "100"))
        except ValueError:
            lim = 100
        return JSONResponse(task_list(state=st, limit=lim,
                                     sort=request.query_params.get("sort", "roi"),
                                     quadrant=request.query_params.get("quadrant", ""),
                                     parent_card=request.query_params.get("parent_card", ""),
                                     user_id=_uid(request)))

    async def collab_task_create(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            return JSONResponse(task_create(
                title=str(body.get("title", "")), kind=str(body.get("kind", "task")),
                capability=str(body.get("capability", "")), requirement=str(body.get("requirement", "")),
                parent_card=str(body.get("parent_card", "")), brief=body.get("brief"),
                deadline=body.get("deadline"), want_ai=str(body.get("want_ai", "")),
                want_model=str(body.get("want_model", "")),
                want_post=str(body.get("want_post", "")), user_id=_uid(request)))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def collab_dispatch(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            return JSONResponse(dispatch(str(body.get("id", "")), body.get("capability"),
                                        ai_id=str(body.get("ai_id") or "") or None,
                                        user_id=_uid(request),
                                        force=bool(body.get("force", False))))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def collab_claim(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            return JSONResponse(claim(str(body.get("id", "")), str(body.get("ai_id", "")),
                                       _uid(request), force=bool(body.get("force", False))))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    def collab_task_deps(request: Request) -> JSONResponse:
        tid = (request.query_params.get("task_id") or "").strip()
        if not tid:
            return JSONResponse({"ok": False, "error": "task_id 必填"}, status_code=400)
        return JSONResponse(depends_on(tid, _uid(request)))

    async def collab_heartbeat(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            return JSONResponse(heartbeat(str(body.get("id", "")), str(body.get("ai_id", "")),
                                           str(body.get("note", "")), _uid(request)))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def collab_finish(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            return JSONResponse(finish(str(body.get("id", "")), bool(body.get("ok", True)),
                                       str(body.get("anchor", "")), str(body.get("msg", "")),
                                       str(body.get("ai_id", "")), _uid(request),
                                       force=bool(body.get("force", False))))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def collab_review_reject(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            return JSONResponse(review_reject(
                str(body.get("id", "")), str(body.get("reviewer_ai", "")),
                str(body.get("reason", "")), str(body.get("evidence", "")),
                user_id=_uid(request), via="panel"))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def collab_handoff(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            return JSONResponse(handoff(str(body.get("id", "")), str(body.get("reason", "")),
                                        str(body.get("from_ai", "")), _uid(request)))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def collab_sweep(request: Request) -> JSONResponse:
        return JSONResponse(timeout_sweep(_uid(request)))

    def collab_events(request: Request) -> JSONResponse:
        tid = request.query_params.get("task_id", "")
        try:
            lim = int(request.query_params.get("limit", "80"))
        except ValueError:
            lim = 80
        return JSONResponse(events_list(limit=lim, task_id=tid, user_id=_uid(request)))

    def collab_tasks_detail(request: Request) -> JSONResponse:
        try:
            lim = int(request.query_params.get("limit", "100"))
        except ValueError:
            lim = 100
        return JSONResponse(tasks_detail(limit=lim, user_id=_uid(request),
                                         sort=request.query_params.get("sort", "roi"),
                                         state=request.query_params.get("state", "")))

    async def collab_task_update(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            imp = body.get("importance")
            urg = body.get("urgency")
            return JSONResponse(task_update(
                str(body.get("id", "")),
                importance=int(imp) if imp not in (None, "") else None,
                urgency=int(urg) if urg not in (None, "") else None,
                deadline=body.get("deadline") or None,
                title=str(body.get("title", "")),
                note=str(body.get("note", "")),
                ai_id=str(body.get("ai_id", "")),
                user_id=_uid(request)))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    def collab_run_log(request: Request) -> JSONResponse:
        return JSONResponse(run_log_stream(request.query_params.get("task_id", ""),
                                         user_id=_uid(request)))

    def collab_task_deps_view(request: Request) -> JSONResponse:
        tid = request.query_params.get("task_id", "")
        if tid:
            return JSONResponse(task_deps(tid, user_id=_uid(request)))
        return JSONResponse(task_deps_map(user_id=_uid(request)))

    def collab_plans(request: Request) -> JSONResponse:
        q = request.query_params.get("q", "")
        try:
            lim = int(request.query_params.get("limit", "50"))
        except ValueError:
            lim = 50
        return JSONResponse(plans_list(q=q, limit=lim, user_id=_uid(request)))

    def collab_decision_related(request: Request) -> JSONResponse:
        return JSONResponse(decision_related(request.query_params.get("path", ""),
                                            user_id=_uid(request)))

    def collab_decision_timeline(request: Request) -> JSONResponse:
        return JSONResponse(decision_timeline(request.query_params.get("task_id", ""),
                                             user_id=_uid(request)))

    def collab_entity_brief(request: Request) -> JSONResponse:
        return JSONResponse(entity_brief(request.query_params.get("type", ""),
                                         request.query_params.get("id", ""),
                                         user_id=_uid(request)))

    def collab_test_report_get(request: Request) -> JSONResponse:
        return JSONResponse(test_report_get(request.query_params.get("task_id", ""),
                                          user_id=_uid(request)))

    async def collab_test_report_save(request: Request) -> JSONResponse:
        try:
            body = await request.json()
            return JSONResponse(test_report_save(
                task_id=str(body.get("task_id", "")), kind=str(body.get("kind", "unit")),
                env=str(body.get("env", "")), cases=body.get("cases"),
                summary=str(body.get("summary", "")), issues=body.get("issues"),
                avoid_tips=str(body.get("avoid_tips", "")),
                rebuild_required=bool(body.get("rebuild_required", False)),
                rebuild_reason=str(body.get("rebuild_reason", "")),
                user_id=_uid(request)))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def collab_test_report_review(request: Request) -> JSONResponse:
        try:
            body = await request.json()
            rid = int(body.get("report_id", 0))
            reviewer = str(body.get("reviewer", "")).strip()
            note = str(body.get("note", "")).strip()
            if not rid or not reviewer:
                return JSONResponse({"ok": False, "error": "report_id 与 reviewer 必填"}, status_code=400)
            _exec(
                """update mem.test_report set manual_review=%s::jsonb
                  where id=%s and user_id=%s""",
                (json.dumps({"status": "done", "reviewer": reviewer[:60],
                             "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                             "note": note[:300]}, ensure_ascii=False), rid, _uid(request)))
            return JSONResponse({"ok": True, "report_id": rid, "manual_review": "done"})
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)

    async def collab_agent_coverage_fill(request: Request) -> JSONResponse:
        try:
            body = await request.json()
            return JSONResponse(agent_coverage_fill(
                agent_id=str(body.get("agent_id", "")),
                dry_run=bool(body.get("dry_run", True)), user_id=_uid(request)))
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)

    def collab_agent_coverage(request: Request) -> JSONResponse:
        return JSONResponse(agent_coverage(user_id=_uid(request)))

    def collab_coverage_recent(request: Request) -> JSONResponse:
        limit = request.query_params.get("limit", "7")
        return JSONResponse(coverage_recent(limit=limit, user_id=_uid(request)))

    def collab_flows_board(request: Request) -> JSONResponse:
        return JSONResponse(flows_board(user_id=_uid(request)))

    def collab_flow_detail(request: Request) -> JSONResponse:
        return JSONResponse(flow_detail(request.query_params.get("flow_id", ""),
                                       user_id=_uid(request)))

    async def collab_flow_runtime(request: Request) -> JSONResponse:
        return JSONResponse(flow_runtime(request.query_params.get("flow_id", ""),
                                       user_id=_uid(request)))

    async def collab_flow_duplicate(request: Request) -> JSONResponse:
        try:
            body = await request.json()
            return JSONResponse(flow_duplicate(
                flow_id=str(body.get("flow_id", "")),
                new_title=str(body.get("new_title", "")), user_id=_uid(request)))
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)

    async def collab_flow_save_edit(request: Request) -> JSONResponse:
        try:
            body = await request.json()
            return JSONResponse(flow_save_edit(
                flow_id=str(body.get("flow_id", "")),
                nodes=body.get("nodes"), edges=body.get("edges"),
                title=str(body.get("title", "")), description=str(body.get("description", "")),
                user_id=_uid(request)))
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)

    def collab_posts_board(request: Request) -> JSONResponse:
        return JSONResponse(posts_board(user_id=_uid(request)))

    async def collab_handover_refresh(request: Request) -> JSONResponse:
        from .handover_tools import _aggregate, _render, _write_doc

        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return JSONResponse({"ok": False, "error": "body 必须是 JSON"}, status_code=400)
        post = str((body or {}).get("post") or "").strip().lower()
        if not post:
            return JSONResponse({"ok": False, "error": "post 必填"}, status_code=400)
        a = _aggregate(_uid(request), post)
        if not a.get("ok"):
            return JSONResponse({"ok": False, "error": a.get("error")}, status_code=404)
        path = _write_doc(_uid(request), post, _render(a, post))
        return JSONResponse({"ok": True, "path": path})

    async def collab_probe_report(request: Request) -> JSONResponse:
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return JSONResponse({"ok": False, "error": "body 必须是 JSON"}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"ok": False, "error": "body 必须是 JSON 对象"}, status_code=400)
        return JSONResponse(probe_report(body.get("rows") or [], _uid(request)))

    mcp.custom_route("/console/api/collab/tasks", methods=["GET"])(collab_tasks)
    mcp.custom_route("/console/api/collab/tasks-detail", methods=["GET"])(collab_tasks_detail)
    mcp.custom_route("/console/api/collab/task/update", methods=["POST"])(collab_task_update)
    mcp.custom_route("/console/api/collab/run-log", methods=["GET"])(collab_run_log)
    mcp.custom_route("/console/api/collab/task-deps", methods=["GET"])(collab_task_deps_view)
    mcp.custom_route("/console/api/collab/decision/related", methods=["GET"])(collab_decision_related)
    mcp.custom_route("/console/api/collab/plans", methods=["GET"])(collab_plans)
    mcp.custom_route("/console/api/collab/decision/timeline", methods=["GET"])(collab_decision_timeline)
    mcp.custom_route("/console/api/collab/entity", methods=["GET"])(collab_entity_brief)
    mcp.custom_route("/console/api/collab/test-report/get", methods=["GET"])(collab_test_report_get)
    mcp.custom_route("/console/api/collab/test-report/save", methods=["POST"])(collab_test_report_save)
    mcp.custom_route("/console/api/collab/test-report/review", methods=["POST"])(collab_test_report_review)
    mcp.custom_route("/console/api/collab/agent-coverage", methods=["GET"])(collab_agent_coverage)
    mcp.custom_route("/console/api/collab/agent-coverage/fill", methods=["POST"])(collab_agent_coverage_fill)
    mcp.custom_route("/console/api/collab/coverage-recent", methods=["GET"])(collab_coverage_recent)
    mcp.custom_route("/console/api/collab/flows-board", methods=["GET"])(collab_flows_board)
    mcp.custom_route("/console/api/collab/flow-detail", methods=["GET"])(collab_flow_detail)
    mcp.custom_route("/console/api/collab/flow-runtime", methods=["GET"])(collab_flow_runtime)
    mcp.custom_route("/console/api/collab/flow-duplicate", methods=["POST"])(collab_flow_duplicate)
    mcp.custom_route("/console/api/collab/flow-save-edit", methods=["POST"])(collab_flow_save_edit)
    mcp.custom_route("/console/api/collab/posts-board", methods=["GET"])(collab_posts_board)
    mcp.custom_route("/console/api/collab/handover/refresh", methods=["POST"])(collab_handover_refresh)
    mcp.custom_route("/console/api/collab/task/create", methods=["POST"])(collab_task_create)
    mcp.custom_route("/console/api/collab/task/dispatch", methods=["POST"])(collab_dispatch)
    mcp.custom_route("/console/api/collab/task/claim", methods=["POST"])(collab_claim)
    mcp.custom_route("/console/api/collab/task/deps", methods=["GET"])(collab_task_deps)
    mcp.custom_route("/console/api/collab/task/heartbeat", methods=["POST"])(collab_heartbeat)
    mcp.custom_route("/console/api/collab/task/finish", methods=["POST"])(collab_finish)
    mcp.custom_route("/console/api/collab/task/review-reject", methods=["POST"])(collab_review_reject)
    mcp.custom_route("/console/api/collab/task/handoff", methods=["POST"])(collab_handoff)
    mcp.custom_route("/console/api/collab/sweep", methods=["POST"])(collab_sweep)
    mcp.custom_route("/console/api/collab/events", methods=["GET"])(collab_events)
    mcp.custom_route("/console/api/collab/probe/report", methods=["POST"])(collab_probe_report)
