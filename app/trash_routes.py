"""回收站路由注册（t-20261202-a8ddbf）：面板「回收站」页的后端接口。

路径统一 /console/api/trash/*，全部走 console_auth 的登录门；写操作留痕
mem.task_event（task_board.audit），彻底删除另写 mem.tombstone。
"""
from __future__ import annotations

from typing import Any

from .json_out import SafeJSONResponse as JSONResponse
from .trash_tools import scan, soft_delete, restore, hard_delete


def register_trash(mcp) -> None:  # noqa: ANN001
    def _uid(request):
        return getattr(request.state, "user", None) or "owner"

    def trash_scan(request):
        kind = request.query_params.get("kind", "all")
        try:
            keep = int(request.query_params.get("keep_days", "7"))
        except ValueError:
            keep = 7
        try:
            lim = int(request.query_params.get("limit", "500"))
        except ValueError:
            lim = 500
        return JSONResponse({"ok": True, **scan(kind=kind, keep_days=keep, limit=lim,
                                        user_id=_uid(request))})

    async def trash_soft(request):
        body = await request.json()
        res = soft_delete(
            str(body.get("subject_type", "")), str(body.get("subject_id", "")),
            str(body.get("reason", "")), actor=str(body.get("actor", "")),
            user_id=_uid(request))
        return JSONResponse(res if res.get("ok") else {"ok": False, "error": res.get("error")},
                              status_code=200 if res.get("ok") else 400)

    async def trash_restore(request):
        body = await request.json()
        res = restore(
            str(body.get("subject_type", "")), str(body.get("subject_id", "")),
            actor=str(body.get("actor", "")), user_id=_uid(request))
        return JSONResponse(res if res.get("ok") else {"ok": False, "error": res.get("error")},
                              status_code=200 if res.get("ok") else 400)

    async def trash_hard(request):
        body = await request.json()
        res = hard_delete(
            str(body.get("subject_type", "")), str(body.get("subject_id", "")),
            str(body.get("reason", "")), actor=str(body.get("actor", "")),
            confirm=bool(body.get("confirm")), user_id=_uid(request))
        return JSONResponse(res if res.get("ok") else {"ok": False, "error": res.get("error")},
                              status_code=200 if res.get("ok") else 400)

    mcp.custom_route("/console/api/trash/scan", methods=["GET"])(trash_scan)
    mcp.custom_route("/console/api/trash/soft", methods=["POST"])(trash_soft)
    mcp.custom_route("/console/api/trash/restore", methods=["POST"])(trash_restore)
    mcp.custom_route("/console/api/trash/hard", methods=["POST"])(trash_hard)
