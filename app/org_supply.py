"""组织体系 · 供应商/模型/岗位（2026-12-01 用户拍板「全部执行」）。

承接 collab.py：
  - mem.llm_vendor / mem.llm_model  模型供应链（base_url+key 拉 /models，免费/优先/排序可配）
  - mem.org_post / mem.org_post_holder 岗位与任职切换（今天 Strata+OpenCode，后天 pi…全程留痕）
派单选模型沿用同一套口径：enabled + free 优先 + priority_order 升序；429 限流由调度方顺延下一档。

安全：api_key 明文入库（MVP），**所有出口一律掩码**（mask_key），日志不回显。
路由同 collab：/console/api/* 由 ConsoleAuthMiddleware 统一鉴权。
"""

from __future__ import annotations

import json
import logging
import secrets
import urllib.request
from typing import Any

from starlette.requests import Request

from .json_out import SafeJSONResponse as JSONResponse  # datetime/Decimal 原样值不 500（项目统一出口）

from .config import DEFAULT_USER
from .console import _rows
from .task_board import _exec

log = logging.getLogger("dsh-zhishu-memory.org_supply")

VALID_STATUS_VENDOR = ("active", "paused", "error")
VALID_STATUS_POST = ("active", "idle", "archived")


def mask_key(key: str) -> str:
    k = (key or "").strip()
    if not k:
        return ""
    if len(k) <= 8:
        return "****"
    return f"{k[:3]}****{k[-4:]}"


