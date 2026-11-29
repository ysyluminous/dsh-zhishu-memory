"""预设在线管理：`mem.preset_registry` + `mem.doc(kind=preset)` 的读写端点。

预设不住本地文件，全部住在 PG 里，面板在线看/在线改；install/init.sql 从库里导出分发。
    GET  /console/api/presets          列表（分组 + 搜索 + 分页）
    GET  /console/api/presets/detail   单条全文（?ref=presets/flow/capture.md）
    POST /console/api/presets/save     新增/修改（write_auth）
"""
from __future__ import annotations

import hashlib
import logging
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from .console import _count, _rows
from .task_board import _exec, write_auth

log = logging.getLogger("dsh-zhishu-memory.presets")

_TS = "to_char({col} at time zone 'Asia/Shanghai','YYYY-MM-DD HH24:MI')"


def _qs(request: Request, key: str, default: str = "") -> str:
    return (request.query_params.get(key) or default).strip()


def presets_list(request: Request) -> JSONResponse:
    q = _qs(request, "q")
    group = _qs(request, "group")
    limit = min(int(_qs(request, "limit", "200") or 200), 500)
    offset = max(int(_qs(request, "offset", "0") or 0), 0)

    where = ["r.kind = 'doc'"]
    params: list[Any] = []
    if group:
        where.append("r.group_name = %s")
        params.append(group)
    if q:
        like = f"%{q}%"
        where.append("(d.title like %s or d.path like %s)")
        params.extend([like, like])
    wsql = " and ".join(where)

    total = _count(
        f"select count(*) as n from mem.preset_registry r join mem.doc d on d.path = r.ref where {wsql}",
        tuple(params),
    )
    rows = _rows(
        f"""
        select r.key, r.ref as path, r.group_name, d.title, d.kind, d.visibility,
               length(d.body) as body_len, d.hash,
               {_TS.format(col='d.updated_at')} as updated_at
        from mem.preset_registry r join mem.doc d on d.path = r.ref
        where {wsql}
        order by r.group_name, r.ref
        limit %s offset %s
        """,
        (*params, limit, offset),
    )
    groups = _rows(
        """select group_name, count(*) as n from mem.preset_registry
        where kind = 'doc' group by 1 order by 1"""
    )
    return JSONResponse({"ok": True, "total": total, "rows": rows, "groups": groups})


def presets_detail(request: Request) -> JSONResponse:
    ref = _qs(request, "ref")
    if not ref:
        return JSONResponse({"ok": False, "error": "ref 必填"}, status_code=400)
    rows = _rows(
        f"""
        select d.path, d.kind, d.title, d.body, d.visibility, d.hash,
               {_TS.format(col='d.updated_at')} as updated_at
        from mem.doc d where d.path = %s
        """,
        (ref,),
    )
    if not rows:
        return JSONResponse({"ok": False, "error": f"预设不存在: {ref}"}, status_code=404)
    return JSONResponse({"ok": True, "row": rows[0]})


async def presets_save(request: Request) -> JSONResponse:
    ok, via = write_auth(request)
    if not ok:
        return JSONResponse({"ok": False, "error": "需要登录会话"}, status_code=401)
    body = await request.json()
    ref = str(body.get("ref", "")).strip()
    title = str(body.get("title", "")).strip()
    content = str(body.get("body", ""))
    group = str(body.get("group_name", "general")).strip() or "general"
    visibility = str(body.get("visibility", "public")).strip()
    actor = str(body.get("actor", "page")).strip()
    if not ref.startswith("presets/"):
        return JSONResponse({"ok": False, "error": "预设路径必须以 presets/ 开头"}, status_code=400)
    if visibility not in ("public", "personal"):
        return JSONResponse({"ok": False, "error": "visibility 仅 public/personal"}, status_code=400)

    h = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
    _exec(
        """
        insert into mem.doc (path, kind, title, body, hash, updated_at, visibility)
        values (%s, 'preset', %s, %s, %s, now(), %s)
        on conflict (path) do update
          set title = excluded.title, body = excluded.body, hash = excluded.hash,
              updated_at = now(), visibility = excluded.visibility
        """,
        (ref, title, content, h, visibility),
    )
    _exec(
        """
        insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at)
        values (%s, 'doc', %s, %s, %s, now())
        on conflict (key) do update
          set ref = excluded.ref, group_name = excluded.group_name, updated_at = now()
        """,
        (f"preset:{ref}", ref, group, f"saved by {actor} via {via}"),
    )
    log.info("preset saved ref=%s via=%s actor=%s len=%s", ref, via, actor, len(content))
    return JSONResponse({"ok": True, "ref": ref, "hash": h})


def register_presets(mcp) -> None:
    mcp.custom_route("/console/api/presets", methods=["GET"])(presets_list)
    mcp.custom_route("/console/api/presets/detail", methods=["GET"])(presets_detail)
    mcp.custom_route("/console/api/presets/save", methods=["POST"])(presets_save)
