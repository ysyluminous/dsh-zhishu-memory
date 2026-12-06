#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自我做任务引擎（Agentic 自维护记忆管线的事件驱动循环）。

    python tools/agent_loop.py --once                 # 一跳：采集 → 执行 → 台账
    python tools/agent_loop.py --loop --interval-sec 600   # 常驻（定时任务用 --once）

设计：把「新内容进来 → 自主处理」做成无人值守的一跳，无需人盯。
  ① 采集：sync_sessions（Pi/Paseo 新会话 → mem.conv）→ queue_ingest（新会话 → queue_item → agent_job）
          （WorkBuddy md 语料由并行任务 ingest_workbuddy 维护，本循环不重复）
  ② 执行：agent_job_runner（claim pending → planner/executor/guard）
  ③ 台账：data/pipeline/agent_loop.jsonl + mem.collab_event（可审计、可复盘）
  ④ 自愈：job 失败按 attempts 重试；低置信进 review 不阻塞；预算超限转 pending 不丢。
预算/频率：pipeline_config（merge_window_sec / daily_token_budget / max_attempts）。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import agent_pipeline as ap  # noqa: E402
from app import pipeline_config as pc  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
LOG_PATH = Path(ap.DATA_DIR) / "pipeline" / "agent_loop.jsonl"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _log(rec: dict) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _run(cmd: list[str]) -> dict:
    try:
        p = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=1200)
        return {"cmd": cmd[-1], "code": p.returncode, "tail": (p.stdout or "").strip()[-400:]}
    except subprocess.TimeoutExpired:
        return {"cmd": cmd[-1], "code": -1, "tail": "timeout"}


def tick(limit: int, user: str, ingest: bool = True, run: bool = True) -> dict:
    rec = {"ts": _now(), "mode": "agent_loop"}
    # ① 采集
    if ingest:
        rec["sync_sessions"] = _run([sys.executable, str(ROOT / "tools" / "sync_sessions.py"), "--source", "all"])
        rec["queue_ingest"] = _run([sys.executable, str(ROOT / "tools" / "queue_ingest.py"),
                                    "--days", "7", "--cms-limit", "0", "--user", user])
    # ② 执行
    if run:
        from tools.agent_job_runner import run_once  # 同目录
        rec["run"] = run_once(limit, user, dry_run=False)
    # ③ 台账
    rec["stats"] = ap.stats(user)
    _log(rec)
    try:
        from app.task_board import _exec
        from app.config import DEFAULT_USER
        _exec("""insert into mem.collab_event (user_id,type,from_ai,task_id,payload)
                 values (%s,'note','agent-loop','agent-loop',%s)""",
              (DEFAULT_USER, json.dumps({"round": "agent_loop", "stats": rec["stats"],
                                         "ran": rec.get("run", {}).get("claimed", 0)},
                                        ensure_ascii=False)))
    except Exception:
        pass
    return rec


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--once", action="store_true")
    p.add_argument("--loop", action="store_true")
    p.add_argument("--interval-sec", type=int, default=600)
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--user", default="owner")
    p.add_argument("--no-ingest", action="store_true")
    p.add_argument("--no-run", action="store_true")
    args = p.parse_args()

    if not (args.once or args.loop):
        print("需要 --once 或 --loop")
        return 2
    if args.once:
        print(json.dumps(tick(args.limit, args.user, not args.no_ingest, not args.no_run),
                         ensure_ascii=False))
        return 0
    while True:
        try:
            tick(args.limit, args.user, not args.no_ingest, not args.no_run)
        except Exception as e:  # noqa: BLE001
            _log({"ts": _now(), "error": f"{type(e).__name__}: {str(e)[:200]}"})
        time.sleep(max(60, args.interval_sec))


if __name__ == "__main__":
    sys.exit(main())
