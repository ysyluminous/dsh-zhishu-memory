#!/usr/bin/env python
"""41012 采集器 v5（2026-12-01 重建）。

背景：v4 的原始脚本不在任何仓库里（dsh-zhishu-memory/tools、yunxiao/zhishu、bot workspace
全搜过都没有），2026-11-30 17:14:48 之后 `collector-poll` 断档约 16 小时，
期间 09:07:48 / 09:08:13 两次未登记重启无人报警。本文件按 events 既有字段重建最小可用版。

字段口径（与 v4 的差异都写在这里，不许猜）：
- `code` / `container_sha` / `git_sha` / `git_head` / `diff_files` / `code_error`
  ← `tools/check_code_drift.py` 单行 JSON 原样搬运；检查跑不动就是 `unknown`，不冒充 `same`。
- `changes` ← 本轮差异文件数（`diff_files` 长度）；`code=same` 时为 0。
- `unregistered_restarts` ← lifecycle start 行数 − restarts.log 非空行数，下限 0。
  这是**近似**：backfill 行与手工补登记都算「已登记」，所以它只会低估、不会高估。
- `gate_partial_pct` / `gate_partial_alert` ← `/health.gate_partial_today`。

每 300 秒一轮，追加一行到 logs/docker-events-41012.jsonl（UTF-8，一行一条）。
前台常驻：`python tools/collector_41012.py`；停掉即不再采集，没有隐藏守护。
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVENTS = ROOT / "logs" / "docker-events-41012.jsonl"
LIFECYCLE = ROOT / "logs" / "lifecycle-41012.jsonl"
RESTARTS = ROOT / "logs" / "restarts.log"
HEALTH_URL = "http://127.0.0.1:41012/health"
INTERVAL = 300


def check_drift() -> dict:
    try:
        out = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "check_code_drift.py")],
            capture_output=True, text=True, timeout=90,
        )
        line = (out.stdout or "").strip().splitlines()[-1]
        return json.loads(line)
    except Exception as e:  # 检查本身跑不动 = unknown，绝不冒充 same
        return {"status": "unknown", "container_sha": "", "git_sha": "", "head": "",
                "diff_files": [], "error": f"{type(e).__name__}: {e}"}


def unregistered_restarts() -> int | None:
    try:
        starts = 0
        for line in LIFECYCLE.read_text(encoding="utf-8", errors="replace").splitlines():
            if '"event": "start"' in line or '"event":"start"' in line:
                starts += 1
        regs = sum(1 for line in RESTARTS.read_text(encoding="utf-8", errors="replace").splitlines()
                   if line.strip())
        return max(0, starts - regs)
    except Exception:
        return None


def health() -> dict:
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=5) as r:
            return json.loads(r.read())
    except Exception:
        return {}


def one_round() -> dict:
    d = check_drift()
    h = health()
    gp = h.get("gate_partial_today") or {}
    return {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "event": "collector-poll",
        "changes": len(d.get("diff_files") or []),
        "code": d.get("status", "unknown"),
        "container_sha": d.get("container_sha", ""),
        "git_sha": d.get("git_sha", ""),
        "git_head": d.get("head", ""),
        "diff_files": d.get("diff_files") or [],
        "code_error": d.get("error", ""),
        "unregistered_restarts": unregistered_restarts(),
        "gate_partial_pct": gp.get("pct"),
        "gate_partial_alert": bool(gp.get("alert", False)),
    }


def main() -> int:
    once = "--once" in sys.argv
    while True:
        row = one_round()
        with EVENTS.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(json.dumps(row, ensure_ascii=False), flush=True)
        if once:
            return 0
        time.sleep(INTERVAL)


if __name__ == "__main__":
    raise SystemExit(main())
