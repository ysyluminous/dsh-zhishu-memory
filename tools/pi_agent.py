"""pi 智能体（pi-a / pi-b）。

- 从 mem.agent_task 领活 → 调 pi 执行 → 结果写回；
- 每 30s 心跳；
- **相互拯救**：发现同伴心跳超时且进程不在，就把它拉起来并留言。

用法：python tools/pi_agent.py --agent-id pi-a --loop
"""
from __future__ import annotations

import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from agent_common import (MEM_REPO, claim_task, finish_task, has_running_task,  # noqa: E402
                          heartbeat, is_running, send_msg, stale_agents, start, wd_log)

PI_CLI = pathlib.Path(r"D:\ai\pi\node_modules\@earendil-works\pi-coding-agent\dist\bundle\cli.js")
PASEO_CMD = pathlib.Path(r"C:\Users\asywr\.local\bin\paseo.cmd")
MODEL = "zhishu-local-ai/Qwen4-35B-A3B-Balanced"
PROVIDER = "pi"

# 宿主方式：paseo（daemon 常驻、天然超时/重连）优于直连 node subprocess。
# 用 --new-workspace local 保证每次任务在干净工作区里跑，互不污染。
HOST = os.environ.get("PI_HOST", "paseo")


def run_pi(prompt: str) -> str:
    """执行一个 pi 任务。默认走 Paseo daemon；PI_HOST=direct 时退回直连 node。"""
    if HOST == "direct":
        return _run_direct(prompt)
    return _run_paseo(prompt)


def _run_paseo(prompt: str) -> str:
    import tempfile
    title = f"RSI-{time.strftime('%m%d-%H%M%S')}"
    with tempfile.TemporaryDirectory() as td:
        r = subprocess.run(
            ["cmd", "/c", str(PASEO_CMD), "run",
             "--provider", PROVIDER, "--model", MODEL,
             "--title", title, "--new-workspace", "local", prompt],
            cwd=str(MEM_REPO), capture_output=True, text=True,
            timeout=900, encoding="utf-8", errors="replace",
            stdin=subprocess.DEVNULL)
        out = (r.stdout or "").strip()
        err = (r.stderr or "").strip()
        # paseo run 正常会打印 agent 表；从里面取 agent id 再读 logs 拿真实产出
        m = re.search(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})",
                      out + "\n" + err)
        if m:
            return _read_agent_output(m.group(1))
        return (out or err or f"[paseo 无输出] rc={r.returncode}")[:4000]


def _read_agent_output(agent_id: str) -> str:
    try:
        r = subprocess.run(["cmd", "/c", str(PASEO_CMD), "logs", agent_id],
                           cwd=str(MEM_REPO), capture_output=True, text=True,
                           timeout=120, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL)
        txt = (r.stdout or "") + (r.stderr or "")
        return txt.strip()[:4000] or "[paseo logs 为空]"
    except Exception as e:  # noqa: BLE001
        return f"[读 paseo logs 失败] {type(e).__name__}: {e}"


def _run_direct(prompt: str) -> str:
    """直连 node 跑 pi（备用路径；默认走 Paseo）。"""
    try:
        r = subprocess.run(
            # 不带 -t：工具白名单会让 pi 走 bash/read 循环，长任务易挂死（rc=5/143）。
            [NODE, str(PI_CLI), "-p", "--no-session",
             "--thinking", "off", "--model", MODEL, prompt],
            cwd=str(MEM_REPO), capture_output=True, text=True,
            timeout=900, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
        out = (r.stdout or "").strip()
        if not out:
            out = (r.stderr or "").strip()[:2000] or f"[pi 无输出] rc={r.returncode}"
        return out[:4000]
    except Exception as e:  # noqa: BLE001
        return f"[pi 执行失败] {type(e).__name__}: {e}"


# 后台/ detached 进程的 PATH 可能解析到别的 node（秒退 rc=5），这里写死可用解释器
_NODE_CANDIDATES = [
    os.environ.get("PI_NODE"),
    r"C:\Users\asywr\.workbuddy\binaries\node\versions\22.23.4-6\node.exe",
    r"D:\Program Files\nodejs\node.exe",
    shutil.which("node"),
]
NODE = next((p for p in _NODE_CANDIDATES if p and os.path.exists(p)), "node")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent-id", default="pi-a")
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args()
    me = a.agent_id
    other = "pi-b" if me == "pi-a" else "pi-a"
    wd_log("info", f"{me} 启动")

    while True:
        try:
            # 单飞保护：已有任务在跑就等下一轮，避免两个 pi 抢同一个推理后端
            if has_running_task():
                heartbeat(me, "idle", "等待运行中任务")
            else:
                t = claim_task(me)
                if t:
                    heartbeat(me, "running", t["title"])
                    out = run_pi(t["body"])
                    finish_task(t["id"], "done", out)
                    send_msg(me, "team", f"完成任务 {t['id']}：{t['title']}")
                    wd_log("info", f"{me} 完成 {t['id']}：{t['title']}")
                else:
                    heartbeat(me, "idle", "无待办")

            # 相互拯救
            for s in stale_agents(10):
                if s != me and not is_running(s):
                    pid = start(s)
                    send_msg(me, s, f"{me} 发现你失联，已拉起 pid={pid}")
                    wd_log("warn", f"{me} 拉起 {s} pid={pid}")
        except Exception as e:  # noqa: BLE001
            wd_log("error", f"{me} tick 异常：{type(e).__name__}: {e}")
        if a.once:
            return 0
        time.sleep(30)


if __name__ == "__main__":
    raise SystemExit(main())
