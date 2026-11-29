"""把 mem.live_event 里尚未回填的事件，补进 mem.conv_message 并对账打标。

背景（2026-11-21，技术副总）：
  /ingest 只写 mem.live_event（全文）+  upsert mem.conv（300 字摘要）。
  mem.conv_message 是「消息级投影」，历史上由导入脚本一次性灌入，
  之后没有任何常驻任务把 live_event 的新增量复制过去，于是
  mem.live_event.reconciled_at is null 越积越多（本次起点 76,394 行）。

用法：
  python tools/backfill_conv_message.py            # 干跑，只报数字，不写库
  python tools/backfill_conv_message.py --apply    # 真写
  python tools/backfill_conv_message.py --apply --batch 2000

判据（怎么算完）：
  1) mem.conv_message 的 max(created_at) 前移到 live_event 的水位；
  2) mem.live_event 里 reconciled_at is null 的行数归 0；
  3) 复跑一次 --apply，added 必须为 0（幂等）。

安全：只 INSERT，不改不删既有 conv_message 行；omni_id 由现有 max(omni_id)+序号 生成，
      冲突时 DO NOTHING，不会覆盖历史。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import psycopg

REPO = Path(__file__).resolve().parents[1]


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


COLUMNS = ("conversation_id", "seq", "role", "text", "content_hash", "created_at", "meta")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真写库；默认干跑")
    ap.add_argument("--batch", type=int, default=5000)
    args = ap.parse_args()

    dsn = _load_dsn()
    total_pending = 0
    inserted = 0
    marked = 0
    skipped_no_text = 0

    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("select count(*) from mem.live_event where reconciled_at is null")
            total_pending = cur.fetchone()[0]
            cur.execute("select coalesce(max(omni_id),0) from mem.conv_message")
            base = cur.fetchone()[0]
            cur.execute("select max(created_at) from mem.conv_message")
            before = cur.fetchone()[0]
        print(f"pending={total_pending} conv_message_max_created_at={before} base_omni_id={base}")
        if not args.apply:
            print("dry-run：未写库。加 --apply 才真写。")
            return 0

        next_id = base
        while True:
            with conn.cursor() as cur:
                cur.execute(
                    """select id, conversation_id, seq, role, text, content_hash, created_at, meta
                         from mem.live_event
                        where reconciled_at is null
                        order by id
                        limit %s""",
                    (args.batch,),
                )
                rows = cur.fetchall()
            if not rows:
                break
            payload = []
            ids = []
            for (lid, conv, seq, role, text, chash, created, meta) in rows:
                if not (text or "").strip():
                    skipped_no_text += 1
                    ids.append(lid)
                    continue
                next_id += 1
                payload.append(
                    (next_id, conv, int(seq), role, "event", created, text, chash,
                     json.dumps(meta, ensure_ascii=False) if meta is not None else "{}")
                )
                ids.append(lid)
            with conn.cursor() as cur:
                if payload:
                    cur.executemany(
                        """insert into mem.conv_message
                             (omni_id, conversation_id, seq, role, kind, created_at,
                              text, content_hash, meta, synced_at)
                           values (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb, now())
                           on conflict (omni_id) do nothing""",
                        payload,
                    )
                    inserted += len(payload)
                cur.execute(
                    "update mem.live_event set reconciled_at = now() where id = any(%s)",
                    (ids,),
                )
                marked += len(ids)
            conn.commit()
            print(f"  batch: inserted={len(payload)} marked={len(ids)} (running inserted={inserted})")

        with conn.cursor() as cur:
            cur.execute("select count(*) from mem.live_event where reconciled_at is null")
            remain = cur.fetchone()[0]
            cur.execute("select max(created_at) from mem.conv_message")
            after = cur.fetchone()[0]
            cur.execute("select count(*) from mem.conv_message")
            total_msgs = cur.fetchone()[0]
    print(
        f"done inserted={inserted} marked={marked} skipped_empty={skipped_no_text} "
        f"remaining_unreconciled={remain} conv_message_max_created_at={after} rows={total_msgs}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
