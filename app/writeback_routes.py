"""写回缺口上报与查询（t-20261202-82323c）。

为什么需要：pi 插件原来只在 `agent_end` 里判写回，且提醒只在有 UI 时弹。
Paseo 起的 pi 会话没有 UI、一轮会触发多次 agent_end（子代理），于是
「没写回」既误报又没人看得见。现在插件在轮末/会话收尾把缺口：
  ① 写本地台账 ~/.pi/agent/zhishu-writeback-pending.json（进程重启不丢）；
  ② 上报到这里，落 mem.task_event（action=writeback_missing，actor=pi-plugin）；
  ③ 有 UI 才弹通知。
本模块只做这两件事，不碰其他链路。
"""
from __future__ import annotations

from typing import Any

from starlette.requests import Request

from .json_out import SafeJSONResponse as JSONResponse
from . import task_board as _tb


def register_writeback(mcp) -> None:  # noqa: ANN001
    def _uid(request: Request) -> str:
        return getattr(request.state, "user", None) or "owner"

    async def writeback_report(request: Request) -> JSONResponse:
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return JSONResponse({"ok": False, "error": "body 必须是 JSON"}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"ok": False, "error": "body 必须是 JSON 对象"}, status_code=400)
        session_id = str(body.get("session_id", "")).strip()
        reason = str(body.get("reason", "") or "本轮结束未见 remember").strip()
        if not session_id:
            return JSONResponse({"ok": False, "error": "session_id 必填"}, status_code=400)
        note = f"writeback_missing · {session_id} · {reason}"[:400]
        _tb.audit(
            user_id=_uid(request), card_key="", action="writeback_missing",
            actor="pi-plugin", note=note,
            payload={"session_id": session_id, "reason": reason,
                     "turn_has_user": bool(body.get("turn_has_user", True))},
        )
        return JSONResponse({"ok": True, "recorded": True, "session_id": session_id})

    def writeback_pending(request: Request) -> JSONResponse:
        """最近 N 条写回缺口（只读，给面板/收尾核查用）。"""
        try:
            lim = int(request.query_params.get("limit", "50"))
        except ValueError:
            lim = 50
        lim = max(1, min(lim, 200))
        rows = _tb._rows(
            "select id, action, actor, note, payload, created_at from mem.task_event "
            "where user_id=%s and action='writeback_missing' "
            "order by id desc limit %s",
            (_uid(request), lim),
        )
        return JSONResponse({"ok": True, "count": len(rows), "items": rows})

    mcp.custom_route("/console/api/writeback/report", methods=["POST"])(writeback_report)
    mcp.custom_route("/console/api/writeback/pending", methods=["GET"])(writeback_pending)
