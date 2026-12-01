"""会话状态机（2026-11-20）：让「已归类 / 已合并 / 已复盘」可查。

## 为什么单独做这一层

上一轮（P3）先入为主地以为「78% 孤儿」是聚类不行，实测推翻：718 次判定里
`orphan/event` 有 560 条，而**非 event 的孤儿只有 1 条**。会话流水（event）
进孤儿池是 2026-11-18 就定下的设计——它们本来就不该各自建一个事项，否则工作台
当天会被几百个 `session-xxx` 淹掉。

但用户要的是「所有会话都应有状态机：已归类、已合并、已复盘」。所以正确的对象
是**会话（conversation）**，不是事项：

  - 事项（issue）回答「这件事」，跨会话聚合；
  - 会话（conversation）回答「哪次聊的」，有自己的生命周期。

两者正交：一次会话可以产出 3 条 decision 挂到 2 个事项；同一事项也可能横跨 20 次会话。

## 状态

单向推进，可显式回退一级，不允许跳级：

    unclassified → classified → reviewed → merged
      没沉淀        挂了事项       复盘过      合并进主线

- `classified`：该会话产出的至少一条结论（decision/rule/postmortem）已挂到事项。
- `reviewed`：存在审核通过记录。系统不能自封，只能由 review 流程或人工置位——
  自动归类最多推到 `classified`，这是红线。
- `merged`：结论已并入其他会话/事项主线，本会话不再单独出现在默认检索里。

> 「有没有摘要」**不是状态**，是属性（`has_summary`）。2026-11-20 首版把
> summarized 也塞进状态链，结果是 3306 个有标题的会话「看起来都推进了」，
> 而真正沉淀了结论的只有 9 个——把属性当状态会让进度条彻底失真。

## 存储

`data/sessions/state.jsonl`，append-only，折叠取最后一条（与 issues / core /
supersede 同一套零 DDL 做法）。状态变更留痕谁改的、为什么，便于事后复盘。
"""
from __future__ import annotations

import json
import os
import pathlib
import time
from datetime import datetime, timezone
from typing import Any

import psycopg

from .config import DATA_DIR, MEM_DSN

_DIR = pathlib.Path(os.environ.get("MEM_SESSIONS_DIR", str(DATA_DIR / "sessions")))
_STATE = _DIR / "state.jsonl"

STATES = ("unclassified", "classified", "reviewed", "merged")
_ORDER = {name: i for i, name in enumerate(STATES)}
_ORDER["summarized"] = _ORDER["classified"]   # 兼容首版已落盘的状态名
# 自动归类允许推进到的最高状态：reviewed 之后必须人工/审核流程确认。
_AUTO_CEILING = "classified"

# 旧会话状态机（文件）↔ 新通用台账 item_state（DB）的映射。
# 2026-11-30：item_state 上线后，会话状态以 DB 为准（可查、可 SQL 过滤、不丢）。
# 旧链 unclassified→classified→reviewed→merged 语义上是「素材处理生命周期」，
# 映射到新链 new→extracted→queued→done→merged：
#   unclassified（没沉淀） → new（待处理）
#   classified（挂了事项/结论已沉淀）→ extracted（已总结）
#   reviewed（审核通过）   → queued（已入队待办）
#   merged（并入主线）     → merged
# 文件写保留作为零 DDL 回退，DB 才是权威源。
_LEGACY_TO_ITEM = {
    "unclassified": "new",
    "summarized":   "extracted",
    "classified":   "extracted",
    "reviewed":     "queued",
    "merged":       "merged",
}


def _write_item_state(conv_id: str, legacy_state: str, reason: str, by: str) -> None:
    """把会话状态写入 mem.item_state（DB 权威源）。

    失败只告警不抛错：文件层仍是回退，DB 不可用时不该阻断状态机。
    """
    import psycopg

    from .config import MEM_DSN

    new_state = _LEGACY_TO_ITEM.get(legacy_state)
    if not new_state:
        return
    try:
        with psycopg.connect(MEM_DSN, connect_timeout=5,
                             options="-c statement_timeout=8000") as conn:
            conn.execute(
                """insert into mem.item_state
                     (subject_type, subject_id, state, reason, changed_by)
                   values ('conv', %s, %s, %s, %s)
                   on conflict (subject_type, subject_id) do update
                     set state = excluded.state,
                         reason = excluded.reason,
                         changed_by = excluded.changed_by,
                         changed_at = now()""",
                (conv_id, new_state, (reason or "")[:200], by or "auto"),
            )
    except Exception as exc:  # noqa: BLE001 —— DB 不可用不能阻断状态机
        print(f"[sessions] item_state 写入失败（回退文件层）: {exc}", flush=True)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _append(rec: dict[str, Any]) -> None:
    _STATE.parent.mkdir(parents=True, exist_ok=True)
    with _STATE.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _read() -> list[dict[str, Any]]:
    if not _STATE.exists():
        return []
    out = []
    for line in _STATE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


def load_states() -> dict[str, dict[str, Any]]:
    """折叠成当前状态；后写覆盖先写。"""
    state: dict[str, dict[str, Any]] = {}
    for rec in _read():
        cid = rec.get("conv_id")
        if cid:
            state[cid] = {**state.get(cid, {}), **rec}
    return state


def state_of(conv_id: str) -> str:
    return (load_states().get(conv_id) or {}).get("state") or "unclassified"


