#!/usr/bin/env python
"""重建 logs/restarts.log（2026-12-07）。

背景：原台账 12-02 时 95 行，之后文件从磁盘消失且从未入 git（`git log` 为空），
没有历史可恢复。本工具从两个机器真源反推：
- `logs/lifecycle-41012.jsonl`：每次 start 的 at / code_sha / image（118 条，11-25 起）
- `logs/docker-events-41012.jsonl`：collector-poll 的 started_at / image_id / manifest_digest

字段沿用采集器 `auto_register_restart()` 的格式，额外标 `backfill=1`；
文件头写清「重建件」，解析方必须跳过 `#` 开头行。

跑法：`python tools/rebuild_restarts.py [--dry-run]`
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIFECYCLE = ROOT / "logs" / "lifecycle-41012.jsonl"
EVENTS = ROOT / "logs" / "docker-events-41012.jsonl"
# 2026-12-07：台账落 data/audit/ops/（不在容器挂载点、不在公开仓库，本地私有 git 跟踪）
OUT = ROOT / "data" / "audit" / "ops" / "restarts.log"

HEADER = [
    "# 重建件（rebuild=1）：原 logs/restarts.log 于 2026-12-02 之后从磁盘消失，且从未入 git，",
    "# 无历史可恢复。本文件由 tools/rebuild_restarts.py 从 lifecycle-41012.jsonl（start 事件）",
    "# 反推，并用 docker-events-41012.jsonl 补 image_id / manifest_digest；匹配不到的字段留空。",
    "# 字段：时间 \\t 服务 \\t 执行者 \\t 说明 \\t 原因；backfill=1 表示本行由机器反推。",
    "# 解析方必须跳过 # 开头行（采集器 unregistered_restarts 已按此修）。",
]


def iso_to_ts(value: str) -> str:
    """'2026-11-25T09:28:24.452+08:00' / '2026-12-02T14:15:03.24Z' -> 'YYYY-MM-DD HH:MM:SS'。

    注意：docker-events 的 started_at 是 UTC（Z），lifecycle 的 at 是 +08:00，
    必须换算到同一时区，否则永远匹配不上（2026-12-07 实测踩到，matched=0）。
    """
    s = (value or "").strip()
    if not s:
        return ""
    if s.endswith("Z"):
        from datetime import datetime, timedelta, timezone

        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            return dt.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    s = s.replace("T", " ").replace("Z", "")
    return s[:19]


def load_events_index() -> dict[str, dict]:
    """started_at（秒级） -> {image_id, manifest_digest}，来自 collector-poll。"""
    idx: dict[str, dict] = {}
    if not EVENTS.exists():
        return idx
    for line in EVENTS.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("event") != "collector-poll":
            continue
        ts = iso_to_ts(row.get("started_at", ""))
        if ts:
            idx[ts] = {
                "image_id": row.get("image_id", ""),
                "manifest_digest": row.get("manifest_digest", ""),
                "config_image": row.get("config_image", ""),
            }
    return idx


def nearest(idx: dict[str, dict], ts: str, window: int = 180) -> dict:
    """started_at 与 lifecycle 的 at 差几秒是常态，按 ±window 秒就近取。"""
    if ts in idx:
        return idx[ts]
    if not ts:
        return {}
    from datetime import datetime

    try:
        target = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return {}
    best = None
    best_delta = window + 1
    for k, v in idx.items():
        try:
            cand = datetime.strptime(k, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        delta = abs((cand - target).total_seconds())
        if delta < best_delta:
            best, best_delta = v, delta
    return best or {}


def main() -> int:
    dry = "--dry-run" in sys.argv
    if not LIFECYCLE.exists():
        print(f"lifecycle 不存在：{LIFECYCLE}", file=sys.stderr)
        return 2

    starts = []
    for line in LIFECYCLE.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("event") == "start":
            starts.append(row)
    starts.sort(key=lambda r: r.get("at", ""))

    idx = load_events_index()
    lines = []
    matched = 0
    for row in starts:
        ts = iso_to_ts(row.get("at", ""))
        extra = nearest(idx, ts)
        if extra:
            matched += 1
        code_sha = row.get("code_sha", "") or "unknown"
        image = row.get("image", "") or extra.get("config_image", "")
        started = row.get("at", "")
        lines.append(
            f"{ts}\t41012\tauto(unattributed)\t"
            f"backfill=1（source=lifecycle）code_sha={code_sha} "
            f"image_id={extra.get('image_id', '')} manifest={extra.get('manifest_digest', '')} "
            f"image={image} started={started}\t原因="
        )

    text = "\r\n".join(HEADER + lines) + "\r\n"
    print(f"starts={len(starts)} matched_image={matched} lines={len(lines)} bytes={len(text.encode('utf-8'))}")
    if dry:
        print("--- head ---")
        for line in (HEADER + lines)[:8]:
            print(line[:160])
        return 0
    OUT.write_bytes(text.encode("utf-8"))
    print(f"written -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
