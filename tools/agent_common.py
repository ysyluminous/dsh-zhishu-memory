"""智能体公共能力：心跳 / 通讯 / 进程保活 / 拉起。

被 tools/watchdog.py 与 tools/pi_agent.py 共用。
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import time

_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import psycopg  # noqa: E402

from app.config import MEM_DSN  # noqa: E402

MEM_REPO = _ROOT
CONSOLE_REPO = pathlib.Path(r"D:\code\github\zhishu-local-ai")
LOGS = MEM_REPO / "logs"
LOGS.mkdir(parents=True, exist_ok=True)

# 僵尸 running 任务阈值（分钟）：超过即视为卡死，由 has_running_task 自动回收（2026-12-07 S4）
STALE_RUNNING_MIN = 40

# 组件 -> (工作目录, 启动命令, 日志文件, 唯一识别串)
COMPONENTS: dict[str, tuple[pathlib.Path, list[str], str, str]] = {
    "console": (CONSOLE_REPO,
                [str(CONSOLE_REPO / ".venv" / "Scripts" / "python.exe"), "run.py",
                 "--no-browser", "--no-clean"],
                "console.out", "run.py"),
    "self_iterate": (MEM_REPO,
                     [sys.executable, "-u", "tools/self_iterate.py", "--all", "--loop",
                      "--interval", "900", "--max-minutes", "900", "--batches", "1"],
                     "self_iter.out", "self_iterate.py"),
    "agent_loop": (MEM_REPO,
                   [sys.executable, "-u", "tools/agent_loop.py", "--loop", "--interval-sec", "600"],
                   "agent_loop.out", "agent_loop.py"),
    "pi_a": (MEM_REPO,
             [sys.executable, "-u", "tools/pi_agent.py", "--agent-id", "pi-a", "--loop"],
             "pi_a.out", "--agent-id pi-a"),
    "pi_b": (MEM_REPO,
             [sys.executable, "-u", "tools/pi_agent.py", "--agent-id", "pi-b", "--loop"],
             "pi_b.out", "--agent-id pi-b"),
    "rsi_loop": (MEM_REPO,
                 [sys.executable, "-u", "tools/rsi_loop.py", "--loop", "--interval", "1200"],
                 "rsi_loop.out", "rsi_loop.py"),
}

DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


def conn():
    return psycopg.connect(MEM_DSN, connect_timeout=8)


def heartbeat(agent_id: str, status: str = "idle", detail: str = "") -> None:
    try:
        with conn() as c:
            with c.cursor() as cur:
                cur.execute(
                    "insert into mem.agent_heartbeat(agent_id,ts,status,detail) values (%s,now(),%s,%s) "
                    "on conflict (agent_id) do update set ts=now(),status=excluded.status,"
                    "detail=excluded.detail", (agent_id, status, str(detail)[:300]))
    except Exception:
        pass


def send_msg(from_agent: str, to_agent: str, msg: str) -> None:
    try:
        with conn() as c:
            with c.cursor() as cur:
                cur.execute("insert into mem.agent_msg(from_agent,to_agent,msg) values (%s,%s,%s)",
                            (from_agent, to_agent, str(msg)[:500]))
    except Exception:
        pass


def wd_log(level: str, msg: str) -> None:
    print(f"[{time.strftime('%F %T')}] {level} {msg}", flush=True)
    try:
        with conn() as c:
            with c.cursor() as cur:
                cur.execute("insert into mem.watchdog_log(level,msg) values (%s,%s)",
                            (level, str(msg)[:500]))
    except Exception:
        pass


def running_cmdlines() -> str:
    """本机所有 python 进程的命令行（用于判断组件是否在跑）。"""
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process -Filter \"name='python.exe'\" "
             "| Select-Object -ExpandProperty CommandLine"],
            capture_output=True, text=True, timeout=30)
        return r.stdout or ""
    except Exception:
        return ""


def is_running(name: str) -> bool:
    _cwd, _cmd, _log, needle = COMPONENTS[name]
    cmds = running_cmdlines()
    if not cmds:
        return True  # 探测失败时保守认为在跑，避免重复拉起
    return needle in cmds


def start(name: str) -> int | None:
    if name not in COMPONENTS:
        wd_log("error", f"未知组件，无法拉起：{name}")
        return None
    cwd, cmd, log, _needle = COMPONENTS[name]
    try:
        f = open(LOGS / log, "ab")
        env = dict(os.environ)
        if name == "console":
            # 本机 8080 被 msgchat 占用，本机引擎走 8090
            env["ZLAI_PORT"] = os.environ.get("ZLAI_PORT", "8090")
        p = subprocess.Popen(cmd, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=f,
                             stderr=subprocess.STDOUT, env=env,
                             creationflags=DETACHED, close_fds=True)
        return p.pid
    except Exception as e:  # noqa: BLE001
        wd_log("error", f"拉起 {name} 失败：{type(e).__name__}: {e}")
        return None


def python_procs() -> list[tuple[int, str, float]]:
    """本机 python 进程：(pid, cmdline, 创建时间戳)。"""
    out: list[tuple[int, str, float]] = []
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process -Filter \"name='python.exe'\" "
             "| ForEach-Object { \"$($_.ProcessId)|$($_.CreationDate.ToFileTime())|$($_.CommandLine)\" }"],
            capture_output=True, text=True, timeout=30)
        for line in (r.stdout or "").splitlines():
            parts = line.split("|", 2)
            if len(parts) == 3 and parts[0].strip().isdigit():
                try:
                    out.append((int(parts[0]), parts[2], float(parts[1])))
                except ValueError:
                    continue
    except Exception:
        pass
    return out


def dedupe(name: str) -> int:
    """同一组件多于 1 个进程时，保留最新那个，杀掉其余。返回杀掉的个数。"""
    _cwd, _cmd, _log, needle = COMPONENTS[name]
    hits = [(pid, ct, cl) for pid, cl, ct in python_procs() if needle in cl]
    if len(hits) <= 1:
        return 0
    hits.sort(key=lambda x: -x[1])          # 新的在前
    killed = 0
    for pid, _ct, _cl in hits[1:]:
        subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                       capture_output=True, text=True, timeout=20)
        killed += 1
    if killed:
        wd_log("warn", f"{name} 有 {len(hits)} 个实例，已杀掉 {killed} 个重复进程")
    return killed


def http_ok(url: str, timeout: int = 5) -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def stale_agents(mins: int = 12) -> list[str]:
    """心跳超过 mins 分钟没更新的 pi 智能体。"""
    try:
        with conn() as c:
            with c.cursor() as cur:
                cur.execute(
                    "select agent_id from mem.agent_heartbeat "
                    "where agent_id like 'pi-%' and ts < now() - make_interval(mins => %s) "
                    "order by ts", (int(mins),))
                return [r[0] for r in cur.fetchall()]
    except Exception:
        return []


def claim_task(agent_id: str) -> dict | None:
    """领一个待办任务（pending，优先指定给自己）。"""
    try:
        with conn() as c:
            with c.cursor() as cur:
                cur.execute(
                    "select id,kind,title,body from mem.agent_task "
                    "where state='pending' and (agent_id='' or agent_id=%s) "
                    "order by id limit 1 for update skip locked", (agent_id,))
                row = cur.fetchone()
                if not row:
                    return None
                tid = row[0]
                cur.execute("update mem.agent_task set state='running',updated_at=now() where id=%s",
                            (tid,))
                return {"id": tid, "kind": row[1], "title": row[2], "body": row[3]}
    except Exception:
        return None


def has_running_task() -> bool:
    """是否有任务正在跑（单飞保护：避免多个 pi 同时打同一个推理后端）。
    顺带回收僵尸：running 且 updated_at 超过 STALE_RUNNING_MIN 分钟的视为卡死，
    自动置 failed，避免一个死任务永久占住单飞闸门（2026-12-07 S4）。"""
    try:
        with conn() as c:
            with c.cursor() as cur:
                cur.execute(
                    "update mem.agent_task set state='failed',updated_at=now() "
                    "where state='running' and updated_at < now() - make_interval(mins => %s) "
                    "returning id", (STALE_RUNNING_MIN,))
                reaped = [r[0] for r in cur.fetchall()]
                if reaped:
                    cur.execute(
                        "insert into mem.watchdog_log(level,msg) values ('warn',%s)",
                        (f"回收僵尸 running 任务 {len(reaped)} 个: {','.join(reaped)[:300]}",))
                    # 同步把这些任务对应的 rsi_plan 置 failed，避免计划侧留下永久 running（S5 配套）
                    plan_ids = [t[4:] for t in reaped if t.startswith("rsi-")]
                    if plan_ids:
                        cur.execute(
                            "update mem.rsi_plan set state='failed',updated_at=now() where id = any(%s)",
                            (plan_ids,))
                cur.execute("select 1 from mem.agent_task where state='running' limit 1")
                return cur.fetchone() is not None
    except Exception:
        return False


def finish_task(tid: str, state: str, result: str) -> None:
    try:
        with conn() as c:
            with c.cursor() as cur:
                cur.execute("update mem.agent_task set state=%s,result=%s,updated_at=now() where id=%s",
                            (state, str(result)[:4000], tid))
    except Exception:
        pass
    # RSI 计划闭环：任务 id 形如 rsi-<plan_id> 时回写 mem.rsi_plan 状态（2026-12-07 S5）
    try:
        from rsi_executor import on_task_finished  # noqa: E402
        on_task_finished(tid, state)
    except Exception:
        pass
