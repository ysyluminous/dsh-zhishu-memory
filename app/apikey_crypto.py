"""API key 静态加密（mem.llm_vendor.api_key_enc）。

背景（2026-12-05，A1）：`mem.llm_vendor.api_key` 此前是**明文入库**（org_supply.py
自述「明文入库 MVP」）。出口虽已掩码，但库内是明文，等于没防。本模块把密钥
在入库前加密，全链路（库 / 日志 / 响应）只出现密文或掩码。

密钥来源（二选一，优先级从上到下）：
  1. 环境变量 `MEM_APIKEY_KEY`：url-safe base64 的 32 字节 Fernet key；
  2. 数据目录下的 `secrets/apikey.key`（首次自动生成，0600，不打印、不进 git）。

密文带 `enc:v1:` 前缀，便于和迁移前的明文区分；`decrypt()` 对无前缀的旧值
按明文透传（仅用于迁移期兼容，迁移完成后库里不再有明文）。

纪律：本模块任何函数都不得把明文写进日志；调用方只允许拿 `mask_key()` 的结果外显。
"""
from __future__ import annotations

import os
import pathlib

from cryptography.fernet import Fernet, InvalidToken

from .config import DATA_DIR

PREFIX = "enc:v1:"

_fernet: Fernet | None = None


def _key_path() -> pathlib.Path:
    return pathlib.Path(DATA_DIR) / "secrets" / "apikey.key"


def _load_key() -> bytes:
    env = (os.getenv("MEM_APIKEY_KEY") or "").strip()
    if env:
        return env.encode("ascii")
    p = _key_path()
    if p.exists():
        return p.read_text(encoding="ascii").strip().encode("ascii")
    p.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    raw = Fernet.generate_key()
    p.write_text(raw.decode("ascii"), encoding="ascii")
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass
    return raw


def _f() -> Fernet:
    global _fernet
    if _fernet is None:
        _fernet = Fernet(_load_key())
    return _fernet


def encrypt(plain: str) -> str:
    """明文 → 带前缀密文；空值返回空串。"""
    if not plain:
        return ""
    return PREFIX + _f().encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt(token: str) -> str:
    """密文 → 明文；无前缀的旧明文按原样返回（迁移期兼容）。"""
    if not token:
        return ""
    if token.startswith(PREFIX):
        try:
            return _f().decrypt(token[len(PREFIX):].encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError):
            return ""
    return token


def is_encrypted(token: str) -> bool:
    return bool(token) and token.startswith(PREFIX)


def mask_key(key: str) -> str:
    """给面板 / 日志用的稳定掩码，绝不回显本体。"""
    k = (key or "").strip()
    if not k:
        return ""
    if len(k) <= 8:
        return "****"
    return f"{k[:3]}****{k[-4:]}"


def key_status() -> dict:
    env = bool((os.getenv("MEM_APIKEY_KEY") or "").strip())
    p = _key_path()
    return {
        "source": "env" if env else ("file" if p.exists() else "none"),
        "path": str(p),
        "file_exists": p.exists(),
    }