def set_state(conv_id: str, state: str, reason: str = "", by: str = "auto") -> dict[str, Any]:
    """推进/回退一个会话的状态。跳级与非法状态一律拒绝。"""
    if state not in _ORDER:
        return {"ok": False, "error": f"unknown state: {state}"}
    current = state_of(conv_id)
    if _ORDER[state] > _ORDER[current] + 1:
        return {"ok": False, "error": f"不能从 {current} 跳到 {state}（最多前进一步）"}
    if by == "auto" and _ORDER[state] > _ORDER[_AUTO_CEILING]:
        return {"ok": False, "error": f"自动归类最多推到 {_AUTO_CEILING}，{state} 需人工确认"}
    rec = {"ts": _now(), "conv_id": conv_id, "state": state,
           "from": current, "reason": (reason or "")[:200], "by": by}
    _append(rec)
    # 2026-11-30：DB 为权威源（item_state.conv），文件层保留作回退。
    _write_item_state(conv_id, state, reason, by)
    return {"ok": True, **rec}


def _conn():
    return psycopg.connect(MEM_DSN, connect_timeout=5, options="-c statement_timeout=8000")


def _fetch(sql: str, params: dict | None = None) -> list[tuple]:
    with _conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params or {})
            return cur.fetchall()


def scan_evidence(user_id: str = "owner", limit: int = 4000) -> dict[str, dict[str, Any]]:
    """为每个会话收集「能不能推进」的证据。只读库，不写库。

    证据三项：
      has_link     —— 会话产出的结论是否已挂到事项（links.jsonl 里 item 的 entity 命中）
      has_summary  —— 会话自身有没有标题/摘要
      has_review   —— 有没有审核通过的 review 文档
    """
    from . import issues as _issues

    linked = {(r.get("entity_id") or "") for r in _issues.folded_links()
              if (r.get("status") or "active") == "active"}

    rows = _fetch(
        """select id, coalesce(title,''), coalesce(snippet,''), message_count, updated_at,
                  coalesce(project,'')
             from mem.conv
            where user_id = %(uid)s
            order by updated_at desc nulls last
            limit %(lim)s""",
        {"uid": user_id, "lim": int(limit)},
    )
    out: dict[str, dict[str, Any]] = {}
    for cid, title, snippet, msgs, updated, project in rows:
        out[cid] = {
            "conv_id": cid,
            "title": title,
            "snippet": snippet,
            "message_count": int(msgs or 0),
            "updated_at": updated.isoformat() if updated else None,
            "project": project,
            "has_summary": bool((title or "").strip() or (snippet or "").strip()),
            "has_link": False,
            "has_review": False,
        }

    # 会话产出的文档：event 文档的 title 前缀是 `session-<uuid前段>`，
    # 其余文档（decision 等）靠 links 判断是否已挂事项。
    doc_rows = _fetch(
        """select path, kind, coalesce(title,''), coalesce(body,'')
             from mem.doc
            where user_id = %(uid)s
              and path not like '%%/rejected/%%'
            order by updated_at desc nulls last
            limit %(lim)s""",
        {"uid": user_id, "lim": int(limit) * 2},
    )
    # 建「会话短前缀 → 完整 conv id」索引，供 event 标题反查。
    prefix_index: dict[str, str] = {}
    for cid in out:
        short = cid.split(":", 1)[-1]
        prefix_index[short[:24]] = cid

    for path, kind, title, body in doc_rows:
        hit_conv = None
        if (kind or "") == "event":
            head = (title or "").strip()
            if head.startswith("session-"):
                hit_conv = prefix_index.get(head[:24])
        if hit_conv and path in linked:
            out[hit_conv]["has_link"] = True
        if (kind or "") == "review" and path in linked:
            for cid in out:
                out[cid]["has_review"] = True
    return out


def auto_classify(user_id: str = "owner", dry_run: bool = False) -> dict[str, Any]:
    """按证据推进会话状态；只推到 _AUTO_CEILING（classified）。

    同时把从未记录过的会话初始化成 unclassified——否则 stats 的分母只有「推进过
    的那几个」，advanced_rate 永远是 1.0，进度条彻底失真（2026-11-20 首测：
    9 个 tracked 显示 100%，其实 3390 个会话根本没进状态机）。
    """
    evidence = scan_evidence(user_id)
    known = load_states()
    initialized = 0
    if not dry_run:
        for cid in evidence:
            if cid in known:
                continue
            _append({"ts": _now(), "conv_id": cid, "state": "unclassified",
                     "from": "", "reason": "初始化：进入状态机", "by": "auto"})
            initialized += 1

    moved: list[dict[str, Any]] = []
    for cid, ev in evidence.items():
        if not ev["has_link"]:
            continue
        current = state_of(cid)
        if _ORDER["classified"] <= _ORDER[current]:
            continue
        if dry_run:
            moved.append({"conv_id": cid, "from": current, "to": "classified",
                          "reason": "会话产出的结论已挂到事项", "dry_run": True})
            continue
        res = set_state(cid, "classified", "会话产出的结论已挂到事项", by="auto")
        if res.get("ok"):
            moved.append({"conv_id": cid, "from": current, "to": "classified",
                          "reason": "会话产出的结论已挂到事项"})
    return {"ok": True, "scanned": len(evidence), "initialized": initialized,
            "moved": len(moved), "changes": moved[:50]}


def stats() -> dict[str, Any]:
    states = load_states()
    counts = {name: 0 for name in STATES}
    for rec in states.values():
        counts[rec.get("state") or "unclassified"] = \
            counts.get(rec.get("state") or "unclassified", 0) + 1
    total = len(states)
    return {
        "tracked": total,
        "counts": counts,
        "advanced_rate": round(
            (total - counts.get("unclassified", 0)) / total, 4) if total else None,
    }


def list_sessions(state: str = "", limit: int = 50) -> dict[str, Any]:
    states = load_states()
    items = [v for v in states.values() if not state or v.get("state") == state]
    items.sort(key=lambda r: r.get("ts") or "", reverse=True)
    return {"ok": True, "state": state, "count": len(items), "items": items[:limit]}
