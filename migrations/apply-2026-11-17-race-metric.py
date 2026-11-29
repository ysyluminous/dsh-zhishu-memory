"""执行 mem.race_metric 建表（2026-11-17 审计副总 DDL，总经理批红）。

用法： python apply-2026-11-17-race-metric.py
- DSN 从 memory-mcp/.env 的 MEM_DSN 读，不写进命令行
- 单事务执行；表已存在则整体回滚并报告，不覆盖任何已有对象
- 只建表 + 索引 + 注释，不碰其他对象
"""
import json
import os
import re
import time
from pathlib import Path

import psycopg

HERE = Path(__file__).resolve().parent
MCP_DIR = HERE.parent
DDL = Path(r"C:\Users\<user>\.dsh\bot\workspace\docs\org\audit\race-metric-ddl-2026-11-17.sql")

for line in (MCP_DIR / ".env").read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

DSN = os.environ["MEM_DSN"]

raw = DDL.read_text(encoding="utf-8")
# 去掉整行注释与行尾注释，再按分号切分语句
lines = [ln for ln in raw.splitlines() if not ln.strip().startswith("--")]
sql_body = "\n".join(lines)
stmts = [s.strip() for s in re.split(r";\s*(?:\r?\n|$)", sql_body) if s.strip()]

out = {"ddl": str(DDL), "stmts": len(stmts), "statements": []}

t0 = time.perf_counter()
with psycopg.connect(DSN, connect_timeout=15) as conn:
    conn.execute("SET statement_timeout = '60s'")
    exists = conn.execute("SELECT to_regclass('mem.race_metric') IS NOT NULL").fetchone()[0]
    out["pre_exists"] = exists
    if exists:
        conn.rollback()
        out["result"] = "skipped: table already exists, nothing changed"
    else:
        try:
            for s in stmts:
                conn.execute(s)
                out["statements"].append(s.split("\n")[0][:80])
            conn.commit()
            out["result"] = "created"
        except Exception as exc:  # noqa: BLE001
            conn.rollback()
            out["result"] = f"rolled back: {type(exc).__name__}: {exc}"
out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)

with psycopg.connect(DSN, connect_timeout=15) as conn:
    if conn.execute("SELECT to_regclass('mem.race_metric') IS NOT NULL").fetchone()[0]:
        out["rows"] = conn.execute("SELECT count(*) FROM mem.race_metric").fetchone()[0]
        out["columns"] = conn.execute(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_schema='mem' AND table_name='race_metric'"
        ).fetchone()[0]
        out["constraints"] = conn.execute(
            "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conrelid = 'mem.race_metric'::regclass AND contype IN ('p','u')"
        ).fetchall()
        out["indexes"] = [
            r[0]
            for r in conn.execute(
                "SELECT indexname FROM pg_indexes WHERE schemaname='mem' AND tablename='race_metric'"
            ).fetchall()
        ]
        out["table_comment"] = conn.execute(
            "SELECT obj_description('mem.race_metric'::regclass)"
        ).fetchone()[0]
        out["col_comments"] = conn.execute(
            "SELECT count(*) FROM pg_description d JOIN pg_class c ON c.oid=d.objoid "
            "JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='mem' AND c.relname='race_metric' AND d.objsubid > 0"
        ).fetchone()[0]
    else:
        out["rows"] = None

print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
