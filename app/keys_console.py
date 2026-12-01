"""#mcp 页的 API Key 管理（2026-12-01 用户定）。

背景与口径（用户原话要点）：
- 「没有 api key mcp 会报错，避免无日志无审计」→ 配套把 MEM_REQUIRE_KEY 拧到 1，
  MCP 端无 key 一律 PermissionError（service.resolve_user 既有逻辑）。
- 「key 收归只能在页面生成」→ 生成入口只有本控制台（登录会话保护，
  ConsoleAuthMiddleware 统一拦 /console/api/*）；CLI 的 issue_key.py 降级为应急备用。
- 「添加名称和备注，可以点密码可见查看之前生成的 key」→ 新 key 的明文入
  mem.api_key.key_plain，老 key 只有哈希、key_plain 为 NULL（页面显示「未存明文」）。

鉴权：三个端点都走 session_from_request（登录 cookie），不另造权限体系。
审计：复用 console_auth.audit 落同一份 JSONL，动作 keys_create / keys_revoke。
"""
from __future__ import annotations

import anyio
from starlette.requests import Request
from starlette.responses import JSONResponse

from .console_auth import audit, session_from_request
from . import keys as keys_mod


def _guard(request: Request) -> dict[str, str] | None:
    """登录会话校验；返回 {"user": ...} 或 None（调用方回 401）。"""
    sess = session_from_request(request)  # {"user": ..., "exp": ...} 或 None
    return sess or None


async def keys_list(request: Request) -> JSONResponse:
    if not _guard(request):
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    rows = await anyio.to_thread.run_sync(keys_mod.list_keys, "owner")
    return JSONResponse({"ok": True, "rows": rows})


async def keys_create(request: Request) -> JSONResponse:
    user = _guard(request)
    if not user:
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    try:
        body = await request.json()
    except Exception:
        body = {}
    name = str((body or {}).get("name") or "")
    note = str((body or {}).get("note") or "")
    if not name.strip():
        return JSONResponse({"ok": False, "error": "名称必填（给哪个智能体/设备用）"}, status_code=400)
    try:
        row = await anyio.to_thread.run_sync(
            lambda: keys_mod.create_key("owner", name=name, note=note)
        )
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
    audit(action="keys_create", name=row["name"], fp=row["fingerprint"], actor=user.get("user"))
    return JSONResponse({"ok": True, "row": row})


async def keys_revoke(request: Request) -> JSONResponse:
    user = _guard(request)
    if not user:
        return JSONResponse({"ok": False, "error": "未登录"}, status_code=401)
    try:
        body = await request.json()
    except Exception:
        body = {}
    key_id = str((body or {}).get("id") or "").strip()
    if len(key_id) != 64:
        return JSONResponse({"ok": False, "error": "id 非法"}, status_code=400)
    removed = await anyio.to_thread.run_sync(keys_mod.revoke_key, "owner", key_id)
    if not removed:
        return JSONResponse({"ok": False, "error": "key 不存在或已吊销"}, status_code=404)
    audit(action="keys_revoke", fp="zm_" + key_id[:8], actor=user.get("user"))
    return JSONResponse({"ok": True})


def register_keys_console(mcp) -> None:  # noqa: ANN001
    mcp.custom_route("/console/api/keys", methods=["GET"])(keys_list)
    mcp.custom_route("/console/api/keys", methods=["POST"])(keys_create)
    mcp.custom_route("/console/api/keys/revoke", methods=["POST"])(keys_revoke)
