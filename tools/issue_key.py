"""签发一把记忆服务 key：生成 → 落盘 → 入库，**永不把值打到屏幕上**。

为什么不用 tools/make_key.py（2026-11-27）：make_key.py 把明文 print 到 stdout，
在本机等于把值写进会话输出（11-26 就是这么泄的）。这里的顺序与落盘规则按 #604：

    1) 生成（zm_ + token_urlsafe(30) = 43 字节，与现有三把同规格）
    2) 先落盘 .secrets/keys/<file>.key：无 BOM、无 CRLF、无尾换行；只给当前用户读
    3) 再入库 mem.api_key（name / user_id / created_at）
    4) 只打印 name / sha8 / 字节数 / 路径 / created_at —— 值不回显

用法：
    python tools/issue_key.py --name dsh-bridge/plugin/20261127 \
        --out D:\\code\\dsh-zhishu-memory\\.secrets\\keys\\dsh-bridge.key
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import secrets
import subprocess
import sys

import psycopg

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from app.config import MEM_DSN  # noqa: E402


def harden(path: pathlib.Path) -> str:
    """Windows：去掉继承，只留当前用户可读。

    2026-11-27 实测：一条 icacls 里同时写 /inheritance:r + /grant:r + /remove:g 会报 rc=87
    （参数非法），而且失败时文件仍是 Everyone FullControl —— 所以分两步、并回读验证。
    """
    if os.name != "nt":
        path.chmod(0o600)
        return "chmod 600"
    user = os.environ.get("USERNAME", "")
    steps = [
        f'icacls "{path}" /inheritance:r',
        f'icacls "{path}" /grant:r "{user}:(R)"',
    ]
    for step in steps:
        done = subprocess.run(["cmd", "/c", step], capture_output=True, text=True)
        if done.returncode != 0:
            return f"icacls FAIL rc={done.returncode} step={step}"
    try:
        acl = path.stat()
        out = subprocess.run(["cmd", "/c", f'icacls "{path}"'], capture_output=True, text=True).stdout
    except OSError as exc:
        return f"icacls readback error {exc}"
    if "Everyone" in out or "BUILTIN\\Users" in out:
        return "icacls 回读仍有 Everyone/Users，未收口"
    return "icacls ok (仅当前用户)"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True, help="库里登记名（ASCII，建议 bot/用途/日期）")
    ap.add_argument("--out", required=True, help="明文落盘路径")
    ap.add_argument("--user", default="owner")
    ap.add_argument("--dry-run", action="store_true", help="只检查不写")
    args = ap.parse_args()

    out = pathlib.Path(args.out)
    if out.exists():
        print(f"REFUSE 目标文件已存在：{out}（要重发先显式改名，不覆盖旧文件）")
        return 2

    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute("select name from mem.api_key where name = %s", (args.name,))
            if cur.fetchone():
                print(f"REFUSE 名字已存在：{args.name}（一 key 一个名字，不覆盖）")
                return 2

    key = "zm_" + secrets.token_urlsafe(30)
    digest = hashlib.sha256(key.encode()).hexdigest()
    sha8 = digest[:8]
    payload = key.encode("utf-8")
    print(f"plan name={args.name} sha8={sha8} bytes={len(payload)} path={out}")
    if args.dry_run:
        print("DRY-RUN 未写文件、未入库")
        return 0

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(payload)                      # 不加换行、不加 BOM
    head = out.read_bytes()[:3]
    raw = out.read_bytes()
    checks = {
        "bytes": len(raw),
        "no_bom": head != b"\xef\xbb\xbf",
        "no_crlf": b"\r" not in raw and b"\n" not in raw,
        "readable": out.read_bytes() == payload,
    }
    print("file " + json.dumps(checks, ensure_ascii=False))
    print("acl  " + harden(out))
    if not (checks["no_bom"] and checks["no_crlf"] and checks["readable"]):
        print("FAIL 落盘校验没过，未入库（文件留在原处待处理）")
        return 3

    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute(
                "insert into mem.api_key (key_hash, user_id, name) values (%s,%s,%s) returning created_at",
                (digest, args.user, args.name),
            )
            created = cur.fetchone()[0]
        c.commit()
    print(f"OK created_at={created} name={args.name} sha8={sha8} path={out} bytes={len(payload)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
