#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""管线模式开关演练（A2 acceptance e：nightly 开关两向切换有演练记录）。

    python tools/pipeline_switch_drill.py            # event↔nightly 两向各切一次并留痕
    python tools/pipeline_switch_drill.py --set event  # 只设成指定模式

切换是「可逆、可回滚」的：只改 data/pipeline/switch.json 一个键，不动代码、不动数据。
演练记录写 data/pipeline/switch-drill.json，并在 mem.collab_event 留一条 note。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import pipeline_config as pc  # noqa: E402
from app.config import MEM_DSN  # noqa: E402

DRILL_PATH = Path(pc.DATA_DIR) / "pipeline" / "switch-drill.json"


def _record(events: list[dict]) -> None:
    DRILL_PATH.parent.mkdir(parents=True, exist_ok=True)
    prev = []
    if DRILL_PATH.exists():
        try:
            prev = json.loads(DRILL_PATH.read_text(encoding="utf-8"))
        except Exception:
            prev = []
    prev.append({"ts": datetime.now(timezone.utc).isoformat(), "events": events})
    DRILL_PATH.write_text(json.dumps(prev, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
            with c.cursor() as cur:
                cur.execute(
                    """insert into mem.collab_event (user_id,type,from_ai,task_id,payload)
                       values ('owner','note','pipeline-switch','agent-pipeline',%s)""",
                    (json.dumps({"round": "switch_drill", "events": events}, ensure_ascii=False),))
            c.commit()
    except Exception:
        pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="", choices=["event", "nightly", "fallback"])
    args = ap.parse_args()

    before = pc.mode()
    if args.set:
        out = pc.set_mode(args.set)
        print(json.dumps({"before": before, **out}, ensure_ascii=False))
        _record([{"before": before, "after": args.set, "kind": "manual"}])
        return 0

    # 两向演练：before → 另一模式 → 回到 before
    other = "nightly" if before == "event" else "event"
    events = []
    events.append({"before": before, "after": other, "kind": "drill"})
    print(json.dumps(pc.set_mode(other), ensure_ascii=False))
    events.append({"before": other, "after": before, "kind": "rollback"})
    print(json.dumps(pc.set_mode(before), ensure_ascii=False))
    _record(events)
    print(f"drill 记录：{DRILL_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
