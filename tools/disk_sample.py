#!/usr/bin/env python
"""D 盘空闲采样（2026-12-07 老大定：只记数、别下结论）。

每小时一行，落 data/audit/ops/disk-samples.jsonl（与台账同目录，不在 logs 挂载点）。
跑法：`python tools/disk_sample.py`（前台常驻；停即不采，无隐藏守护）。
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "audit" / "ops" / "disk-samples.jsonl"
INTERVAL = 3600


def sample() -> dict:
    try:
        free = shutil.disk_usage("D:\\").free / (1024 ** 3)
        return {"ts": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"), "disk_free_gb": round(free, 2)}
    except Exception as e:
        return {"ts": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"), "error": f"{type(e).__name__}: {e}"}


def main() -> int:
    once = "--once" in sys.argv
    OUT.parent.mkdir(parents=True, exist_ok=True)
    while True:
        row = sample()
        with OUT.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(json.dumps(row, ensure_ascii=False), flush=True)
        if once:
            return 0
        time.sleep(INTERVAL)


if __name__ == "__main__":
    raise SystemExit(main())
