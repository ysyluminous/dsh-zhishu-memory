#!/usr/bin/env python3
"""item_state 防双源校验（2026-11-30）。

影子表 mem.item_state_boundary_guard.owns_states 列出「本表归这些类型管的
状态集」。原表（task_board.col / queue_item.status ...）若出现同名字段值，
就是双源冲突——同一语义在两个地方各说各话，正是 2026-11-30 前要根治的病。

用法：
    python tools/item_state_guard.py            # 只报告
    python tools/item_state_guard.py --json     # 机器可读

配置表 GUARD_MAP：原表.列 → 该列若取值落在影子表对应状态集内即判冲突。
新增被纳管的原表时，在这里加一行即可。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import MEM_DSN  # noqa: E402
import psycopg  # noqa: E402

# 原表状态列 → 映射到哪个 subject_type 的影子表状态集
GUARD_MAP = [
    ("mem.task_board", "col", "board_card", None),   # 看板暂不纳管，仅登记
    ("mem.queue_item", "status", "queue_item", None),
]


def load_owns(conn) -> dict[str, set[str]]:
    """读影子表：subject_type -> 该类型归 item_state 管的状态集。"""
    out: dict[str, set[str]] = {}
    with conn.cursor() as cur:
        cur.execute(
            "select subject_type, owns_states from mem.item_state_boundary_guard"
        )
        for st, states in cur.fetchall():
            out[st] = set(states or [])
    return out


def check(conn) -> dict:
    owns = load_owns(conn)
    conflicts: list[dict] = []
    checked = 0

    for table, col, stype, _ in GUARD_MAP:
        guard_states = owns.get(stype)
        if not guard_states:
            continue  # 该类型尚未纳管
        with conn.cursor() as cur:
            cur.execute(
                f"select {col}, count(*) from {table} "
                f"where {col} = any(%s) group by {col}",
                (list(guard_states),),
            )
            for value, cnt in cur.fetchall():
                checked += 1
                conflicts.append({
                    "table": table, "column": col, "subject_type": stype,
                    "value": value, "count": int(cnt),
                    "problem": f"{table}.{col} 出现本应归 item_state 的状态值「{value}」",
                })

    # item_state 自身约束自检：旁路状态必须有 reason
    with conn.cursor() as cur:
        cur.execute(
            "select subject_type, subject_id, state from mem.item_state "
            "where state in ('triaged_skip','stale') "
            "and (reason is null or length(btrim(reason))=0)"
        )
        missing_reason = cur.fetchall()

    return {
        "ok": not conflicts and not missing_reason,
        "guard_states": {k: sorted(v) for k, v in owns.items()},
        "conflicts": conflicts,
        "missing_reason": [
            {"subject_type": t, "subject_id": i, "state": s}
            for t, i, s in missing_reason
        ],
        "checked_tables": checked,
    }


def main() -> int:
    as_json = "--json" in sys.argv
    with psycopg.connect(MEM_DSN, connect_timeout=8,
                         options="-c statement_timeout=15000") as conn:
        result = check(conn)

    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 1

    print("=== item_state 防双源校验 ===")
    if result["ok"]:
        print("  OK：原表未出现本应归 item_state 的状态值，旁路状态均有 reason。")
    else:
        print("  !! 发现冲突：")
        for c in result["conflicts"]:
            print(f"    - {c['problem']}（{c['count']} 行）")
        for m in result["missing_reason"]:
            print(f"    - 旁路状态缺 reason：{m['subject_type']}/{m['subject_id']} "
                  f"state={m['state']}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
