"""历史事件补录进任务执行日志：mem.collab_event -> mem.task_run_log。

背景（2026-12-02，卡 t-20261202-6ad749）：mem.task_run_log 是 12-02 才建的表，
此前所有协作编排只写 mem.collab_event。为了让面板时间线能一屏看全历史，
需要把「有事件但没有 run_log」的任务各补一行 `import` 记录。

这条卡当初是**现场临时执行**的，脚本没入库，anchor 指向不存在的文件，
导致不可复现（11-28 审计同款问题）。本脚本即那次执行的可复现重建，
并额外支持 `--include-orphans`：把「任务已被删除、但事件还留着」的孤儿
也补录进来，note 标注「任务已删，事件保留待查」，使对账缺口归零。

补录口径（与原导入行逐字段对齐，不是新设计）：
- 一个任务一行，event='import'，ai_id='system-import'，seq=该任务当前 max(seq)+1
- started_at = 该任务首条事件时间；ended_at 留空
- state_before = state_after = 任务当前状态（原导入取导入时刻快照）
  孤儿任务无 collab_task 记录，改取事件推导出的最后状态
- done_items = 除 note/heartbeat 外的全部事件，逐条 `YYYY-MM-DD HH:MM from->to`
  （to 为空时回填 from；from 为空时回填任务归属 ai）
- note = `历史导入：N 条事件 {按首次出现顺序的类型直方图}`

红线：
- 只连本地库：--dsn 必须是 127.0.0.1 / localhost / ::1（或容器内 pg16），
  禁止沿用可能指向 <prod-host> 的 MEM_DSN。
- 只增不改：仅 INSERT，绝不 UPDATE/DELETE 任何既有行。
- 幂等：已有任意 run_log 行的任务整任务跳过，复跑 inserted=0。

用法：
  python tools/import_event_runs.py --dsn postgresql://postgres:***@127.0.0.1:41023/mem
      # 干跑：只报将补录哪些任务，不写库（默认）
  python tools/import_event_runs.py --dsn ... --apply
      # 实写：单事务，逐行插入后立即对账
  python tools/import_event_runs.py --dsn ... --apply --include-orphans
      # 连孤儿任务（已删除但事件残留）一起补，note 会标注「任务已删」

判据（怎么算完）：
  1) 对账归零：有事件的任务集合 - 有 run_log 的任务集合（含孤儿）= 0；
  2) 复跑 --apply，inserted=0（幂等）；
  3) 抽样 mem.run_log_stream(task_id) 能看到 import 行且 done_items 非空。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import psycopg

REPO = Path(__file__).resolve().parents[1]
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
SYSTEM_AI = "system-import"
# 这两类事件不进 done_items：note 是备注，heartbeat 是心跳，都不算「动作」
SKIP_TYPES = {"note", "heartbeat"}

SQL_TASKS = """
select e.task_id,
       count(*) as ev_count,
       min(e.ts) as first_ts,
       (select t.state from mem.collab_task t
         where t.id = e.task_id and t.user_id = e.user_id limit 1) as task_state,
       (select t.ai_id from mem.collab_task t
         where t.id = e.task_id and t.user_id = e.user_id limit 1) as task_ai
  from mem.collab_event e
 where e.user_id = %s and e.task_id <> ''
   and not exists (select 1 from mem.task_run_log r
                    where r.user_id = e.user_id and r.task_id = e.task_id)
 group by e.task_id, e.user_id
 order by min(e.ts)
"""

SQL_EVENTS = """
select type, from_ai, to_ai, ts
  from mem.collab_event
 where user_id = %s and task_id = %s
 order by ts, id
"""

SQL_INSERT = """
insert into mem.task_run_log
  (user_id, task_id, run_id, seq, ai_id, model, vendor, tool, via, event,
   state_before, state_after, done_items, undone_items,
   acceptance_result, anchor, note, started_at, ended_at)
values (%s, %s, '', 
        (select coalesce(max(seq), 0) + 1 from mem.task_run_log
          where user_id = %s and task_id = %s),
        %s, '', '', '', '', 'import',
        %s, %s, %s::jsonb, '[]'::jsonb, '{}'::jsonb, '', %s, %s, null)
