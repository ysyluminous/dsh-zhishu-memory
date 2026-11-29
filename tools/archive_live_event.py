#!/usr/bin/env python3
"""把 mem.live_event 里「已对账且 conv_message 里有同一份投影」的行搬进 mem.live_event_archive。

背景（2026-11-28 巡检，tools/_night_inventory_4.sql）：
  /ingest 逐条全文写 mem.live_event；backfill_conv_message.py 回填后打上 reconciled_at。
  代码里所有读取路径都带 `reconciled_at is null`（service.py:1822、1824、2116），
  已对账的行不再被任何接口读取，只剩占空间：79,468 行 / 232MB 堆 / 26MB 索引。

安全边界：
  1) 只搬 reconciled_at is not null 且 created_at 早于 --older-days（默认 7 天）的行；
  2) 只搬在 conv_message 里能按 conversation_id+seq+role+content_hash 找到同一份投影的行；
     找不到投影的一律留在 live_event，绝不删（本次 2,505 行）；
  3) 每批一个事务：insert into archive -> 核对行数 -> delete；对不上整批回滚；
  4) 不 TRUNCATE、不 DROP；恢复用 --restore 把行搬回 live_event。

用法：
  python tools/archive_live_event.py                 # 干跑，只报数字
  python tools/archive_live_event.py --apply         # 真搬，批次 5000
  python tools/archive_live_event.py --apply --batch 2000 --out docs/ops/archive-live-event.json
  python tools/archive_live_event.py --restore --apply   # 把归档行搬回 live_event
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import psycopg

REPO = Path(__file__).resolve().parents[1]

CREATE_ARCHIVE = """
create table if not exists mem.live_event_archive (
    like mem.live_event including defaults,
    archived_at timestamptz not null default now()
);
create index if not exists live_event_archive_conv_idx
    on mem.live_event_archive (conversation_id, created_at);
create index if not exists live_event_archive_archived_idx
    on mem.live_event_archive (archived_at);
"""

COLUMNS = ("id", "event_id", "source", "conversation_id", "seq", "role", "text",
           "content_hash", "created_at", "received_at", "reconciled_at", "meta")

# 候选：已对账 + 够老 + conv_message 里有同一份投影
CANDIDATE_WHERE = """
    l.reconciled_at is not null
    and l.created_at < now() - (%s || ' days')::interval
    and exists (
        select 1 from mem.conv_message m
        where m.conversation_id = l.conversation_id
          and m.seq = l.seq and m.role = l.role
          and m.content_hash = l.content_hash
    )
"""


def _load_dsn() -> str:
    dsn = os.getenv("MEM_DSN")
    if dsn:
        return dsn
    env_file = Path(os.getenv("MEM_ENV_FILE") or (REPO / ".env"))
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            if line.startswith("MEM_DSN="):
                return line.split("=", 1)[1].strip()
    raise SystemExit("找不到 MEM_DSN：先设环境变量或 .env")


def _has_archive(cur) -> bool:
    cur.execute("select to_regclass('mem.live_event_archive')")
    return cur.fetchone()[0] is not None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真写库；默认干跑")
    ap.add_argument("--restore", action="store_true", help="把归档行搬回 live_event")
    ap.add_argument("--older-days", type=int, default=7, help="只搬这么老的对账行")
    ap.add_argument("--batch", type=int, default=5000, help="每批行数")
    ap.add_argument("--out", default="", help="结果 JSON 落盘路径（相对仓库根）")
    args = ap.parse_args()

    cols = ", ".join(COLUMNS)
    with psycopg.connect(_load_dsn()) as c:
        with c.cursor() as cur:
            if args.restore:
                if not _has_archive(cur):
                    print("没有 mem.live_event_archive，无需恢复")
                    return 0
                cur.execute("select count(*) from mem.live_event_archive")
                n = cur.fetchone()[0]
                if not args.apply:
                    print(f"[干跑] 归档表 {n} 行；加 --apply 才搬回 live_event")
                    return 0
                cur.execute(f"""insert into mem.live_event ({cols})
                                select {cols} from mem.live_event_archive
                                on conflict (id) do nothing""")
                moved = cur.rowcount
                cur.execute("delete from mem.live_event_archive")
                c.commit()
                print(f"[恢复] 搬回 {moved} 行，归档表清空")
                return 0

            cur.execute(f"""select count(*), coalesce(sum(octet_length(text)),0)
                            from mem.live_event where reconciled_at is not null""")
            rec_rows, rec_text = cur.fetchone()
            cur.execute(f"""select l.id from mem.live_event l
                            where {CANDIDATE_WHERE} order by l.created_at""",
                        (str(args.older_days),))
            ids = [r[0] for r in cur.fetchall()]
            print(f"已对账 {rec_rows} 行 / {rec_text/1048576:.1f} MB 文本；"
                  f"候选（够 {args.older_days} 天且有投影）{len(ids)} 行")
            print(f"留在 live_event：未对账 + 无投影 = {rec_rows - len(ids)} 行")
            if not ids:
                print("没有可归档的行")
                return 0
            if not args.apply:
                print("[干跑] 未写库。加 --apply 才搬")
                return 0

            cur.execute(CREATE_ARCHIVE)
            c.commit()

            total = 0
            for i in range(0, len(ids), args.batch):
                chunk = ids[i:i + args.batch]
                # 事务内：搬 → 核对 → 删；核对不上整批回滚
                cur.execute(f"""insert into mem.live_event_archive ({cols}, archived_at)
                                select {cols}, now() from mem.live_event l
                                where l.id = any(%s)""", (chunk,))
                ins = cur.rowcount
                if ins != len(chunk):
                    c.rollback()
                    print(f"[中止] 批次 {i//args.batch + 1} 插入 {ins} != 取出 {len(chunk)}，已回滚")
                    return 1
                cur.execute("delete from mem.live_event where id = any(%s)", (chunk,))
                if cur.rowcount != len(chunk):
                    c.rollback()
                    print(f"[中止] 批次 {i//args.batch + 1} 删除 {cur.rowcount} != {len(chunk)}，已回滚")
                    return 1
                c.commit()
                total += ins
                print(f"  批次 {i//args.batch + 1}: 搬 {ins} 行（累计 {total}）")

            cur.execute("""select count(*), count(*) filter (where reconciled_at is null),
                                  pg_size_pretty(pg_total_relation_size('mem.live_event'))
                           from mem.live_event""")
            left, pend, sz_live = cur.fetchone()
            cur.execute("""select count(*), pg_size_pretty(pg_total_relation_size('mem.live_event_archive'))
                           from mem.live_event_archive""")
            arch, sz_arch = cur.fetchone()
            result = {"older_days": args.older_days, "candidates": len(ids), "moved": total,
                      "live_rows_left": left, "live_pending": pend, "archive_rows": arch,
                      "live_event_total_size": sz_live, "archive_total_size": sz_arch}
            print(json.dumps(result, ensure_ascii=False))
            if args.out:
                p = REPO / args.out
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print("下一步：VACUUM (ANALYZE) mem.live_event 回收空间")
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
