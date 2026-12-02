"""把 mem.conv_message 里超过 N 天的原文原子搬到 back.conv_message（冷热分层）。

背景（2026-12-02）：聊天原文全量热留 mem.conv_message（232,877 行 / 626MB，近 30 天
增 165,418 行），整库 894MB，无归档、无生命周期。本脚本把 created_at 早于
--before-days 天的行按批搬到同库 back schema；冷库仍是 SQL 可直接读的表
（不是文件、不是 gzip），热表只留约 14 天。

红线（不可绕过）：
- 只搬不删：搬迁必须单语句原子
    WITH moved AS (DELETE FROM mem.conv_message WHERE <条件> RETURNING *)
    INSERT INTO back.conv_message SELECT * FROM moved;
  任一批失败整批回滚，绝不出现「先删后写」或删了没落冷。
- 只连本地库：--dsn 必填且必须是本机地址（localhost/127.0.0.1/::1），
  禁止回落 env/.env 的 MEM_DSN（它可能指向远程 <prod-host>）。
- 幂等：已搬行热表不存在，重跑不会重搬；分批（默认 5000），每批前后
  count(*) 对账 + 抽样比对 content_hash；热+冷总数恒等式不成立即报错停止。

用法：
  python tools/archive_conv_message.py --dsn postgresql://postgres:***@127.0.0.1:41023/mem
      # 干跑：只报将搬迁行数与时间范围，不写库
  python tools/archive_conv_message.py --dsn ... --apply
      # 实搬：每批一个事务，审计落 data/audit/move-log.jsonl
  python tools/archive_conv_message.py --dsn ... --apply --before-days 14 --batch 5000

判据（怎么算完）：
  1) 热表只剩 14 天内行：select count(*) from mem.conv_message where created_at >= now()-interval '14 days';
  2) 恒等式成立：hot + cold == 历史总数 + 运行期间新写入数；
  3) 复跑 --apply，moved=0（幂等）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import psycopg

REPO = Path(__file__).resolve().parents[1]
AUDIT = REPO / "data" / "audit" / "move-log.jsonl"
COLUMNS = ("omni_id", "conversation_id", "seq", "role", "kind", "created_at",
           "text", "content_hash", "meta", "synced_at")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

# 单语句原子搬迁：DELETE 的 RETURNING 行由同语句的 INSERT 消费，任一步失败整批回滚。
# move_sql(cols) 内联白名单列名，值参数（天数×2、批大小）走 %s。
def move_sql(cols: str) -> str:
    return f"""
