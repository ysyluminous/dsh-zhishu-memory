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
import json
import logging
import re
from typing import Any

from starlette.requests import Request

from .config import DEFAULT_USER, MEM_DSN
from .console import _count, _rows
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
        "unread_messages": int(unread or 0),
        "rules_counts": rules.get("counts", {"allow": 0, "deny": 0}),
    }


# ── 路由注册 ─────────────────────────────────────────────────────────────────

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
