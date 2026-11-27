"""容器内文件指纹：原始 sha256 + 行尾归一后的 sha256（用于「从 git 重建」比对）。

用法（容器内）：python /tmp/hash_probe.py /app/app/service.py ...
"""
from __future__ import annotations

import hashlib
import pathlib
import sys

for path in sys.argv[1:]:
    p = pathlib.Path(path)
    raw = p.read_bytes()
    norm = raw.replace(b"\r\n", b"\n")
    print(
        hashlib.sha256(raw).hexdigest()[:16],
        hashlib.sha256(norm).hexdigest()[:16],
        "CRLF" if b"\r\n" in raw else "LF",
        path,
    )