"""


def _check_local_dsn(dsn: str) -> None:
    host = (urlsplit(dsn).hostname or "").lower()
    in_container = os.environ.get("IMPORT_IN_CONTAINER") == "1"
    if host not in LOCAL_HOSTS and not (in_container and host == "pg16"):
        raise SystemExit(
            f"拒绝连接：DSN 主机 {host!r} 不是本机。--dsn 必须显式指向本地库"
            f"（127.0.0.1:41023 / 容器内 pg16），禁止沿用可能指向远程的 MEM_DSN。")


def _done_items(events: list[dict], fallback_ai: str) -> list[str]:
    """除 note/heartbeat 外的事件转 `时间 from->to`，顺序与事件时间一致。"""
    out = []
    for ev in events:
        if ev["type"] in SKIP_TYPES:
            continue
        frm = (ev["from_ai"] or "").strip() or fallback_ai
        to = (ev["to_ai"] or "").strip() or frm
        stamp = ev["ts"].strftime("%Y-%m-%d %H:%M")
        out.append(f"{stamp} {frm or '-'}->{to or '-'}")
    return out


def _derive_state(events: list[dict]) -> str:
    """孤儿任务用：由最后一条状态类事件推状态（无 collab_task 可读时兜底）。"""
    mapping = {"dispatch": "dispatched", "claim": "claimed", "reassign": "dispatched",
               "escalate": "escalated", "timeout": "failed", "handoff": "failed"}
    for ev in reversed(events):
        st = mapping.get(ev["type"])
        if st:
            return st
    return "pending"


def main() -> int:
    ap = argparse.ArgumentParser(description="把 collab_event 补录进 task_run_log")
    ap.add_argument("--dsn", required=True, help="本地库 DSN（必须 127.0.0.1/localhost/::1）")
    ap.add_argument("--user", default="owner", help="租户 user_id，默认 owner")
    ap.add_argument("--apply", action="store_true", help="实写；缺省为干跑")
    ap.add_argument("--include-orphans", action="store_true",
                    help="连「任务已删、事件残留」的孤儿一起补录，note 标注任务已删")
    args = ap.parse_args()

    _check_local_dsn(args.dsn)
    uid = args.user

    with psycopg.connect(args.dsn) as conn:
        cur = conn.cursor()
        cur.execute(SQL_TASKS, (uid,))
        rows = cur.fetchall()

        plan, skipped_orphans = [], 0
        for task_id, ev_count, first_ts, task_state, task_ai in rows:
            orphan = task_state is None
            if orphan and not args.include_orphans:
                skipped_orphans += 1
                continue
            cur.execute(SQL_EVENTS, (uid, task_id))
            events = [{"type": r[0], "from_ai": r[1], "to_ai": r[2], "ts": r[3]}
                      for r in cur.fetchall()]
            ai = (task_ai or "").strip()
            state = task_state or _derive_state(events)
            hist = dict(Counter(e["type"] for e in events))
            note = f"历史导入：{ev_count} 条事件 " + json.dumps(hist, ensure_ascii=False)
            if orphan:
                note += "｜任务已删（collab_task 无此记录），事件保留待查"
            plan.append({
                "task_id": task_id, "events": events, "state": state, "ai": ai,
                "note": note, "started_at": first_ts,
                "done_items": _done_items(events, ai), "orphan": orphan,
            })

        if not plan:
            print(f"没有需要补录的任务。跳过孤儿 {skipped_orphans} 个。")
            return 0

        print(f"待补录 {len(plan)} 个任务（其中孤儿 {sum(1 for p in plan if p['orphan'])} 个），"
              f"跳过孤儿 {skipped_orphans} 个")
        for p in plan[:10]:
            flag = " [孤儿·任务已删]" if p["orphan"] else ""
            print(f"  {p['task_id']} state={p['state']} events={len(p['events'])} "
                  f"done={len(p['done_items'])}{flag}")
        if len(plan) > 10:
            print(f"  … 其余 {len(plan) - 10} 个省略")

        if not args.apply:
            print("\n干跑结束，未写库。加 --apply 实写。")
            return 0

        # 单事务：要么全进，要么全不进
        with conn.transaction():
            for p in plan:
                cur.execute(SQL_INSERT, (
                    uid, p["task_id"], uid, p["task_id"],
                    SYSTEM_AI, p["state"], p["state"],
                    json.dumps(p["done_items"], ensure_ascii=False),
                    p["note"], p["started_at"],
                ))
        print(f"\n已写入 {len(plan)} 行 import 记录。")

        # 落库后立即对账：还差哪些任务
        cur.execute("""
            select count(distinct e.task_id)
              from mem.collab_event e
             where e.user_id = %s and e.task_id <> ''
               and not exists (select 1 from mem.task_run_log r
                                where r.user_id = e.user_id and r.task_id = e.task_id)
        """, (uid,))
        remaining = cur.fetchone()[0]
        cur.execute("""
            select (select count(*) from mem.task_run_log where user_id = %s),
                   (select count(distinct task_id) from mem.task_run_log
                     where user_id = %s and task_id <> '')
        """, (uid, uid))
        total, tasks = cur.fetchone()
        print(f"对账：run_log {total} 行 / {tasks} 个任务；"
              f"仍有事件无日志的任务 {remaining} 个"
              f"{'（全部是未加 --include-orphans 时跳过的孤儿）' if remaining else ''}")
    return 0 if remaining == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
