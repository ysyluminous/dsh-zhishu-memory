#!/usr/bin/env python3
"""mem 库夜间维护：归档 + VACUUM ANALYZE + 体积巡检，结果逐行落 docs/ops/mem-maint.log。

给定时任务用（OpenCode automation 每天 03:30 调本脚本），也可手跑：
  python tools/mem_maint.py            # 归档 + VACUUM ANALYZE + 巡检
  python tools/mem_maint.py --dry-run  # 只巡检，不写库
  python tools/mem_maint.py --no-archive

口径：
  1) 归档只搬 live_event 里「已对账 + 满 7 天 + conv_message 有同一份投影」的行，
     规则与逐批核对都在 tools/archive_live_event.py 里，本脚本只调用它；
  2) 只 VACUUM (ANALYZE)，不 VACUUM FULL、不 TRUNCATE、不 DROP——空间回收靠归档；
  3) 任何一步失败：写一条 outcome=fail 的日志并退出码非 0，不静默。
  4) 投影优先（2026-12-02 t-20261202-5c8341）：先把 live_event 里 reconciled_at is null
     的行投影进 conv_message（tools/backfill_conv_message.py --apply），再归档。
     不加这一步，归档会把「已对账但未投影」的行当候选搬走，而 conv_message 永远停在旧水位。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import psycopg

REPO = Path(__file__).resolve().parents[1]
LOG = REPO / "docs" / "ops" / "mem-maint.log"
sys.path.insert(0, str(REPO))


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


def inventory(cur) -> dict:
    cur.execute("""select pg_size_pretty(pg_database_size(current_database())),
                  pg_size_pretty(sum(pg_total_relation_size(relid)) filter (where schemaname in ('mem','cms')))
           from pg_stat_user_tables""")
    db, tables = cur.fetchone()
    cur.execute("""select count(*), coalesce(sum(n_dead_tup),0) from pg_stat_user_tables""")
    n_tables, dead = cur.fetchone()
    cur.execute("""select count(*) filter (where reconciled_at is null),
                          count(*) filter (where reconciled_at is not null)
                   from mem.live_event""")
    pend, rec = cur.fetchone()
    cur.execute("select count(*) from mem.conv_message_all")
    msgs = cur.fetchone()[0]
    cur.execute("select count(*) from mem.doc")
    docs = cur.fetchone()[0]
    arch = 0
    cur.execute("select to_regclass('mem.live_event_archive')")
    if cur.fetchone()[0]:
        cur.execute("select count(*) from mem.live_event_archive")
        arch = cur.fetchone()[0]
    cur.execute("select count(*) from mem.api_key")
    keys = cur.fetchone()[0]
    cur.execute("""select count(*) filter (where status = 'pending'), count(*)
                   from mem.queue_item""")
    q_pend, q_total = cur.fetchone()
    return {"db_size": db, "tables_size": tables, "tables": n_tables, "dead_tuples": dead,
            "live_event_pending": pend, "live_event_reconciled": rec,
            "live_event_archive": arch, "conv_message": msgs, "doc": docs,
            "api_key_total": keys, "queue_pending": q_pend, "queue_total": q_total}


def rule_layer(cur) -> dict:
    """规则层体检（只读）：已批准条目 vs active() 可见条目，WO-F9 的量化口径。

    口径来自 app/rules.py：active() 按 mandatory > pinned > priority > ts 排序后
    截断到 MAX_RULES，超出部分对 gate/search 永久不可见。
    """
    from app import rules

    fold = rules._fold()
    approved = [r for r in fold.values() if r.get("approved")]
    visible = {v.get("path") for v in rules.active("owner")}
    hidden = [r for r in approved if r.get("path") not in visible]
    kinds: dict[str, int] = {}
    for r in approved:
        k = str(r.get("kind") or "")
        kinds[k] = kinds.get(k, 0) + 1
    cur.execute("select path from mem.doc")
    doc_paths = {row[0] for row in cur.fetchall()}
    dangling = [r.get("path") for r in approved
                if r.get("path") not in doc_paths and r.get("path") in visible]
    return {
        "path": str(rules._PATH),
        "max_rules": rules.MAX_RULES,
        "approved": len(approved),
        "visible": len(visible),
        "hidden": len(hidden),
        "hidden_rule": sum(1 for r in hidden if r.get("kind") in ("rule", "redline")),
        "kind_counts": kinds,
        "mandatory": sum(1 for r in approved if r.get("mandatory")),
        "pinned": sum(1 for r in approved if r.get("pinned")),
        "dangling_visible": len(dangling),
        "dangling_paths": dangling[:5],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="只巡检，不写库")
    ap.add_argument("--no-archive", action="store_true", help="跳过归档")
    ap.add_argument("--no-reconcile", action="store_true", help="跳过 live_event→conv_message 投影")
    ap.add_argument("--older-days", type=int, default=7)
    args = ap.parse_args()

    t0 = time.time()
    entry = {"ts": datetime.now().astimezone().isoformat(timespec="seconds"),
             "dry_run": args.dry_run, "outcome": "ok"}

    # ① 先把未对账事件投影进 conv_message。顺序不能颠倒：archive 只搬「已对账」的行，
    #    若先归档，未投影的事件会被当候选搬进 archive，conv_message 的水位就再也追不上。
    if not args.dry_run and not args.no_reconcile:
        cmd = [sys.executable, str(REPO / "tools" / "backfill_conv_message.py"), "--apply"]
        p = subprocess.run(cmd, cwd=str(REPO), capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        tail = [l for l in (p.stdout or "").splitlines() if l.strip()]
        entry["reconcile_exit"] = p.returncode
        entry["reconcile_tail"] = tail[-1:] or []
        # 投影失败不许继续归档：否则未投影数据被搬走就不可逆了
        if p.returncode != 0:
            entry["outcome"] = "fail"
            entry["reconcile_stderr"] = (p.stderr or "")[-400:]
            LOG.parent.mkdir(parents=True, exist_ok=True)
            with LOG.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
            print(json.dumps(entry, ensure_ascii=False, indent=2, default=str))
            print("[LOG] " + str(LOG))
            return 1

    if not args.dry_run and not args.no_archive:
        cmd = [sys.executable, str(REPO / "tools" / "archive_live_event.py"), "--apply",
               "--older-days", str(args.older_days), "--batch", "5000"]
        p = subprocess.run(cmd, cwd=str(REPO), capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        entry["archive_exit"] = p.returncode
        tail = [l for l in (p.stdout or "").splitlines() if l.strip()][-3:]
        entry["archive_tail"] = tail
        if p.returncode != 0:
            entry["outcome"] = "fail"
            entry["archive_stderr"] = (p.stderr or "")[-400:]

    # VACUUM 不能在事务块里跑（psycopg3 默认 autocommit=False），这里用 autocommit
    warn: list[str] = []
    with psycopg.connect(_load_dsn(), autocommit=True) as c:
        with c.cursor() as cur:
            entry["before"] = inventory(cur)
            try:
                entry["rule_layer"] = rule_layer(cur)
            except Exception as exc:  # 体检失败不许带崩维护，但必须留痕
                entry["rule_layer_error"] = f"{type(exc).__name__}: {exc}"
                warn.append("规则层体检失败：" + entry["rule_layer_error"])
            if not args.dry_run:
                for tbl in ("live_event", "conv_message", "conv", "doc", "gate_log"):
                    cur.execute(f"vacuum (analyze) mem.{tbl}")
            entry["after"] = inventory(cur)

    rl = entry.get("rule_layer") or {}
    if rl.get("hidden", 0) > 0:
        warn.append(f"规则层 {rl['approved']} 条已批准，active() 只返回 {rl['visible']} 条"
                    f"（MAX_RULES={rl['max_rules']}），{rl['hidden']} 条不可见，其中真规则 "
                    f"{rl['hidden_rule']} 条（WO-F9）")
    if rl.get("dangling_visible"):
        warn.append(f"规则层有 {rl['dangling_visible']} 条注入后可见但 mem.doc 取不到正文："
                    f"{' / '.join(rl['dangling_paths'])}")
    if warn:
        entry["warn"] = warn
    entry["elapsed_s"] = round(time.time() - t0, 1)

    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
    print(json.dumps(entry, ensure_ascii=False, indent=2, default=str))
    print(f"[LOG] {LOG}")
    return 0 if entry["outcome"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
