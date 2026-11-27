"""启动台账：容器形态下由服务自己往 lifecycle-41012.jsonl 写一行 start。

为什么有它（2026-11-27 定）：41012 换成 compose 容器之后，不再走
`tools/run_41012.py`（宿主形态才有 lifecycle_hooks），于是 `logs/lifecycle-41012.jsonl`
停在 2026-11-26T17:32 —— 台账因为换了运行形态就断档了。这里让服务自己写，
宿主形态不动（那份由 lifecycle_hooks 写，避免同一形态写两行）。

字段口径（与宿主形态保持同一份文件、同一套字段，只多 form/container/image/code_sha）：
    at / event=start / service / pid / form=container / container / image / db / code_sha
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import socket
import time

from .config import BIND_IN_CONTAINER, CONTAINER_NAME, DB_LABEL, IMAGE_TAG

BASE = pathlib.Path(__file__).resolve().parents[1]
LIFECYCLE = BASE / "logs" / "lifecycle-41012.jsonl"


def code_fingerprint() -> str:
    """app/*.py 与 run.py 的稳定指纹（sha256 前 16）。

    镜像 tag 会被人改来改去，代码指纹不会：任何一行台账都能对上「当时跑的是哪版代码」。
    """
    digest = hashlib.sha256()
    paths = sorted((BASE / "app").glob("*.py"))
    run_py = BASE / "run.py"
    if run_py.exists():
        paths.append(run_py)
    for path in paths:
        try:
            data = path.read_bytes()
        except OSError:
            continue
        digest.update(path.name.encode())
        digest.update(str(len(data)).encode())
        digest.update(data)
    return digest.hexdigest()[:16]


def record_container_start(extra: dict | None = None) -> dict | None:
    """容器形态启动时写一行；不是容器就什么都不做（宿主由 run_41012 写）。

    任何异常都吞掉：台账写不动绝不能拦住服务启动。
    """
    if not BIND_IN_CONTAINER:
        return None
    record = {
        "at": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "event": "start",
        "service": "41012",
        "pid": os.getpid(),
        "form": "container",
        "container": CONTAINER_NAME or socket.gethostname(),
        "image": IMAGE_TAG or "unlabeled",
        "db": DB_LABEL or "unlabeled",
        "code_sha": code_fingerprint(),
    }
    if extra:
        record.update(extra)
    try:
        LIFECYCLE.parent.mkdir(parents=True, exist_ok=True)
        with LIFECYCLE.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        return record
    return record
