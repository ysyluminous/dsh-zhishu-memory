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
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from agent_common import (MEM_REPO, claim_task, finish_task, heartbeat,  # noqa: E402
                          is_running, send_msg, stale_agents, start, wd_log)

PI_CLI = pathlib.Path(r"D:\ai\pi\node_modules\@earendil-works\pi-coding-agent\dist\bundle\cli.js")
MODEL = "zhishu-local-ai/Qwen4-35B-A3B-Balanced"

# 后台/ detached 进程的 PATH 可能解析到别的 node（秒退 rc=5），这里写死可用解释器
_NODE_CANDIDATES = [
    os.environ.get("PI_NODE"),
    r"C:\Users\asywr\.workbuddy\binaries\node\versions\22.23.4-6\node.exe",
    r"D:\Program Files\nodejs\node.exe",
    shutil.which("node"),
]
NODE = next((p for p in _NODE_CANDIDATES if p and os.path.exists(p)), "node")


def run_pi(prompt: str) -> str:
    """直连 node 跑 pi（不走 cmd /c：任务正文含引号会被 cmd 截断）。"""
    try:
        r = subprocess.run(
            [NODE, str(PI_CLI), "-p", "--no-session", "-t", "read,bash",
             "--thinking", "off", "--model", MODEL, prompt],
            cwd=str(MEM_REPO), capture_output=True, text=True,
            timeout=900, encoding="utf-8", errors="replace")
        out = (r.stdout or "").strip()
        if not out:
            out = (r.stderr or "").strip()[:2000] or f"[pi 无输出] rc={r.returncode}"
        return out[:4000]
    except Exception as e:  # noqa: BLE001
        return f"[pi 执行失败] {type(e).__name__}: {e}"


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
