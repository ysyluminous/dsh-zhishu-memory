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
# Paseo 真实入口：Electron 以 node 模式跑 CLI（绕开 .cmd 包装，不弹 cmd 黑窗）
PASEO_EXE = pathlib.Path(r"D:\Program Files\Paseo\Paseo.exe")
PASEO_CLI_JS = pathlib.Path(
    r"D:\Program Files\Paseo\resources\app.asar\node_modules\@getpaseo\cli\dist\index.js")
PASEO_RUNNER = pathlib.Path(
    r"D:\Program Files\Paseo\resources\app.asar.unpacked\dist\daemon\node-entrypoint-runner.js")
PASEO_CMD = pathlib.Path(r"C:\Users\asywr\.local\bin\paseo.cmd")
MODEL = "zhishu-local-ai/Qwen4-35B-A3B-Balanced"
PROVIDER = "pi"

# 宿主方式：统一走 Paseo daemon（用户要求「通过 Paseo 调用 pi」）。
# 直连 node 会弹 cmd 窗口，仅留作排障：PI_HOST=direct。
HOST = os.environ.get("PI_HOST", "paseo")


def _paseo(*args: str) -> list[str]:
    """组 Paseo CLI 参数。Windows 上用 CREATE_NO_WINDOW 抑制 cmd 黑窗。"""
    return ["cmd", "/c", str(PASEO_CMD), *args]


NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # Windows: 不弹控制台窗口


def _run(argv: list[str], timeout: int, cwd: str | None = None) -> subprocess.CompletedProcess:
    """统一子进程入口：一律带 CREATE_NO_WINDOW（避免桌面定时弹 cmd）。"""
    return subprocess.run(argv, cwd=cwd or str(MEM_REPO), capture_output=True,
                          text=True, timeout=timeout, encoding="utf-8",
                          errors="replace", stdin=subprocess.DEVNULL,
                          creationflags=NO_WINDOW)


def run_pi(prompt: str) -> str:
    """执行一个 pi 任务。默认走 Paseo daemon；PI_HOST=direct 时退回直连 node。"""
    if HOST == "direct":
        return _run_direct(prompt)
    return _run_paseo(prompt)


def _run_paseo(prompt: str) -> str:
    """异步提交（--no-wait），轮询到 idle/completed 后读 logs。比同步等待省一半时间。"""
    title = f"RSI-{time.strftime('%m%d-%H%M%S')}"
    r = _run(_paseo("run", "--no-wait",
                    "--provider", PROVIDER, "--model", MODEL,
                    "--title", title, "--new-workspace", "local", prompt), 300)
    blob = (r.stdout or "") + "\n" + (r.stderr or "")
    m = re.search(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})", blob)
    if not m:
        return (blob.strip() or f"[paseo 无输出] rc={r.returncode}")[:4000]
    aid = m.group(1)
    # 轮询：状态到终态 **且** 读到非空产出，才算完成（最多 15 分钟）
    txt = ""
    for _ in range(90):
        txt = _raw_logs(aid)
        st = _agent_status(aid)
        if txt and st in ("idle", "completed", "error", "failed"):
            break
        time.sleep(10)
    return _clean(txt) or (txt.strip()[:1500] or "[paseo 无产出]")


def _raw_logs(agent_id: str) -> str:
    """读原始 logs（未清洗）。"""
    try:
        r = _run(_paseo("logs", agent_id), 120)
        return (r.stdout or "") + (r.stderr or "")
    except Exception:
        return ""


def _agent_status(agent_id: str) -> str:
    try:
        r = _run(_paseo("ls", "--json"), 60)
        txt = (r.stdout or "")
        i = txt.find(agent_id)
        if i < 0:
            return "unknown"
        seg = txt[i:i + 400]
        for k in ("completed", "idle", "running", "error", "failed"):
            if f'"{k}"' in seg or f' {k} ' in seg:
                return k
        return "unknown"
    except Exception:
        return "unknown"


def _clean(text: str) -> str:
    """去掉 paseo 包装噪声（prompt 回显、workspace 提示、PowerShell 报错）"""
    import re as _re
    lines = []
    skip_prefixes = ("Created workspace", "Tip: pass --workspace",
                     "所在位置", "+ ", "CategoryInfo", "FullyQualifiedErrorId",
                     "RemoteException")
    for ln in (text or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        if s.startswith(skip_prefixes):
            continue
        if _re.match(r"^\[(User|System|Assistant)\]", s):
            # [User] 起的是 prompt 回显，截断掉
            break
        if s.startswith("[User]"):
            break
        lines.append(s)
    out = "\n".join(lines).strip()
    return out[:4000]


def _read_agent_output(agent_id: str) -> str:
    try:
        r = _run(_paseo("logs", agent_id), 120)
        txt = (r.stdout or "") + (r.stderr or "")
        return _clean(txt) or "[paseo logs 为空]"
    except Exception as e:  # noqa: BLE001
        return f"[读 paseo logs 失败] {type(e).__name__}: {e}"


def _run_direct(prompt: str) -> str:
    """直连 node 跑 pi（备用路径；默认走 Paseo）。"""
    try:
        r = _run([NODE, str(PI_CLI), "-p", "--no-session",
                  "--thinking", "off", "--model", MODEL, prompt], 900)
        out = _extract_answer((r.stdout or ""), (r.stderr or ""))
        if not out:
            out = f"[pi 无输出] rc={r.returncode}"
        return out[:4000]
    except Exception as e:  # noqa: BLE001
        return f"[pi 执行失败] {type(e).__name__}: {e}"


def _extract_answer(stdout: str, stderr: str) -> str:
    """从 pi 输出里取「真正的回答」：跳过 prompt 回显、扩展提示、报错堆栈。

    优先用 `--output-format json` 不可得时的文本启发式：取最后一段非噪声文本；
    若 stderr 里有 `Error`/堆栈特征，说明这次调用没产出，直接判失败（避免把源码当结果）。
    """
    import re as _re
    txt = stdout.strip()
    if not txt:
        txt = stderr.strip()
    # 命中明显报错特征 → 判失败
    noise_markers = ("chunk-", "node_modules/@earendil-works", "at async ", "SyntaxError:",
                     "TypeError:", "ReferenceError:", "Exit code 1", "exited with code")
    head = txt[:2000]
    if any(m in head for m in noise_markers):
        # 找最后一次 assistant 内容行（形如 "> ..." 或纯文本结论）
        lines = [l.strip(" >") for l in txt.splitlines() if l.strip()]
        tail = "\n".join(lines[-8:]) if lines else ""
        return tail[:2000]
    # 跳过 [User]/[System]/工具回显等噪声行（不中断），保留真正的回答
    keep = []
    for ln in txt.splitlines():
        s = ln.strip()
        if not s:
            continue
        if s.startswith(("[User]", "[System]", "[Error]", "<tool_call>", "Created workspace",
                         "Tip: pass", "所在位置", "+ ", "CategoryInfo",
                         "FullyQualifiedErrorId", "RemoteException")):
            continue
        keep.append(s)
    return "\n".join(keep)[:3000]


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