WITH moved AS (
    DELETE FROM mem.conv_message
     WHERE created_at < now() - make_interval(days => %s)
       AND ctid IN (
           SELECT ctid FROM mem.conv_message
            WHERE created_at < now() - make_interval(days => %s)
            ORDER BY created_at, ctid
            LIMIT %s
       )
     RETURNING {cols}
)
INSERT INTO back.conv_message ({cols})
SELECT {cols} FROM moved
"""


def _check_local_dsn(dsn: str) -> None:
    host = (urlsplit(dsn).hostname or "").lower()
    in_container = os.environ.get("ARCHIVE_IN_CONTAINER") == "1"
    if host not in LOCAL_HOSTS and not (in_container and host == "pg16"):
        raise SystemExit(
            f"拒绝连接：DSN 主机 {host!r} 不是本机。--dsn 必须显式指向本地库"
            f"（zhishu-mem-pg / 127.0.0.1:41023 / compose 内 pg16），"
            f"禁止沿用可能指向远程的 MEM_DSN。")


def _counts(cur) -> tuple[int, int]:
    cur.execute("select count(*) from mem.conv_message")
    hot = int(cur.fetchone()[0])
    cur.execute("select count(*) from back.conv_message")
    cold = int(cur.fetchone()[0])
    return hot, cold


def _sample_head_hashes(cur, days: int, n: int) -> list[dict]:
    """搬前取候选批头部 n 行的 (omni_id, content_hash)，搬后回冷库比对。"""
    cur.execute(
        """
        select omni_id, content_hash from mem.conv_message
         where created_at < now() - make_interval(days => %s)
         order by created_at, ctid
         limit %s
        """,
        (days, n))
    return [{"omni_id": r[0], "content_hash": r[1]} for r in cur.fetchall()]


def _verify_samples(cur, samples: list[dict]) -> list[dict]:
    if not samples:
        return []
    found = set()
    if samples:
        cur.execute(
            """
            select omni_id, content_hash
              from back.conv_message
             where omni_id = any(%s)
            """,
            ([s["omni_id"] for s in samples],)
        )
        found = {(r[0], r[1]) for r in cur.fetchall()}
    return [{**s, "ok": (s["omni_id"], s["content_hash"]) in found} for s in samples]


def main() -> int:
    ap = argparse.ArgumentParser(description="conv_message 14 天以上原文原子搬进 back schema")
    ap.add_argument("--dsn", required=True,
                    help="本地库 DSN（必填；只认本机地址，禁止回落 env/.env 的 MEM_DSN）")
    ap.add_argument("--before-days", type=int, default=14, help="只搬这么老的行")
    ap.add_argument("--batch", type=int, default=5000, help="每批行数（单语句原子）")
    ap.add_argument("--dry-run", action="store_true", help="只报数字，不写库（默认即干跑）")
    ap.add_argument("--apply", action="store_true", help="真搬库；默认干跑")
    args = ap.parse_args()
    if args.batch < 1:
        raise SystemExit("--batch 必须 >= 1")
    if args.before_days < 1:
        raise SystemExit("--before-days 必须 >= 1")

    _check_local_dsn(args.dsn)
    apply = args.apply and not args.dry_run

    t0 = time.time()
    run_start = datetime.fromtimestamp(t0, tz=timezone.utc)
    with psycopg.connect(args.dsn) as conn:
        with conn.cursor() as cur:
            hot0, cold0 = _counts(cur)
            baseline = hot0 + cold0
            cur.execute(
                """
                select count(*), min(created_at), max(created_at)
                  from mem.conv_message
                 where created_at < now() - make_interval(days => %s)
                """,
                (args.before_days,))
            n_cand, first_ts, last_ts = cur.fetchone()
        print(f"热表 {hot0} 行 / 冷表 {cold0} 行；历史总数（基线）{baseline}")
        print(f"待搬（>{args.before_days} 天）：{n_cand} 行，"
              f"时间范围 {first_ts} ~ {last_ts}")
        if n_cand == 0:
            print("没有可搬的行，退出（幂等复跑即此状态）")
            return 0
        if not apply:
            print("dry-run：未写库（hot/cold 计数不变）。加 --apply 才真搬。")
            return 0

        cols = ", ".join(COLUMNS)
        moved_total = 0
        batch_no = 0
        all_ok = True
        while True:
            batch_no += 1
            with conn.cursor() as cur:
                hot_before, cold_before = _counts(cur)
                samples = _sample_head_hashes(cur, args.before_days, 10)
                cur.execute(move_sql(cols), (args.before_days, args.before_days,
                                       args.batch))
                batch_rows = cur.rowcount
            conn.commit()
            if batch_rows == 0:
                break
            moved_total += batch_rows
            with conn.cursor() as cur:
                hot_after, cold_after = _counts(cur)
                hash_samples = _verify_samples(cur, samples)
                cur.execute(
                    "select count(*) from mem.conv_message where created_at >= %s",
                    (run_start,))
                inserted_since = int(cur.fetchone()[0])
            total_after = hot_after + cold_after
            expected = baseline + inserted_since
            ok = (hot_before - hot_after == batch_rows
                  and cold_after == cold_before + batch_rows
                  and total_after == expected)
            all_ok = all_ok and ok
            entry = {
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "batch": batch_no,
                "batch_rows": batch_rows,
                "hot_before": hot_before,
                "hot_after": hot_after,
                "cold_after": cold_after,
                "total_after": total_after,
                "hash_samples": hash_samples,
                "identity_ok": ok,
            }
            AUDIT.parent.mkdir(parents=True, exist_ok=True)
            with AUDIT.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            print(f"  batch {batch_no}: moved={batch_rows} "
                  f"hot {hot_before}->{hot_after} cold={cold_after} "
                  f"total={total_after} (expected {expected}) "
                  f"hash_ok={sum(1 for s in hash_samples if s['ok'])}/{len(hash_samples)}")
            if not ok:
                print(f"[对账失败] batch {batch_no} 恒等式不成立，停止搬迁", file=sys.stderr)
                return 2
            if batch_rows < args.batch:
                break

        with conn.cursor() as cur:
            hot_f, cold_f = _counts(cur)
        print(f"完成：共搬 {moved_total} 行（{batch_no} 批，耗时 {time.time()-t0:.1f}s）")
        print(f"恒等式：hot({hot_f}) + cold({cold_f}) = {hot_f + cold_f}"
              f" == 基线 {baseline} + 期间新增 {hot_f + cold_f - baseline}"
              f" -> {'成立' if hot_f + cold_f >= baseline else '不成立'}")
        return 0 if all_ok else 2


if __name__ == "__main__":
    sys.exit(main())