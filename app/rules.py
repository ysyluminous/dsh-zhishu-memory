"""规则 / 经验权重层（零 DDL，JSONL）。

2026-11-19 用户定：AI 在检索、编码、回写过程中要能自己把「铁律」提权、沉淀、触发；
人工只给方向。规则不能埋在和普通文档同一个 pending 堆里。

记录是 append-only 事件，读时按 path 折叠；同一个 path 后写覆盖前写。
字段：path/uid/kind/title/summary/priority/pinned/project/topics/approved/source/anchor/by/ts。
"""
from __future__ import annotations

import json
import os
import pathlib
import threading
from datetime import datetime, timezone
from typing import Any

from .config import DATA_DIR
from . import jsonl as _jsonl

_ROOT = pathlib.Path(__file__).resolve().parents[1]
_PATH = pathlib.Path(os.getenv("MEM_RULES_PATH") or (DATA_DIR / "audit" / "rules.jsonl"))
_LOCK = threading.Lock()
# 2026-12-09（P0-C L1）：读文件时不再硬截断 200——按优先级排序后 limit（默认 1000），
# 由渲染层控量（gate_fast 的字符预算 + _gate_rule_items 的名额）。
# 语义不变：approved / deleted / superseded 判定照旧，只是可见上限提到 1000。
MAX_RULES = 1000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _append(rec: dict[str, Any]) -> None:
    try:
        _PATH.parent.mkdir(parents=True, exist_ok=True)
        with _LOCK:
            with _PATH.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass  # 权重层写失败不能拖垮 remember/gate


# 2026-12-07（老大定 B）：同一请求内只读一次 rules.jsonl。
# 容器读 bind mount 单次 1.14MB 要 200-800ms，gate 里 _fold() 跑 1-2 次。
_REQ: dict[str, Any] = {}


def begin_request() -> None:
    """gate 入口调用：丢掉上一请求的折叠结果。"""
    _REQ.clear()


def _fold() -> dict[str, dict[str, Any]]:
    cached = _REQ.get("fold")
    if cached is not None:
        return cached
    if not _PATH.exists():
        return {}
    state: dict[str, dict[str, Any]] = {}
    try:
        lines = _jsonl.lines(_PATH)
    except Exception:
        return {}
    for line in lines:
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except Exception:
            continue
        path = str(rec.get("path") or "")
        if not path:
            continue
        if rec.get("deleted"):
            state.pop(path, None)
            continue
        state[path] = rec
    _REQ["fold"] = state
    return state


def _norm_priority(value: Any) -> int:
    try:
        return max(1, min(100, int(value)))
    except (TypeError, ValueError):
        return 50


def _norm_topics(value: Any) -> list[str]:
    if isinstance(value, list):
        raw = value
    else:
        raw = str(value or "").replace("，", ",").split(",")
    return [str(t).strip() for t in raw if str(t).strip()][:12]


def set_rule(path: str, *, uid: str, kind: str = "rule", title: str = "",
             summary: str = "", priority: Any = 50, pinned: Any = False,
             project: str = "", topics: Any = None, approved: bool = False,
             source: str = "", anchor: str = "", by: str = "ai",
             mandatory: Any = None) -> dict[str, Any]:
    """写入/覆盖一条规则或提权记录；同一 path 后写生效。

    2026-11-26 新增 mandatory（强制规则）：用户原话「规则那个排序应该添加一个字段
    强制规则，不算个数，不会被淹没掉」。语义是——mandatory=True 的规则在 gate 注入时
    **独立占席、不占 _GATE_RULE_MAX 名额**，也不会被后来新增的 pinned 规则按时间挤下去。
    与 pinned 的区别：pinned 只是「优先级排序时靠前」，规则一多照样被截断；
    mandatory 是「无论如何都要出现」，用于 RSI 飞轮/做事顺序/前置体检这类元规则。
    mandatory=None 表示不覆盖已有值（兼容老记录/老调用）。
    """
    existing = _fold().get(path) or {}
    rec = {
        **existing,
        "ts": _now(),
        "path": path,
        "uid": uid,
        "kind": kind or "rule",
        "title": title or existing.get("title") or "",
        "summary": summary or existing.get("summary") or "",
        "priority": _norm_priority(priority),
        "pinned": bool(pinned),
        "mandatory": (bool(mandatory) if mandatory is not None
                      else bool(existing.get("mandatory"))),
        "project": (project or "").strip(),
        "topics": _norm_topics(topics if topics is not None else existing.get("topics")),
        "approved": bool(approved),
        "source": source or existing.get("source") or "",
        "anchor": anchor or existing.get("anchor") or "",
        "by": by,
        "deleted": False,
    }
    _append(rec)
    return rec


