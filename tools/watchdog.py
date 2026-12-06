"""值守看门狗（登录自启，长期驻留）。

职责：
- 保活 zhishu-local-ai 控制台（挂了就拉起，避免长时间停机）；
- 保活 self_iterate / agent_loop / pi_a / pi_b 四个 python 循环；
- 检测 pi 智能体心跳超时 → 通知 + 拉起；
- 每轮写 mem.agent_heartbeat 与 mem.watchdog_log。

用法：python tools/watchdog.py [--interval 60]
"""
from __future__ import annotations

import argparse
import datetime
import pathlib
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from agent_common import (MEM_REPO, dedupe, heartbeat, is_running, send_msg,  # noqa: E402
                          start, wd_log, http_ok, stale_agents)

KEEPALIVE = ["self_iterate", "agent_loop", "pi_a", "pi_b"]
_BACKUP_MARKER = MEM_REPO / "logs" / ".last_backup"


def maybe_backup() -> None:
    """每天一次 dump mem/launcher（数据不丢）。"""
    try:
        last = datetime.datetime.fromtimestamp(_BACKUP_MARKER.stat().st_mtime)
    except OSError:
        last = None
    if last and (datetime.datetime.now() - last) < datetime.timedelta(hours=24):
        return
    try:
        r = subprocess.run([sys.executable, str(MEM_REPO / "tools" / "backup.py")],
                           capture_output=True, text=True, timeout=1200)
        summary = (r.stdout or "").strip().replace("\n", " | ")[:400]
        wd_log("info" if r.returncode == 0 else "error", f"每日备份：{summary}")
        _BACKUP_MARKER.write_text(str(datetime.datetime.now()), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        wd_log("error", f"备份异常：{type(e).__name__}: {e}")


def tick() -> None:
    heartbeat("watchdog", "guarding")
    maybe_backup()

    # 1) 控制台：以 HTTP 为准（进程在但端口不健康 → 下一轮再判，避免误杀）
    if not http_ok("http://127.0.0.1:5173/api/backend"):
        if is_running("console"):
            wd_log("warn", "控制台进程在但 5173 不响应，下一轮复检")
        else:
            pid = start("console")
            wd_log("warn", f"控制台停机，已拉起 pid={pid}")
            send_msg("watchdog", "console", "watchdog 发现控制台停机，已自动拉起")
    else:
        if not is_running("console"):
            # 端口通但不是本机 python（异常），仅记录
            wd_log("warn", "5173 有响应但未识别到控制台进程")

    # 2) 其余常驻组件（先去重，再补缺）
    for name in KEEPALIVE:
        try:
            dedupe(name)
        except Exception as e:  # noqa: BLE001
            wd_log("warn", f"{name} 去重异常：{e}")
        if not is_running(name):
            pid = start(name)
            wd_log("warn", f"{name} 不在，已拉起 pid={pid}")
            send_msg("watchdog", name, "看门狗拉起")

    # 3) pi 心跳超时
    for a in stale_agents(12):
        wd_log("warn", f"{a} 心跳超时（>12min）")
        send_msg("watchdog", a, "心跳超时，同伴准备拉起")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=int, default=60)
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args()
    wd_log("info", f"watchdog 启动 interval={a.interval}s")
    while True:
        try:
            tick()
        except Exception as e:  # noqa: BLE001
            wd_log("error", f"tick 异常：{type(e).__name__}: {e}")
        if a.once:
            return 0
        time.sleep(max(20, a.interval))


if __name__ == "__main__":
    raise SystemExit(main())
