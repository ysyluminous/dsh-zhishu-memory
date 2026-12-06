#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Agentic 管线执行器：消费 mem.agent_job（pending → planner/executor/guard）。

    python tools/agent_job_runner.py --once --limit 5
    python tools/agent_job_runner.py --once --dry-run --limit 1   # 只出 plan，不写回
    python tools/agent_job_runner.py --loop --interval-sec 300

事件驱动管线的主消费入口；nightly_runner 在 event/fallback 模式下也会调用它。
每条 job 的结果写 mem.collab_event(type='note', task_id='agent-pipeline')，可审计。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import agent_pipeline as ap  # noqa: E402
from app.config import MEM_DSN  # noqa: E402


def event(payload: dict) -> None:
    try:
        with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
            with c.cursor() as cur:
                cur.execute(
                    """insert into mem.collab_event (user_id,type,from_ai,task_id,payload)
                       values ('owner','note','agent-pipeline','agent-pipeline',%s)""",
                    (json.dumps(payload, ensure_ascii=False),),
                )
            c.commit()
    except Exception:
        pass


def run_once(limit: int, user: str, dry_run: bool = False) -> dict:
    jobs = ap.claim_jobs(user, limit)
    results = []
    for job in jobs:
        r = ap.run_job(job["id"], dry_run=dry_run)
        results.append({"id": job["id"], "source": f"{job['source_type']}:{job['source_id']}",
                        "state": r.get("state"), "ok": r.get("ok"),
                        "reason": r.get("reason") or r.get("error") or ""})
        event({"job": job["id"], "source": f"{job['source_type']}:{job['source_id']}",
               "result": r})
    summary = {"claimed": len(jobs), "results": results, "stats": ap.stats(user)}
    event({"round": "agent_pipeline", **summary})
    return summary


def main() -> int:
    ap_parser = argparse.ArgumentParser()
    ap_parser.add_argument("--once", action="store_true")
    ap_parser.add_argument("--loop", action="store_true")
    ap_parser.add_argument("--interval-sec", type=int, default=300)
    ap_parser.add_argument("--limit", type=int, default=5)
    ap_parser.add_argument("--user", default="owner")
    ap_parser.add_argument("--dry-run", action="store_true")
    args = ap_parser.parse_args()

    if not (args.once or args.loop):
        print("需要 --once 或 --loop")
        return 2
    if args.once:
        print(json.dumps(run_once(args.limit, args.user, args.dry_run), ensure_ascii=False))
        return 0
    while True:
        try:
            run_once(args.limit, args.user, args.dry_run)
        except Exception as exc:  # noqa: BLE001
            event({"round": "agent_pipeline", "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
        time.sleep(max(10, args.interval_sec))


if __name__ == "__main__":
    sys.exit(main())
