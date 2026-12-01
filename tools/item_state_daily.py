#!/usr/bin/env python3
"""item_state 每日待处理计数 + 逾期升级（2026-11-30）。

用户的两个担忧落地为可度量：
  「联查麻烦」→ 本脚本出「待处理全集」，一条 SQL 出数，不用手拼 coalesce。
  「忘记标注」 → 停留超时限自动升 attention，把「看不见」变「可度量」。

口径：
  - 活跃状态 = 部分索引里的 new/extracted/queued/draft（各类型集见 item_state_active_idx）。
  - 停留超时限：conv 默认 7 天、doc 默认 14 天、prompt 默认 3 天（可 env 覆盖）。
  - 逾期只**标记**：在 reason 里追加 `[overdue N天]`，并把 changed_by 打上
    'overdue-watch'，**不自动改 state**——状态推进仍由业务侧/人工决定，
    本脚本只负责「让它浮上来」，越权改状态会破坏状态机单向性。

用法：
    python tools/item_state_daily.py            # 报告 + 标记逾期
    python tools/item_state_daily.py --json     # 机器可读
    python tools/item_state_daily.py --dry-run  # 只报告，不写库
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import MEM_DSN  # noqa: E402
import psycopg  # noqa: E402

# 各类型停留超时限（天），可被环境变量 ITEM_STATE_SLA_<TYPE> 覆盖
_DEFAULT_SLA = {"conv": 7, "doc": 14, "prompt": 3}
_ACTIVE = ("new", "extracted", "queued", "draft")


def sla_for(subject_type: str) -> int:
    env = os.environ.get(f"ITEM_STATE_SLA_{subject_type.upper()}")
    if env and env.isdigit():
        return int(env)
    return _DEFAULT_SLA.get(subject_type, 7)


def collect(conn) -> dict:
    """一次查询出待处理全集 + 逾期行（回填后无需 coalesce，直接查活跃行）。"""
    rows: list[tuple] = []
    with conn.cursor() as cur:
        cur.execute(
            """select subject_type, subject_id, state, changed_at, changed_by
                 from mem.item_state
                where state = any(%s)
                order by subject_type, changed_at""",
            (list(_ACTIVE),),
        )
        rows = cur.fetchall()

    # 用 DB 的 now() 保证与 changed_at 同一时间基准
    with conn.cursor() as cur:
        cur.execute("select now()")
        db_now = cur.fetchone()[0]

    pending: dict[str, dict[str, int]] = {}
    overdue: list[dict] = []
    for stype, sid, state, changed_at, changed_by in rows:
        pending.setdefault(stype, {})
        pending[stype][state] = pending[stype].get(state, 0) + 1
        sla = sla_for(stype)
        days = (db_now - changed_at).days
        if days >= sla:
            overdue.append({
                "subject_type": stype, "subject_id": sid, "state": state,
                "days": days, "sla": sla,
                "changed_by": changed_by,
            })
    return {
        "as_of": db_now.isoformat(),
        "pending": pending,
        "pending_total": sum(sum(v.values()) for v in pending.values()),
        "overdue": overdue,
        "overdue_total": len(overdue),
    }


def mark_overdue(conn, result: dict, dry_run: bool) -> int:
    """把逾期行 reason 打上 [overdue N天]，changed_by 标 overdue-watch。

    单条 SQL 批量更新（不用逐行往返）：8000+ 行逐行 select+update 会超时。
    幂等：reason 已含 '[overdue' 标记的行跳过（NOT LIKE），重复跑不叠加。
    只标记不推进状态——状态推进仍归业务侧/人工，本脚本只让它浮上来。
    """
    # 用 SQL 内联算停留天数，与 collect() 同一口径：now() - changed_at 的天数 >= SLA
    sla_case = " ".join(
        f"when '{t}' then {s}" for t, s in _DEFAULT_SLA.items()
    )
    days_expr = "extract(epoch from (now() - changed_at)) / 86400.0"
    if dry_run:
        with conn.cursor() as cur:
            cur.execute(f"""
                select count(*) from mem.item_state
                 where state = any(%s)
                   and reason not like '%%[overdue%%'
                   and {days_expr} >= (case subject_type {sla_case} else 7 end)
            """, (list(_ACTIVE),))
            return int(cur.fetchone()[0])

    with conn.cursor() as cur:
        cur.execute(f"""
            with due as (
              select subject_type, subject_id,
                     ({days_expr})::int AS days
                from mem.item_state
               where state = any(%s)
                 and reason not like '%%[overdue%%'
                 and {days_expr} >= (case subject_type {sla_case} else 7 end)
            )
            update mem.item_state s
               set reason = coalesce(nullif(btrim(s.reason),''),'') ||
                            case when coalesce(nullif(btrim(s.reason),''),'') = ''
                                 then '' else ' ' end ||
                            '[overdue ' || d.days || 'd]',
                   changed_by = 'overdue-watch'
              from due d
             where s.subject_type = d.subject_type
               and s.subject_id = d.subject_id
        """, (list(_ACTIVE),))
        marked = cur.rowcount
    conn.commit()
    return marked


def main() -> int:
    as_json = "--json" in sys.argv
    dry_run = "--dry-run" in sys.argv
    with psycopg.connect(MEM_DSN, connect_timeout=8,
                         options="-c statement_timeout=15000") as conn:
        result = collect(conn)
        marked = mark_overdue(conn, result, dry_run)

    result["marked_overdue"] = marked
    result["dry_run"] = dry_run

    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    print("=== item_state 每日待处理 ===")
    print(f"  基准时点: {result['as_of']}")
    print(f"  待处理合计: {result['pending_total']}")
    for stype, states in sorted(result["pending"].items()):
        detail = " ".join(f"{k}={v}" for k, v in sorted(states.items()))
        print(f"    {stype:10s} {detail}")
    print(f"  逾期(已标记): {result['overdue_total']}"
          + ("（dry-run，未写库）" if dry_run else ""))
    if result["overdue"]:
        # 按类型聚合逾期，避免刷屏
        by_type: dict[str, int] = {}
        for o in result["overdue"]:
            by_type[o["subject_type"]] = by_type.get(o["subject_type"], 0) + 1
        for t, n in sorted(by_type.items()):
            print(f"    {t:10s} 逾期 {n} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
