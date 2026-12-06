#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 mem.llm_vendor.api_key 的明文迁到 api_key_enc（加密），或回滚。

用法（容器内，/app 为工作目录）：
    python tools/encrypt_vendor_keys.py            # 加密回填，幂等
    python tools/encrypt_vendor_keys.py --rollback # 解密回写 api_key（回滚用）

只打印计数，不打印任何密钥本体。
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import psycopg  # v3
except ImportError:  # pragma: no cover
    import psycopg2 as psycopg  # type: ignore

from app.config import MEM_DSN
from app import apikey_crypto


def _conn():
    return psycopg.connect(MEM_DSN, connect_timeout=8)


def encrypt_backfill() -> None:
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute(
                "select id, api_key, coalesce(api_key_enc,'') from mem.llm_vendor "
                "where coalesce(api_key,'') <> '' and coalesce(api_key_enc,'') = ''"
            )
            rows = cur.fetchall()
            done = 0
            for vid, plain, _ in rows:
                enc = apikey_crypto.encrypt(plain)
                cur.execute(
                    "update mem.llm_vendor set api_key_enc=%s, api_key='', updated_at=now() "
                    "where id=%s",
                    (enc, vid),
                )
                done += 1
            c.commit()
            print(f"encrypt ok: {done} 行已加密（共发现 {len(rows)} 行待处理）")


def rollback() -> None:
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute(
                "select id, api_key_enc from mem.llm_vendor "
                "where coalesce(api_key_enc,'') <> ''"
            )
            rows = cur.fetchall()
            done, failed = 0, 0
            for vid, enc in rows:
                plain = apikey_crypto.decrypt(enc)
                if not plain:
                    failed += 1
                    continue
                cur.execute(
                    "update mem.llm_vendor set api_key=%s, api_key_enc='', updated_at=now() "
                    "where id=%s",
                    (plain, vid),
                )
                done += 1
            c.commit()
            print(f"rollback ok: {done} 行已解回明文，{failed} 行解密失败（需人工处理）")


if __name__ == "__main__":
    if "--rollback" in sys.argv:
        rollback()
    else:
        encrypt_backfill()
