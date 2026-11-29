"""智枢记忆服务看门狗（41012 / 41016），单进程常驻，内部每 60 秒一轮。

2026-11-25 技术副总。口径按用户 2026-11-17 定：
  1) 每分钟探测；2) 连续 3 次失败才判死；3) 两次拉起至少隔 300 秒；
  4) 单日自动拉起超过 10 次 → 停拉并告警；5) 拉起走 WMI（父进程不是 DSH）；
  6) 拉起后 30 秒内复核端口与 /health。

为什么用 Python 而不是 PowerShell 循环：本机 cmd→powershell -File 这条路实测返回「拒绝访问」，
而 cmd→python 这条在 41012/41016 上都已稳定跑通。

启动方式（脱离 DSH）：
  cmd.exe /c cd /d D:\\code\\dsh-zhishu-memory && python tools\\watchdog.py >> logs\\watchdog.out.log 2>&1
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LOGDIR = REPO / "logs"
LOGDIR.mkdir(parents=True, exist_ok=True)
STATE = REPO / "watchdog-state-python.json"
PY = sys.executable

FAIL_THRESHOLD = 3
MIN_RESTART_GAP = 300
MAX_RESTARTS_PER_DAY = 10
VERIFY_WAIT = 30
INTERVAL = 60

SERVICES = [
    {
        "name": "41012",
        "port": 41012,
        "health": "http://127.0.0.1:41012/health",
        "cmd": f'cmd.exe /c cd /d "{REPO}" && "{PY}" tools\\run_41012.py >> "{LOGDIR / "service-41012.out.log"}" 2>&1',
    },
    {
        "name": "41016",
        "port": 41016,
        "health": "http://127.0.0.1:41016/health",
        "cmd": f'cmd.exe /c cd /d "{REPO}" && "{PY}" tools\\run_41016.py >> "{LOGDIR / "service-41016.out.log"}" 2>&1',
    },
]


def log(msg: str) -> None:
    path = LOGDIR / f"watchdog-{datetime.now():%Y%m%d}.log"
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}\n"
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(line)
    print(line.rstrip(), flush=True)


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(st: dict) -> None:
    try:
        STATE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:
        log(f"STATE_SAVE_FAIL {exc}")


def probe(svc: dict) -> tuple[bool, str]:
    try:
        with socket.create_connection(("127.0.0.1", svc["port"]), timeout=3):
            pass
    except Exception:
        return False, "not_listening"
    try:
        with urllib.request.urlopen(svc["health"], timeout=8) as resp:
            if resp.status == 200:
                return True, "http_200"
            return False, f"http_{resp.status}"
    except Exception:
        return False, "health_fail"


def pid_alive(pid: int) -> bool:
    """进程是否还活着（STILL_ACTIVE=259）。"""
    if not pid:
        return False
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return False
    try:
        code = wt.DWORD()
        if k32.GetExitCodeProcess(h, ctypes.byref(code)):
            return code.value == 259
        return False
    finally:
        k32.CloseHandle(h)


def proc_name(pid: int) -> str:
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, int(pid))
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(1024)
        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value.rsplit("\\", 1)[-1]
        return ""
    finally:
        k32.CloseHandle(h)


class _PE32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


def proc_parent(pid: int) -> int:
    k32 = ctypes.windll.kernel32
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    if snap == -1:
        return 0
    try:
        e = _PE32W()
        e.dwSize = ctypes.sizeof(_PE32W)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            if int(e.th32ProcessID) == int(pid):
                return int(e.th32ParentProcessID)
            ok = k32.Process32NextW(snap, ctypes.byref(e))
        return 0
    finally:
        k32.CloseHandle(snap)


def listener_pid(port: int) -> int:
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=20).stdout
    except Exception:
        return 0
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[1].endswith(f":{port}") and parts[3] == "LISTENING":
            try:
                return int(parts[4])
            except Exception:
                continue
    return 0


def lifecycle_tail(service: str, pid: int) -> dict:
    """读 lifecycle-<service>.jsonl，判断这个 pid 是「自己死的」还是「被外面杀的」。"""
    res = {"records": 0, "has_start": False, "has_exit": False, "exit_code": None,
           "last_event": "", "reason": ""}
    path = LOGDIR / f"lifecycle-{service}.jsonl"
    if not pid or not path.exists():
        return res
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-500:]
    except Exception:
        return res
    for ln in lines:
        try:
            rec = json.loads(ln)
        except Exception:
            continue
        if int(rec.get("pid", -1)) != int(pid):
            continue
        res["records"] += 1
        ev = str(rec.get("event", ""))
        res["last_event"] = ev
        if ev == "start":
            res["has_start"] = True
        elif ev == "exit":
            res["has_exit"] = True
            res["exit_code"] = rec.get("exit_code")
        elif ev.startswith("uncaught") or ev in ("signal", "unraisable_exception"):
            res["reason"] = str(rec.get("reason", ""))[:300]
            if ev.startswith("uncaught"):
                res["has_exit"] = True
    return res


def wmi_launch(cmdline: str) -> tuple[int, int]:
    """通过 WMI 起进程，返回 (returnValue, 新进程 pid)；父进程是 WmiPrvSE，不是 DSH。

    2026-11-25：本机已无 wmic.exe（WinError 2）；pywin32 的 Dispatch 直调 Create 报
    'int' object is not callable。实测 `powershell -Command ([wmiclass]'Win32_Process').Create(...)`
    返回 0，故走这条路。用单引号包参数、内部单引号双写，避免引号被 cmd 吃掉。
    """
    literal = "'" + cmdline.replace("'", "''") + "'"
    ps = f"$r=([wmiclass]'Win32_Process').Create({literal}); \"$($r.ReturnValue)|$($r.ProcessId)\""
    out = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
        capture_output=True, text=True, timeout=90,
    )
    rc, pid = -1, 0
    for line in (out.stdout or "").strip().splitlines():
        line = line.strip()
        if "|" not in line:
            continue
        a, _, b = line.partition("|")
        try:
            rc, pid = int(a), int(b)
        except Exception:
            continue
        break
    if rc != 0:
        log(f"LAUNCH_FAIL rc={rc} stderr={(out.stderr or '').strip()[:300]}")
    return rc, pid


def tick(st: dict) -> None:
    today = f"{datetime.now():%Y%m%d}"
    if st.get("day") != today:
        st["day"] = today
        st["restartsToday"] = 0
        log("DAY_RESET 计数器归零")
    st.setdefault("services", {})

    for svc in SERVICES:
        key = svc["name"]
        entry = st["services"].setdefault(key, {"consecutiveFail": 0, "lastRestartAt": "2000-01-01T00:00:00"})

        ok, why = probe(svc)
        if ok:
            if entry["consecutiveFail"]:
                log(f"RESET {key} 之前连续失败 {entry['consecutiveFail']} 次，本轮恢复")
            entry["consecutiveFail"] = 0
            cur = listener_pid(svc["port"])
            if cur:
                if entry.get("lastPid") and entry["lastPid"] != cur:
                    log(f"PID_CHANGED {key} {entry['lastPid']} -> {cur}（不是我拉起的，有第三方在重启）")
                entry["lastPid"] = cur
            continue

        entry["consecutiveFail"] += 1
        log(f"PROBE_FAIL {key} reason={why} consecutive={entry['consecutiveFail']}/{FAIL_THRESHOLD}")
        if entry["consecutiveFail"] < FAIL_THRESHOLD:
            continue

        last = datetime.fromisoformat(entry["lastRestartAt"])
        gap = (datetime.now() - last).total_seconds()
        if gap < MIN_RESTART_GAP:
            log(f"RESTART_SKIP {key} 距上次拉起 {gap:.0f}s < {MIN_RESTART_GAP}s")
            continue
        if st["restartsToday"] >= MAX_RESTARTS_PER_DAY:
            log(f"ALERT {key} 今日已自动拉起 {st['restartsToday']} 次，达上限 {MAX_RESTARTS_PER_DAY}，停止自动拉起")
            continue

        log(f"DOWN {key} 连续失败 {entry['consecutiveFail']} 次，判死，开始 WMI 拉起")
        prev = int(entry.get("lastPid") or 0)
        if prev:
            info = lifecycle_tail(key, prev)
            if info["has_exit"]:
                log(f"DIED {key} pid={prev} exit_code={info['exit_code']} reason={info['reason'] or info['last_event']}（有生命周期记录，是自己退出的）")
            elif info["has_start"]:
                log(f"DIED {key} pid={prev} 有启动记录、无退出记录 → 被外部结束（TerminateProcess 不给退出码）")
            else:
                log(f"DIED {key} pid={prev} 无生命周期记录（该进程不是 run_41012 起的，或日志在别的文件）")
        else:
            log(f"DIED {key} 未知 pid（首次观测即已下线，无法判断死因）")
        rc, pid = wmi_launch(svc["cmd"])
        log(f"LAUNCH {key} rc={rc} launcher_pid={pid} via=WMI")
        st["restartsToday"] += 1
        entry["lastRestartAt"] = datetime.now().isoformat()
        save_state(st)

        deadline = datetime.now() + timedelta(seconds=VERIFY_WAIT)
        recovered = False
        while datetime.now() < deadline:
            time.sleep(3)
            ok2, _ = probe(svc)
            if ok2:
                recovered = True
                break
        if recovered:
            entry["consecutiveFail"] = 0
            newpid = listener_pid(svc["port"]) or pid
            entry["lastPid"] = newpid
            log(f"RECOVERED {key} pid={newpid} prev={prev or '未知'} 复核通过（端口在听且 /health=200）")
            par = proc_parent(newpid) if newpid else 0
            log(f"CHAIN {key} child={proc_name(newpid) if newpid else '?'} parent={proc_name(par) if par else '?'}")
            info2 = lifecycle_tail(key, newpid)
            log(f"LIFECYCLE {key} pid={newpid} records={info2['records']} started={'yes' if info2['has_start'] else 'no'}")
        else:
            log(f"ALERT {key} 拉起后 {VERIFY_WAIT}s 未通过复核")

    save_state(st)


def main() -> None:
    log(f"WATCHDOG_START pid={__import__('os').getpid()} interval={INTERVAL}s")
    st = load_state()
    while True:
        try:
            tick(st)
        except Exception as exc:
            log(f"TICK_ERR {type(exc).__name__}: {exc}")
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
