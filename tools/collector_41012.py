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
CONTAINER = "zhishu-mem-app"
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


def container_facts() -> dict:
    """运行容器的版本三样（2026-12-01 定）：StartedAt / image ID / manifest digest。

    为什么要记：日期 tag 可以被后来者覆盖（12-01 就发生过 20261201 被顶掉、
    旧 manifest 被删），只看 tag 说不清「跑着的是哪版」。digest 一旦产生不会再变。
    """
    facts = {"started_at": "", "image_id": "", "manifest_digest": "", "config_image": ""}
    try:
        out = subprocess.run(
            ["docker", "inspect", CONTAINER, "--format",
             "{{.State.StartedAt}}|{{.Image}}|{{.Config.Image}}"],
            capture_output=True, text=True, timeout=15,
        )
        if out.returncode == 0 and out.stdout.strip():
            parts = out.stdout.strip().split("|")
            if len(parts) == 3:
                facts["started_at"], facts["image_id"], facts["config_image"] = parts
        if facts["config_image"]:
            out2 = subprocess.run(
                ["docker", "image", "inspect", facts["config_image"], "--format",
                 "{{.Id}}|{{json .RepoDigests}}"],
                capture_output=True, text=True, timeout=15,
            )
            if out2.returncode == 0 and out2.stdout.strip():
                mid, digests = out2.stdout.strip().split("|", 1)
                facts["manifest_digest"] = mid
                try:
                    digs = json.loads(digests)
                    if isinstance(digs, list) and digs:
                        facts["manifest_digest"] = digs[0].split("@")[-1]
                except Exception:
                    pass
    except Exception:
        pass
    return facts


def last_poll() -> dict | None:
    """读上一轮 collector-poll，用来对比 digest / StartedAt。"""
    try:
        lines = EVENTS.read_text(encoding="utf-8").strip().splitlines()
        for line in reversed(lines):
            try:
                row = json.loads(line)
            except Exception:
                continue
            if row.get("event") == "collector-poll":
                return row
    except Exception:
        pass
    return None


def disk_free_gb(drive: str = "D") -> float | None:
    """D 盘剩余（GB）。2026-12-01 要每 30 分钟一个点，采集器每 5 分钟记一次更密。"""
    try:
        import shutil

        total, used, free = shutil.disk_usage(f"{drive}:\\")
        return round(free / (1024 ** 3), 2)
    except Exception:
        return None


def one_round() -> list[dict]:
    d = check_drift()
    h = health()
    gp = h.get("gate_partial_today") or {}
    cf = container_facts()
    prev = last_poll()

    events: list[dict] = []
    # 2026-12-01 定：同 tag 被覆盖 → 写 tag-overwritten（带前后 digest），不追人只留证
    if prev and prev.get("manifest_digest") and cf["manifest_digest"]:
        if prev["manifest_digest"] != cf["manifest_digest"] and prev.get("config_image") == cf["config_image"]:
            events.append({
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
                "event": "tag-overwritten",
                "tag": cf["config_image"],
                "prev_digest": prev["manifest_digest"],
                "new_digest": cf["manifest_digest"],
                "prev_image_id": prev.get("image_id", ""),
                "new_image_id": cf["image_id"],
            })
    # 容器被 recreate：StartedAt 变了
    if prev and prev.get("started_at") and cf["started_at"] and prev["started_at"] != cf["started_at"]:
        events.append({
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
            "event": "container-recreated",
            "prev_started_at": prev["started_at"],
            "new_started_at": cf["started_at"],
            "image_id": cf["image_id"],
            "manifest_digest": cf["manifest_digest"],
        })

    events.append({
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "event": "collector-poll",
        "changes": len(d.get("diff_files") or []),
        "code": d.get("status", "unknown"),
        "container_sha": d.get("container_sha", ""),
        "git_sha": d.get("git_sha", ""),
        "git_head": d.get("head", ""),
        "diff_files": d.get("diff_files") or [],
        "directions": d.get("directions") or {},
        "eol_only_files": d.get("eol_only_files") or [],
        "code_error": d.get("error", ""),
        "unregistered_restarts": unregistered_restarts(),
        "gate_partial_pct": gp.get("pct"),
        "gate_partial_alert": bool(gp.get("alert", False)),
        # 2026-12-01 起：同一 tag 被换掉 / 容器被 recreate 都能从台账直接看出来
        "started_at": cf["started_at"],
        "image_id": cf["image_id"],
        "manifest_digest": cf["manifest_digest"],
        "config_image": cf["config_image"],
        "disk_free_gb": disk_free_gb("D"),
    })
    return events


def main() -> int:
    once = "--once" in sys.argv
    while True:
        rows = one_round()
        with EVENTS.open("a", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
        if once:
            return 0
        time.sleep(INTERVAL)


if __name__ == "__main__":
    raise SystemExit(main())
