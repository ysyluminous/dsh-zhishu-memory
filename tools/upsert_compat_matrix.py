#!/usr/bin/env python3
"""把兼容矩阵落库到 mem.doc（t-20261202-4ff387 产物）。

用法：python tools/upsert_compat_matrix.py [--dry-run]
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402

from app.config import MEM_DSN  # noqa: E402

PATH = "projects/role-opening-protocol-compat-matrix-v1.md"
TITLE = "角色开场协议兼容矩阵 v1（catpaw/pi/workbuddy 三通道实测）"
SRC = ROOT / "tmp" / "compat-matrix.md"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    body = SRC.read_text(encoding="utf-8")
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    print(f"源文件 {SRC}  {len(body)} 字符  sha256={digest[:12]}")
    if args.dry_run:
        print("[dry-run] 未写库")
        return 0

    sql = """insert into mem.doc (path, kind, title, body, hash, updated_at, user_id)
             values (%s,'spec',%s,%s,%s,now(),'owner')
             on conflict (path) do update set
               body=excluded.body, title=excluded.title, hash=excluded.hash,
               kind=excluded.kind, updated_at=now()"""
    with psycopg.connect(MEM_DSN, connect_timeout=15) as c:
        with c.cursor() as cur:
            cur.execute(sql, (PATH, TITLE, body, digest))
            cur.execute("select path, kind, length(body), updated_at from mem.doc where path=%s", (PATH,))
            print("落库结果:", cur.fetchone())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
