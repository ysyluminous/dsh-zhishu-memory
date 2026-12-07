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
import os
import pathlib
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from agent_common import (CONSOLE_REPO, DETACHED, LOGS, MEM_REPO, dedupe,  # noqa: E402
                          heartbeat, is_running, send_msg, start, wd_log,
                          http_ok, stale_agents)

KEEPALIVE = ["self_iterate", "agent_loop", "pi_a", "pi_b", "rsi_loop"]
ENGINE_PORT = os.environ.get("ZLAI_PORT", "8090")


def ensure_local_engine() -> None:
    """本机引擎（热备）——**仅当节点不可用时才拉起**。

    本机 2080Ti 加载 35B 会吃满 ~21.9G；节点同时会被挤进「释放 GPU/RAM」死锁
    （实测 503 Strata is still releasing GPU/RAM）。所以默认保持本机休眠，
    由 backend_failover 在节点挂了时才启用。
    """
    if http_ok(f"http://127.0.0.1:{ENGINE_PORT}/health"):
        return
    # 节点健康 → 不动本机引擎（避免抢显存）
    try:
        import importlib.util as _ilu
        spec = _ilu.spec_from_file_location(
            "backend_failover", MEM_REPO / "tools" / "backend_failover.py")
        m = _ilu.module_from_spec(spec)
        spec.loader.exec_module(m)
        node_ok = next((c["ok"] for c in m.ensure()["checks"] if c["name"] == "node"), False)
        if node_ok:
            return
    except Exception:  # noqa: BLE001
        pass
    cmd = [str(CONSOLE_REPO / ".venv" / "Scripts" / "python.exe"), "-m", "serve.server",
           "--engine", "strata", "--config", str(CONSOLE_REPO / "launcher" / "config.qwen4.json"),
           "--port", ENGINE_PORT, "--api-key", "zhishu-local"]
    env = dict(os.environ, STRATA_Q4_NO_CHUNK="1")
    f = open(LOGS / "local_engine.out", "ab")
    p = subprocess.Popen(cmd, cwd=str(CONSOLE_REPO / "terminal"), stdout=f,
                         stderr=subprocess.STDOUT, env=env,
                         creationflags=DETACHED, close_fds=True)
    wd_log("warn", f"节点不可用，已拉起本机热备引擎 pid={p.pid}")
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

    # 2. 本机引擎（热备）：直接拉起，脱离控制台/会话
    try:
        ensure_local_engine()
    except Exception as e:  # noqa: BLE001
        wd_log("warn", f"本机引擎兜底异常：{type(e).__name__}: {e}")

    # 3) 其余常驻组件（先去重，再补缺）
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

    # 4) 双后端故障转移：节点挂了自动切本机（RSI 前提）
    try:
        import importlib.util as _ilu
        _spec = _ilu.spec_from_file_location(
            "backend_failover", MEM_REPO / "tools" / "backend_failover.py")
        _m = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_m)
        rep = _m.ensure()
        if rep.get("switched"):
            wd_log("warn", f"后端故障转移：->{rep['switched'].get('to')} "
                          f"{rep['switched'].get('resp') or rep['switched'].get('error')}")
    except Exception as e:  # noqa: BLE001
        wd_log("warn", f"后端健康检查异常：{type(e).__name__}: {e}")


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
