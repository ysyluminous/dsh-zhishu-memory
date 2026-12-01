"""Skill 库的 HTTP 端点（面板用 + 脚本用）。

鉴权口径沿用 presets / task_board：
- GET 与面板其余 7 页一致，登录中间件统一拦（这里不再重复验）；
- 所有 **写** 端点走 `write_auth`：登录 cookie 或 `x-review-token`，两条都没有一律 401。
"""
from __future__ import annotations

import logging
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from . import skills
from .task_board import write_auth

log = logging.getLogger("dsh-zhishu-memory.skills-api")


def _qs(request: Request, key: str, default: str = "") -> str:
    return (request.query_params.get(key) or default).strip()


def _int(request: Request, key: str, default: int, lo: int | None = None, hi: int | None = None) -> int:
    try:
        v = int(_qs(request, key) or default)
    except Exception:
        v = default
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


def _denied() -> JSONResponse:
    return JSONResponse({"ok": False, "error": "需要登录会话或 x-review-token"}, status_code=401)


# ── 读 ──────────────────────────────────────────────────────────────────────

def skills_list(request: Request) -> JSONResponse:
    """列表：按分类/标签/关键词/来源/启停筛。**不返回正文**。"""
    return JSONResponse(skills.list_skills(
        category=_qs(request, "category"),
        tag=_qs(request, "tag"),
        q=_qs(request, "q"),
        source=_qs(request, "source"),
        enabled=_qs(request, "enabled", "all") or "all",
        limit=_int(request, "limit", 200, 1, 500),
        offset=_int(request, "offset", 0, 0),
    ))


def skills_detail(request: Request) -> JSONResponse:
    """单条全文（?id=mcode/agent-brief）。面板里打开详情才调这个。"""
    sid = _qs(request, "id")
    if not sid:
        return JSONResponse({"ok": False, "error": "缺少 id"}, status_code=400)
    # 面板浏览不算"命中"，避免人工点击污染命中率统计。
    return JSONResponse(skills.get_skill(sid, record=False))


def skills_stats(request: Request) -> JSONResponse:
    """复盘：分类分布 + 命中 Top + 从未命中。"""
    return JSONResponse(skills.stats(days=_int(request, "days", 30, 1, 365)))


def skills_hits(request: Request) -> JSONResponse:
    """最近命中流水。"""
    return JSONResponse(skills.recent_hits(
        limit=_int(request, "limit", 50, 1, 500),
        skill_id=_qs(request, "skill_id"),
        action=_qs(request, "action"),
    ))


# ── 写 ──────────────────────────────────────────────────────────────────────

async def skills_save(request: Request) -> JSONResponse:
    ok, via = write_auth(request)
    if not ok:
        return _denied()
    try:
        body: dict[str, Any] = await request.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "body 必须是 JSON"}, status_code=400)

    sid = str(body.get("id", "")).strip()
    if not sid:
        return JSONResponse({"ok": False, "error": "缺少 id"}, status_code=400)
    try:
        res = skills.save_skill(
            sid,
            title=str(body.get("title", "")),
            description=str(body.get("description", "")),
            body=str(body.get("body", "")),
            category=str(body.get("category", "")),
            tags=body.get("tags"),
            source=str(body.get("source", "manual")),
            when_to_use=str(body.get("when_to_use", "")),
            when_not=str(body.get("when_not", "")),
            # None = 保留旧值（面板只改正文时不该顺手把优先级重置成 50）
            priority=body.get("priority"),
            pinned=body.get("pinned"),
            enabled=body.get("enabled"),
            note=str(body.get("note", "")),
        )
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
    log.info("skills_save id=%s via=%s", sid, via)
    return JSONResponse(res)


async def skills_delete(request: Request) -> JSONResponse:
    ok, via = write_auth(request)
    if not ok:
        return _denied()
    body = await request.json()
    sid = str(body.get("id", "")).strip()
    if not sid:
        return JSONResponse({"ok": False, "error": "缺少 id"}, status_code=400)
    return JSONResponse(skills.delete_skill(
        sid, purge_body=bool(body.get("purge_body", False))))


async def skills_toggle(request: Request) -> JSONResponse:
    ok, _ = write_auth(request)
    if not ok:
        return _denied()
    body = await request.json()
    sid = str(body.get("id", "")).strip()
    if not sid:
        return JSONResponse({"ok": False, "error": "缺少 id"}, status_code=400)
    return JSONResponse(skills.set_enabled(sid, bool(body.get("enabled", True))))


async def skills_import(request: Request) -> JSONResponse:
    """把本地 ~/.workbuddy/skills 镜像进库（dry_run 可先看清单）。"""
    ok, via = write_auth(request)
    if not ok:
        return _denied()
    try:
        body = await request.json()
    except Exception:
        body = {}
    log.info("skills_import via=%s root=%r", via, body.get("root"))
    return JSONResponse(skills.import_local(
        root=str(body.get("root", "") or ""),
        dry_run=bool(body.get("dry_run", False)),
    ))
