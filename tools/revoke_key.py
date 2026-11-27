"""吊销一把 key：把行改名加作废标记，保留审计链（不删数据）。

为什么改名而不是 DELETE（2026-11-27  #604）：
    库里只存 hash，明文没落盘时这把 key 本来就不可用；删掉会让「它曾经存在、何时作废」
    这条审计链断掉。改名后名字里带作废日期与原因，审计一查就看到。

用法：
    python tools/revoke_key.py --name dsh-bridge/plugin/20261126 --reason 明文未落盘

注意：改名**不会**让旧 hash 失效；真正让 key 失效的是「明文失传」或删行。
要硬失效，加 --delete（会打印提示并要求确认串）。
"""
from __future__ import annotations

import argparse
import pathlib
import sys
import time

import psycopg

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from app.config import MEM_DSN  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--reason", required=True)
    ap.add_argument("--delete", action="store_true", help="硬删行（不可回滚，需谨慎）")
    ap.add_argument("--confirm", default="", help='硬删时须传 "DELETE-<name>"')
    args = ap.parse_args()

    today = time.strftime("%Y-%m-%d")
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute("select name, key_hash, user_id, created_at, last_used_at from mem.api_key where name = %s",
                        (args.name,))
            row = cur.fetchone()
            if not row:
                print(f"NOTFOUND {args.name}")
                return 2
            name, key_hash, user_id, created, last_used = row
            sha8 = key_hash[:8]
            if args.delete:
                if args.confirm != f"DELETE-{args.name}":
                    print(f'REFUSE 硬删需 --confirm "DELETE-{args.name}"')
                    return 3
                cur.execute("delete from mem.api_key where name = %s", (args.name,))
                c.commit()
                print(f"DELETED name={name} sha8={sha8}（行已删除，作废原因：{args.reason}）")
                return 0
            new_name = f"{name} [revoked {today} · {args.reason}]"
            cur.execute("update mem.api_key set name = %s where name = %s", (new_name, name))
        c.commit()
    print(f"REVOKED {name} -> {new_name} sha8={sha8} user={user_id} "
          f"created={created} last_used={last_used}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