def vendor_list(user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    rows = _rows(
        "select id,user_id,vendor_key,name,base_url,auth_style,is_free,priority_order,status,"
        "last_sync_at,last_error,meta,api_key from mem.llm_vendor where user_id=%s order by priority_order,id",
        (uid,))
    for r in rows:
        r["api_key_mask"] = mask_key(str(r.pop("api_key") or ""))
    return {"ok": True, "vendors": rows}


def vendor_save(body: dict[str, Any], user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    key = str((body or {}).get("vendor_key") or "").strip().lower()
    base = str((body or {}).get("base_url") or "").strip().rstrip("/")
    if not key or not base:
        raise ValueError("vendor_key/base_url 必填")
    vid = str((body or {}).get("id") or "").strip() or ("vend-" + secrets.token_hex(3))
    name = str((body or {}).get("name") or "").strip() or key
    auth = str((body or {}).get("auth_style") or "bearer").strip() or "bearer"
    status = str((body or {}).get("status") or "active").strip() or "active"
    if status not in VALID_STATUS_VENDOR:
        status = "active"
    is_free = bool((body or {}).get("is_free"))
    order = int((body or {}).get("priority_order") or 100)
    new_key = str((body or {}).get("api_key") or "").strip()
    _upsert_vendor(vid, body, uid, key[:60], base[:300], name[:120], auth[:20],
                   is_free, order, status, new_key)
    row = (_rows("select id from mem.llm_vendor where user_id=%s and vendor_key=%s", (uid, key[:60])) or [None])[0]
    return vendor_get((row or {}).get("id"), uid) if row else {"ok": True, "id": vid}


def _upsert_vendor(vid: str, body: dict[str, Any], uid: str, key: str, base: str,
                   name: str, auth: str, is_free: bool, order: int, status: str,
                   new_key: str) -> None:
    """幂等写入：有 key 才更新 api_key（避免清空）。"""
    if new_key:
        _exec(
            """insert into mem.llm_vendor
                 (id,user_id,vendor_key,name,base_url,auth_style,api_key,is_free,priority_order,status)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               on conflict (user_id, vendor_key) do update set name=excluded.name,
                 base_url=excluded.base_url, auth_style=excluded.auth_style, api_key=excluded.api_key,
                 is_free=excluded.is_free, priority_order=excluded.priority_order,
                 status=excluded.status, updated_at=now()""",
            (vid, uid, key, name, base, auth, new_key, is_free, order, status))
    else:
        _exec(
            """insert into mem.llm_vendor
                 (id,user_id,vendor_key,name,base_url,auth_style,is_free,priority_order,status)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s)
               on conflict (user_id, vendor_key) do update set name=excluded.name,
                 base_url=excluded.base_url, auth_style=excluded.auth_style,
                 is_free=excluded.is_free, priority_order=excluded.priority_order,
                 status=excluded.status, updated_at=now()""",
            (vid, uid, key, name, base, auth, is_free, order, status))


def vendor_get(vendor_id: str | None = None, user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    row = None
    if vendor_id:
        row = (_rows("select id,user_id,vendor_key,name,base_url,auth_style,is_free,priority_order,"
                     "status,last_sync_at,last_error,meta,api_key from mem.llm_vendor where id=%s and user_id=%s",
                     (vendor_id, uid)) or [None])[0]
    if not row:
        raise ValueError("供应商不存在")
    row["api_key_mask"] = mask_key(str(row.pop("api_key") or ""))
    return {"ok": True, **row}


def vendor_delete(vendor_id: str, user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    _exec("delete from mem.llm_vendor where id=%s and user_id=%s", (vendor_id, uid))
    return {"ok": True}


def _fetch_models(base_url: str, api_key: str, auth_style: str = "bearer") -> list[dict[str, Any]]:
    url = base_url.rstrip("/") + "/models"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    if api_key:
        if auth_style == "header":
            req.add_header("x-api-key", api_key)
        else:
            req.add_header("Authorization", f"Bearer {api_key}")
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
    items = data.get("data") if isinstance(data, dict) else data
    return [m for m in (items or []) if isinstance(m, dict) and m.get("id")]


def vendor_sync(vendor_id: str, user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    v = (_rows("select * from mem.llm_vendor where id=%s and user_id=%s", (vendor_id, uid)) or [None])[0]
    if not v:
        raise ValueError("供应商不存在")
    try:
        items = _fetch_models(str(v["base_url"]), str(v.get("api_key") or ""), str(v.get("auth_style") or "bearer"))
    except Exception as e:  # noqa: BLE001
        _exec("update mem.llm_vendor set status='error', last_error=%s, updated_at=now() where id=%s",
              (str(e)[:300], vendor_id))
        raise ValueError(f"拉取模型失败: {e}")
    free: list[str] = []
    for m in items:
        mid = str(m.get("id") or "").strip()
        if not mid:
            continue
        ctx = int(m.get("context_length") or m.get("max_context_length") or 0)
        max_out = int(m.get("max_tokens") or m.get("max_output_tokens") or 0)
        is_free = ("free" in mid.lower())
        if is_free:
            free.append(mid)
        _exec(
            """insert into mem.llm_model
                 (id,user_id,vendor_id,model_id,label,context_len,max_output,service_status,is_free,synced_at)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,now())
               on conflict (user_id,vendor_id,model_id) do update set context_len=excluded.context_len,
                 max_output=excluded.max_output, service_status=excluded.service_status,
                 synced_at=now(), updated_at=now()""",
            ("mdl-" + secrets.token_hex(6), uid, vendor_id, mid[:200], mid[:200], ctx, max_out,
             str(m.get("service_status") or ""), is_free))
    _exec("update mem.llm_vendor set status='active', last_sync_at=now(), last_error='', updated_at=now() where id=%s",
          (vendor_id,))
    log.info("vendor %s synced models=%d free=%d", vendor_id, len(items), len(free))
    return {"ok": True, "synced": len(items), "free": free}


def model_list(vendor_id: str = "", user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    sql = ("select m.*, v.vendor_key from mem.llm_model m join mem.llm_vendor v on v.id=m.vendor_id "
           "where m.user_id=%s")
    params: list[Any] = [uid]
    if vendor_id:
        sql += " and m.vendor_id=%s"
        params.append(vendor_id)
    sql += " order by m.is_free desc, m.priority_order, m.model_id"
    return {"ok": True, "models": _rows(sql, tuple(params))}


def model_save(body: dict[str, Any], user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    mid = str((body or {}).get("id") or "").strip()
    if not mid:
        raise ValueError("id 必填（在列表里改，不要手造 id）")
    sets, vals = [], []
    for col, cast in (("label", str), ("description", str), ("context_len", int),
                      ("max_output", int), ("priority_order", int)):
        if col in (body or {}):
            sets.append(f"{col}=%s")
            vals.append(cast((body or {})[col]))
    for col in ("is_free", "is_preferred", "enabled"):
        if col in (body or {}):
            sets.append(f"{col}=%s")
            vals.append(bool((body or {})[col]))
    if "capabilities" in (body or {}):
        sets.append("capabilities=%s")
        vals.append(json.dumps((body or {}).get("capabilities") or [], ensure_ascii=False))
    if not sets:
        return {"ok": True}
    vals.extend([mid, uid])
    _exec(f"update mem.llm_model set {','.join(sets)}, updated_at=now() where id=%s and user_id=%s", tuple(vals))
    return {"ok": True}


def model_delete(model_id: str, user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    _exec("delete from mem.llm_model where id=%s and user_id=%s", (model_id, uid))
    return {"ok": True}


def post_list(user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    rows = _rows(
        """select p.*,
             (select json_build_object('roster_id', h.roster_id, 'provider_desc', h.provider_desc,
                                      'started_at', h.started_at, 'switch_reason', h.switch_reason)
                from mem.org_post_holder h where h.post_id=p.id and h.ended_at is null
                order by h.started_at desc limit 1) as current_holder
           from mem.org_post p where p.user_id=%s order by p.created_at, p.id""", (uid,))
    return {"ok": True, "posts": rows}


def post_save(body: dict[str, Any], user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    pk = str((body or {}).get("post_key") or "").strip().lower()
    title = str((body or {}).get("title") or "").strip()
    if not pk or not title:
        raise ValueError("post_key/title 必填")
    pid = str((body or {}).get("id") or "").strip() or ("post-" + pk)
    status = str((body or {}).get("status") or "active").strip() or "active"
    if status not in VALID_STATUS_POST:
        status = "active"

    def j(name: str) -> Any:
        v = (body or {}).get(name)
        return json.dumps(v if v is not None else ([] if name != "context_pack" else {}),
                           ensure_ascii=False)

    _exec(
        """insert into mem.org_post
             (id,user_id,post_key,title,description,do_rules,dont_rules,rule_refs,plan_refs,context_pack,deliverable_spec,status)
           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           on conflict (user_id, post_key) do update set title=excluded.title, description=excluded.description,
             do_rules=excluded.do_rules, dont_rules=excluded.dont_rules, rule_refs=excluded.rule_refs,
             plan_refs=excluded.plan_refs, context_pack=excluded.context_pack,
             deliverable_spec=excluded.deliverable_spec, status=excluded.status, updated_at=now()""",
        (pid, uid, pk[:40], title[:120], str((body or {}).get("description") or "")[:2000],
         str((body or {}).get("do_rules") or "")[:2000], str((body or {}).get("dont_rules") or "")[:2000],
         j("rule_refs"), j("plan_refs"), j("context_pack"),
         str((body or {}).get("deliverable_spec") or "")[:1000], status))
    return {"ok": True, "id": pid}


def post_delete(post_id: str, user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    _exec("delete from mem.org_post where id=%s and user_id=%s", (post_id, uid))
    return {"ok": True}


def holder_current(post_id: str, user_id: str | None = None) -> dict[str, Any] | None:
    uid = user_id or DEFAULT_USER
    return (_rows("select * from mem.org_post_holder where post_id=%s and user_id=%s and ended_at is null "
                  "order by started_at desc limit 1", (post_id, uid)) or [None])[0]


def holder_switch(post_id: str, roster_id: str, provider_desc: str, reason: str = "",
                  user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    if not (_rows("select 1 from mem.org_post where id=%s and user_id=%s", (post_id, uid)) or []):
        raise ValueError("岗位不存在")
    if roster_id and not (_rows("select 1 from mem.ai_roster where id=%s and user_id=%s", (roster_id, uid)) or []):
        raise ValueError("roster_id 不在 AI 画像表里")
    _exec("update mem.org_post_holder set ended_at=now() where post_id=%s and user_id=%s and ended_at is null",
          (post_id, uid))
    _exec("""insert into mem.org_post_holder (user_id,post_id,roster_id,provider_desc,switch_reason)
             values (%s,%s,%s,%s,%s)""",
          (uid, post_id, roster_id or "", (provider_desc or "")[:200], (reason or "")[:300]))
    log.info("post %s switch -> roster=%s provider=%s", post_id, roster_id, provider_desc)
    return {"ok": True, "current": holder_current(post_id, uid)}


def holder_list(post_id: str = "", limit: int = 50, user_id: str | None = None) -> dict[str, Any]:
    uid = user_id or DEFAULT_USER
    sql = "select * from mem.org_post_holder where user_id=%s"
    params: list[Any] = [uid]
    if post_id:
        sql += " and post_id=%s"
        params.append(post_id)
    sql += " order by started_at desc limit %s"
    params.append(max(1, min(int(limit or 50), 200)))
    return {"ok": True, "holders": _rows(sql, tuple(params))}


def register_org_supply(mcp) -> None:  # noqa: ANN001
    async def _body(request: Request) -> dict[str, Any]:
        b = await request.json()
        return b if isinstance(b, dict) else {}

    def _uid(request: Request) -> str:
        u = getattr(request.state, "user", None) or request.query_params.get("user") or DEFAULT_USER
        return str(u)

    async def org_vendors(request: Request) -> JSONResponse:
        return JSONResponse(vendor_list(_uid(request)))

    async def org_vendor_save(request: Request) -> JSONResponse:
        return JSONResponse(vendor_save(await _body(request), _uid(request)))

    async def org_vendor_delete(request: Request) -> JSONResponse:
        b = await _body(request)
        return JSONResponse(vendor_delete(str(b.get("id") or ""), _uid(request)))

    async def org_vendor_sync(request: Request) -> JSONResponse:
        b = await _body(request)
        return JSONResponse(vendor_sync(str(b.get("id") or ""), _uid(request)))

    async def org_models(request: Request) -> JSONResponse:
        return JSONResponse(model_list(request.query_params.get("vendor_id") or "", _uid(request)))

    async def org_model_save(request: Request) -> JSONResponse:
        return JSONResponse(model_save(await _body(request), _uid(request)))

    async def org_model_delete(request: Request) -> JSONResponse:
        b = await _body(request)
        return JSONResponse(model_delete(str(b.get("id") or ""), _uid(request)))

    async def org_posts(request: Request) -> JSONResponse:
        return JSONResponse(post_list(_uid(request)))

    async def org_post_save(request: Request) -> JSONResponse:
        return JSONResponse(post_save(await _body(request), _uid(request)))

    async def org_post_delete(request: Request) -> JSONResponse:
        b = await _body(request)
        return JSONResponse(post_delete(str(b.get("id") or ""), _uid(request)))

    async def org_holders(request: Request) -> JSONResponse:
        q = request.query_params
        return JSONResponse(holder_list(q.get("post_id") or "", int(q.get("limit") or 50), _uid(request)))

    async def org_holder_switch(request: Request) -> JSONResponse:
        b = await _body(request)
        return JSONResponse(holder_switch(str(b.get("post_id") or ""), str(b.get("roster_id") or ""),
                                        str(b.get("provider_desc") or ""), str(b.get("reason") or ""),
                                        _uid(request)))

    mcp.custom_route("/console/api/org/vendors", methods=["GET"])(org_vendors)
    mcp.custom_route("/console/api/org/vendor/save", methods=["POST"])(org_vendor_save)
    mcp.custom_route("/console/api/org/vendor/delete", methods=["POST"])(org_vendor_delete)
    mcp.custom_route("/console/api/org/vendor/sync", methods=["POST"])(org_vendor_sync)
    mcp.custom_route("/console/api/org/models", methods=["GET"])(org_models)
    mcp.custom_route("/console/api/org/model/save", methods=["POST"])(org_model_save)
    mcp.custom_route("/console/api/org/model/delete", methods=["POST"])(org_model_delete)
    mcp.custom_route("/console/api/org/posts", methods=["GET"])(org_posts)
    mcp.custom_route("/console/api/org/post/save", methods=["POST"])(org_post_save)
    mcp.custom_route("/console/api/org/post/delete", methods=["POST"])(org_post_delete)
    mcp.custom_route("/console/api/org/holders", methods=["GET"])(org_holders)
    mcp.custom_route("/console/api/org/holder/switch", methods=["POST"])(org_holder_switch)
    log.info("org supply routes registered: vendors/models/posts/holders")
