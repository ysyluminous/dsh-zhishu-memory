"""服务日志：可开关、可定级、按大小轮转、按时间自动清理。

为什么需要它（2026-11-20）：mem-float 是用 `cmd /c start /b <python> run.py` 加上
`stdio: 'ignore'` 拉起服务的，stdout/stderr 直接进黑洞——所以 11-20 凌晨 /gate
连续 5 次 500，日志里一条 traceback 都没有，事后只能靠猜。uvicorn 的默认 handler
全部指向 stderr，等于没写。这里把它改成显式文件：

    ~/.dsh/zhishu-memory/logs/service.log      服务全部日志（按 logLevel 过滤）
    ~/.dsh/zhishu-memory/logs/gate-error.log   门禁失败专用（总保留，便于事后定位）

三个旋钮（面板「服务」区，也可直接写 settings.json）：

    logEnabled   总开关。平时关掉不写；出问题打开重启即可。
    logLevel     error / warn / info / debug，低于该级别的直接不落盘。
    logKeepDays  超过 N 天的日志文件自动删除（启动时 + 每小时）。
    logMaxMB     单个文件超过 N MB 自动轮转，最多保留 3 个分片。

设计取向：默认 **只开 error/warn**、保留 7 天、单文件 10MB。这样平时几乎不产
日志，真出事时把 logLevel 调到 info/debug 重启，查完再关回去。
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_DIR = Path(os.path.expanduser("~")) / ".dsh" / "zhishu-memory" / "logs"
SETTINGS = Path.home() / ".dsh" / "zhishu-memory" / "settings.json"

_LEVELS = {
    "error": logging.ERROR,
    "warn": logging.WARNING,
    "warning": logging.WARNING,
    "info": logging.INFO,
    "debug": logging.DEBUG,
}
_FORMAT = "%(asctime)s %(levelname)-7s %(name)s | %(message)s"


def _raw(key: str):
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8-sig"))
    except Exception:
        return None
    return data.get(key) if isinstance(data, dict) else None


def _bool(key: str, default: bool) -> bool:
    value = _raw(key)
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "on", "yes")
    return default


def _int(key: str, default: int, lo: int, hi: int) -> int:
    try:
        value = int(_raw(key) or default)
    except (TypeError, ValueError):
        return default
    return max(lo, min(value, hi))


def settings() -> dict:
    """当前生效的日志配置（也给 /console 或排障脚本看）。"""
    level_name = str(_raw("logLevel") or "warn").strip().lower()
    return {
        "enabled": _bool("logEnabled", True),
        "level": level_name if level_name in _LEVELS else "warn",
        "keepDays": _int("logKeepDays", 7, 1, 90),
        "maxMB": _int("logMaxMB", 10, 1, 200),
        # 2026-11-26 定：访问日志默认开。一直关着，「有没有外来访问」就只能拿
        # 「没看到异常」当证据——那不是证据。它单独一个文件 + 独立 INFO 级别，
        # 不受 logLevel=warn 影响，也照样按 maxMB 轮转。
        "access": _bool("logAccess", True),
    }


def _handler(path: Path, level: int, max_mb: int) -> RotatingFileHandler:
    handler = RotatingFileHandler(
        path, maxBytes=max_mb * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter(_FORMAT))
    return handler


def configure() -> dict:
    """把 root logger 接到文件；返回生效的配置，便于启动横幅打一行。"""
    cfg = settings()
    if not cfg["enabled"]:
        # 关掉时不挂任何 handler：日志调用变成空操作，不再白白格式化字符串。
        logging.disable(logging.CRITICAL)
        return cfg
    logging.disable(logging.NOTSET)
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        level = _LEVELS[cfg["level"]]
        root = logging.getLogger()
        root.setLevel(level)
        if not any(isinstance(h, RotatingFileHandler) and
                   getattr(h, "baseFilename", "").endswith("service.log")
                   for h in root.handlers):
            root.addHandler(_handler(LOG_DIR / "service.log", level, cfg["maxMB"]))
        # uvicorn 自己的 logger 默认不向 root 冒泡，单独接一下，否则启动/异常都看不到。
        for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "dsh-zhishu-memory.gate"):
            lg = logging.getLogger(name)
            lg.setLevel(level)
            if name != "dsh-zhishu-memory.gate":
                lg.propagate = True
        # 访问日志单独一条腿：root 是 warn 时它会被吞掉，所以自己挂 handler、自己定 INFO。
        if cfg.get("access"):
            acc = logging.getLogger("uvicorn.access")
            acc.setLevel(logging.INFO)
            acc.propagate = False
            if not any(getattr(h, "baseFilename", "").endswith("access.log") for h in acc.handlers):
                acc.addHandler(_handler(LOG_DIR / "access.log", logging.INFO, cfg["maxMB"]))
    except Exception as exc:  # 日志装不上绝不能拖垮服务
        print(f"[logging] setup failed: {exc}", flush=True)
    return cfg


def gate_handler() -> RotatingFileHandler | None:
    """门禁错误专用 handler；总开关关掉时返回 None（调用方就不挂）。"""
    cfg = settings()
    if not cfg["enabled"]:
        return None
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        return _handler(LOG_DIR / "gate-error.log", logging.ERROR, cfg["maxMB"])
    except Exception:
        return None


def prune(now: float | None = None) -> list[str]:
    """删除超过 logKeepDays 的日志分片；返回被删的文件名。"""
    cfg = settings()
    if not cfg["enabled"]:
        return []
    cutoff = (now or time.time()) - cfg["keepDays"] * 86400
    removed: list[str] = []
    try:
        for path in LOG_DIR.glob("*.log*"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
                    removed.append(path.name)
            except OSError:
                continue
    except Exception:
        return removed
    return removed


def start_janitor(interval_seconds: int = 3600) -> None:
    """后台每小时清理一次；daemon 线程，不阻止进程退出。"""
    def loop() -> None:
        while True:
            time.sleep(interval_seconds)
            try:
                removed = prune()
                if removed:
                    logging.getLogger("dsh-zhishu-memory.logs").info(
                        "pruned old logs: %s", ", ".join(removed)
                    )
            except Exception:
                pass

    threading.Thread(target=loop, name="log-janitor", daemon=True).start()