def get(path: str) -> dict[str, Any] | None:
    return _fold().get(path)


def approve(old_path: str, new_path: str) -> dict[str, Any] | None:
    """review pass：pending 路径换成正式路径，规则层跟着搬家。"""
    rec = get(old_path)
    if not rec:
        return None
    moved = set_rule(
        new_path, uid=rec.get("uid") or "", kind=rec.get("kind") or "rule",
        title=rec.get("title") or "", summary=rec.get("summary") or "",
        priority=rec.get("priority") or 100, pinned=rec.get("pinned", True),
        mandatory=rec.get("mandatory"),
        project=rec.get("project") or "", topics=rec.get("topics") or [],
        approved=True, source=rec.get("source") or "", anchor=rec.get("anchor") or "",
        by="review",
    )
    _append({"ts": _now(), "path": old_path, "deleted": True, "by": "review"})
    return moved


def remove(path: str) -> None:
    _append({"ts": _now(), "path": path, "deleted": True, "by": "review"})


def update(path: str, **fields: Any) -> dict[str, Any] | None:
    rec = get(path)
    if not rec:
        return None
    allowed = {k: v for k, v in fields.items()
               if k in {"priority", "pinned", "project", "topics", "approved",
                        "title", "summary", "source", "anchor", "mandatory"}}
    return set_rule(path, uid=rec.get("uid") or "", kind=rec.get("kind") or "rule",
                    title=rec.get("title") or "", summary=rec.get("summary") or "",
                    priority=allowed.get("priority", rec.get("priority")),
                    pinned=allowed.get("pinned", rec.get("pinned")),
                    mandatory=allowed.get("mandatory", rec.get("mandatory")),
                    project=allowed.get("project", rec.get("project") or ""),
                    topics=allowed.get("topics", rec.get("topics") or []),
                    approved=allowed.get("approved", rec.get("approved")),
                    source=allowed.get("source", rec.get("source") or ""),
                    anchor=allowed.get("anchor", rec.get("anchor") or ""),
                    by="ai")


def voided_ids() -> set[str]:
    """当前被软作废（supersede 登记且未被 recover）的 doc path 集合。

    B1（t-20261207-2d7a0f，2026-12-07）：规则层此前只认 approved/uid，不看 supersede，
    于是 content_void 之后规则列表/gate 照旧注入旧规则——软作废等于没生效。
    这里与 app/visibility.py 用同一事实源（supersede.jsonl，revive-aware）：
      · 用 JSONL 而不是 mem.supersede，是因为前者是唯一事实源、且已处理 recover（revive）；
        后者只是投影，投影滞后时不能反过来把已 recover 的规则继续藏住；
      · 一次读成 set，active() 循环里只做 in 判断，不在每条记录上查文件/查库。
    读失败返回空集：规则层不能因为读不到作废登记就整个崩掉。
    """
    try:
        from . import supersede as _supersede
        return set(_supersede.superseded_ids())
    except Exception:
        return set()


def active(uid: str = "", include_voided: bool = False,
           limit: int = MAX_RULES) -> list[dict[str, Any]]:
    """已批准、未删除、未被软作废的规则/提权记录；按 mandatory > pinned > priority > 更新时间。

    include_voided=True 只在 search(include_history=true) 里用：显式要看历史时，
    被软作废的规则也要能查到（默认 None/False 仍然隐藏）。

    2026-12-09（P0-C L1）：limit 默认 1000（原来是读文件时硬截 200）。
    「谁可见」由本层按优先级排序后截断，渲染层（gate_fast 字符预算 /
    _gate_rule_items 名额）再控量；approved / deleted / voided 判定语义不变。
    """
    voided = set() if include_voided else voided_ids()
    rows = []
    for rec in _fold().values():
        if not rec.get("approved"):
            continue
        if uid and rec.get("uid") != uid:
            continue
        if rec.get("path") in voided:
            continue
        rows.append(rec)
    rows.sort(key=lambda r: (bool(r.get("mandatory")), bool(r.get("pinned")),
                             int(r.get("priority") or 0),
                             str(r.get("ts") or "")), reverse=True)
    return rows[: max(0, int(limit))]


def stats(uid: str = "") -> dict[str, Any]:
    rows = active(uid)
    return {
        "total": len(rows),
        "pinned": sum(1 for r in rows if r.get("pinned")),
        "rules": sum(1 for r in rows if r.get("kind") == "rule"),
        "path": str(_PATH),
    }
