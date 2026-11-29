#!/usr/bin/env python3
"""版本投影重建：把 JSONL 里的接替与更新事实投影进 mem.supersede / mem.doc_version。

来源（append-only，不依赖本工具存在，2026-11-29 版本管理 B 档）：
  data/audit/supersede.jsonl      —— 谁接替了谁（app/supersede.py 写的）
  data/audit/doc_history.jsonl    —— 文档动作流水，只取 update / supersede

为什么投影进表而不是让检索去读文件：检索要按 (user_id, path) 过滤，JSONL 没有 user_id 索引；
投影只增不删，重跑幂等（唯一键 (user_id, new_id, event, old_id)）。

跑法：
  python tools/project_doc_version.py            # 投影全部
  python tools/project_doc_version.py --dry-run  # 只看会写多少条，不动库
  docker exec -i zhishu-mem-app python /app/tools/project_doc_version.py

先应用迁移 migrations/2026-11-29-doc-version.sql（工具会自动建，幂等，生产口径以迁移为准）。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402

from app import doc_version as dv  # noqa: E402
from app.config import MEM_DSN  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="重建版本投影（mem.supersede / mem.doc_version）")
    ap.add_argument("--dry-run", action="store_true", help="只统计不写库")
    args = ap.parse_args()

    with psycopg.connect(MEM_DSN, connect_timeout=15) as c:
        with c.cursor() as cur:
            cur.execute("select count(*) from mem.doc")
            print(f"mem.doc 行数     : {cur.fetchone()[0]}")
        res = dv.project(c, dry_run=args.dry_run)
        print(f"supersede.jsonl 登记 {res.get('source_supersede')} 条 → 本次写 mem.supersede {res.get('wrote_supersede')} 行")
        print(f"doc_history update+supersede {res.get('source_history')} 行 → 本次写 mem.doc_version {res.get('wrote_version')} 行")
        print(f"缺 user_id 跳过    : {res.get('skipped_no_doc')} 条（JSONL 里的 path 在 mem.doc 查不到）")
        if args.dry_run:
            print("\n[dry-run] 未写库")
        with c.cursor() as cur:
            cur.execute("select count(*) from mem.supersede")
            n_sup = cur.fetchone()[0]
            cur.execute("select count(*) from mem.doc_version")
            n_ver = cur.fetchone()[0]
            cur.execute("""select count(*) from mem.doc d
                           where not exists (select 1 from mem.supersede s where s.superseded_id = d.path)""")
            n_cur = cur.fetchone()[0]
        print(f"\n投影后 mem.supersede 共 {n_sup} 行，mem.doc_version 共 {n_ver} 行")
        print(f"mem.doc 中「当前版」（没有接替登记）{n_cur} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
