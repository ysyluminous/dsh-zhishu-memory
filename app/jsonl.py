"""JSONL / 文本语料的统一读取入口（WO-F1，2026-11-28）。

起因：`data/issues/issues.jsonl` 末尾被并发写插进非 UTF-8 字节，`read_text(encoding="utf-8")`
直接抛 UnicodeDecodeError，`remember` 的 issue.ok 变 false，第二天没人知道为什么挂不上事项。

规矩：读语料一律走这里 —— 按字节读、`errors="replace"` 解码，坏字节只伤那一行；
出问题的行数和文件名落到 `logs/jsonl-read.log`，只追加、限量、绝不抛。
"""
from __future__ import annotations

import json
import os
import pathlib
import threading
import time

_ROOT = pathlib.Path(__file__).resolve().parents[1]
LOG_PATH = _ROOT / "logs" / "jsonl-read.log"
_LOG_MAX_BYTES = 2_000_000


def _ts() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def log_read_error(path: pathlib.Path, kind: str, detail: str) -> None:
    """语料读取异常落一行日志。记录轨不得把主路径带崩，所以整体 try/except。"""
    if not enabled():
        return
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        if LOG_PATH.exists() and LOG_PATH.stat().st_size > _LOG_MAX_BYTES:
            LOG_PATH.write_text("", encoding="utf-8", errors="replace")
        with LOG_PATH.open("a", encoding="utf-8", errors="replace") as fh:
            fh.write(f"{_ts()}\t{kind}\t{path.name}\t{detail}\n")
    except Exception:
        pass


def lines(path: pathlib.Path) -> list[str]:
    """按行返回文本；文件不存在给空表。坏字节按替换字符处理并记日志。"""
    if not path.exists():
        return []
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    bad = text.count("\ufffd")
    if bad:
        log_read_error(path, "decode-replace", f"bytes={len(raw)} replacement_chars={bad}")
    return text.splitlines()


def records(path: pathlib.Path) -> list[dict]:
    """逐行 json.loads，解析不了的行跳过并计数。"""
    out: list[dict] = []
    bad = 0
    for line in lines(path):
        if not line.strip():
            continue
        try:
            parsed = json.loads(line)
        except Exception:
            bad += 1
            continue
        if isinstance(parsed, dict):
            out.append(parsed)
        else:
            bad += 1
    if bad:
        log_read_error(path, "skip-line", f"skipped={bad} lines_unparseable")
    return out



# 2026-12-09（P0-C L3）：跨请求进程内缓存，键 = (st_mtime_ns, st_size) 双键。
# 容器读 bind mount 单次 600-800ms，gate 每请求重读 issues 4MB+links 0.6MB+rules 1.4MB；
# 文件没变就复用，变了自动重读。写端 append/rewrite 后调 invalidate_jsonl_cache
# 主动失效（双键是兜底，失效是双保险）。begin_request 的请求内复用语义保留：
# 请求缓存清空后下一次读先查这里，命中即跨请求复用。
_CACHE: dict[str, tuple[int, int, list[dict]]] = {}
_CACHE_LOCK = threading.Lock()


def cached_records(path: pathlib.Path) -> list[dict]:
    """records() 的跨请求缓存版：键 = (st_mtime_ns, st_size)。"""
    key = str(path)
    try:
        st = path.stat()
        sig = (st.st_mtime_ns, st.st_size)
    except OSError:
        with _CACHE_LOCK:
            _CACHE.pop(key, None)
        return []
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit is not None and (hit[0], hit[1]) == sig:
            return hit[2]
    out = records(path)
    with _CACHE_LOCK:
        _CACHE[key] = (sig[0], sig[1], out)
    return out


def invalidate_jsonl_cache(path: pathlib.Path | None = None) -> None:
    """写端主动失效：给 path 只失效那一个；None 清全部。"""
    with _CACHE_LOCK:
        if path is None:
            _CACHE.clear()
        else:
            _CACHE.pop(str(path), None)


def append(path: pathlib.Path, rec: dict) -> None:
    """追加一行 JSON；编码兜底，写不出就记日志（不抛）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("a", encoding="utf-8", errors="replace") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as exc:
        log_read_error(path, "append-fail", f"{type(exc).__name__}: {exc}")
        raise


def tail(path: pathlib.Path, limit: int) -> list[str]:
    """取末尾若干行（审计类读取用）。"""
    return lines(path)[-limit:]


def size_bytes() -> int:
    try:
        return LOG_PATH.stat().st_size if LOG_PATH.exists() else 0
    except OSError:
        return 0


def enabled() -> bool:
    """日志开关：JSONL_READ_LOG=0 时不落盘。"""
    return os.getenv("JSONL_READ_LOG", "1") != "0"
