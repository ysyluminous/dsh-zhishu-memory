"""进程生命周期落盘：启动时刻、退出时刻、退出码、未捕获异常。

为什么需要：2026-11-25 用户/复盘 41012 反复静默死亡——service-41012.out.log
里只有一行 env 配置，没有任何 traceback，死了也查不出死因。

本模块做四件事，全部写进 logs/lifecycle-<service>.jsonl（一行一个 JSON）：
  1. start        进程启动时刻、pid、父进程、cwd、argv、关键 env
  2. uncaught_*   未捕获异常（主线程 / 子线程 / 不可抛出异常），带 traceback
  3. signal       收到 SIGINT/SIGTERM/SIGBREAK 的时刻与信号名
  4. exit         退出时刻与退出码

硬杀（TerminateProcess / 任务管理器结束进程）不会产生 exit 记录，这是操作系统限制：
非父进程拿不到退出码。这种情况由看门狗在探测到 DOWN 时补记一条「无退出记录」，
两者合起来才完整——「有记录」= 自己崩的，「无记录」= 被外面杀的。
"""
from __future__ import annotations

import atexit
import ctypes
import ctypes.wintypes as wt
import datetime
import faulthandler
import json
import os
import signal
import sys
import threading
import traceback
from pathlib import Path

_STATE = {"service": "", "logdir": None, "exit_code": None, "closed": False}
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="milliseconds")


def _proc_name(pid: int) -> str:
    try:
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not h:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wt.DWORD(1024)
            if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return os.path.basename(buf.value)
            return ""
        finally:
            k32.CloseHandle(h)
    except Exception:
        return ""


def _write(event: str, **kw) -> dict:
    rec = {"at": _now(), "event": event, "service": _STATE["service"], "pid": os.getpid()}
    rec.update(kw)
    logdir = _STATE["logdir"]
    if logdir is not None:
        try:
            with open(Path(logdir) / f"lifecycle-{_STATE['service']}.jsonl", "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                fh.flush()
        except Exception:
            pass
    print(f"[lifecycle] {event} pid={rec['pid']} {kw.get('reason', '')}".rstrip(), flush=True)
    return rec


def record_exit(code) -> None:
    """记录退出码；由启动器在 run.py 返回或抛出 SystemExit 后调用。"""
    if _STATE["closed"]:
        return
    _STATE["closed"] = True
    _STATE["exit_code"] = code
    _write("exit", exit_code=code, uptime_s=None)


def install(service: str, logdir: str | os.PathLike | None = None) -> None:
    _STATE["service"] = service
    _STATE["logdir"] = Path(logdir) if logdir else Path(__file__).resolve().parents[1] / "logs"
    _STATE["logdir"].mkdir(parents=True, exist_ok=True)

    # 段错误/abort 这类硬崩，先开 faulthandler 留一份原生栈
    try:
        _fh = open(Path(_STATE["logdir"]) / f"fault-{service}.log", "a", encoding="utf-8")
        faulthandler.enable(_fh, all_threads=True)
        _STATE["faulthandler_file"] = _fh
    except Exception:
        pass

    ppid = os.getppid()
    _write(
        "start",
        ppid=ppid,
        parent=_proc_name(ppid),
        cwd=os.getcwd(),
        argv=sys.argv,
        python=sys.version.split()[0],
        env={k: os.environ.get(k, "") for k in ("SERVICE_ENV", "MEM_SERVICE_ENV", "PORT", "HOST", "MEM_ENV_FILE")},
    )

    orig_hook = sys.excepthook

    def _excepthook(exc_type, exc, tb):
        _write(
            "uncaught_exception",
            reason=f"{exc_type.__name__}: {exc}",
            exc_type=exc_type.__name__,
            message=str(exc)[:2000],
            traceback="".join(traceback.format_exception(exc_type, exc, tb))[:8000],
            exit_code=1,
        )
        _STATE["exit_code"] = 1
        orig_hook(exc_type, exc, tb)

    sys.excepthook = _excepthook

    def _thread_hook(args):
        _write(
            "uncaught_thread_exception",
            reason=f"{args.exc_type.__name__}: {args.exc_value}",
            thread=getattr(args.thread, "name", ""),
            traceback="".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))[:8000],
        )

    threading.excepthook = _thread_hook

    def _unraisable(args):
        _write("unraisable_exception", reason=f"{args.exc_type.__name__}: {args.exc_value}")

    sys.unraisablehook = _unraisable

    def _sig(signum, frame):
        _write("signal", reason=signal.Signals(signum).name, signum=int(signum))
        _STATE["exit_code"] = -int(signum)
        signal.signal(signum, signal.SIG_DFL)
        os.kill(os.getpid(), signum)

    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        sig = getattr(signal, name, None)
        if sig is not None:
            try:
                signal.signal(sig, _sig)
            except Exception:
                pass

    def _atexit():
        if not _STATE["closed"]:
            _STATE["closed"] = True
            _write("exit", exit_code=_STATE["exit_code"], note="atexit")

    atexit.register(_atexit)
