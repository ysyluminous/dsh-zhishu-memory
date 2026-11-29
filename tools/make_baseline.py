"""从在线 mem 库导出整库「护栏基线」迁移 migrations/2026-11-29-baseline-all.sql。

背景：核心表（mem.doc/mem.conv/api_key…）与 cms/growth/ai 大部分表是历史上 ad-hoc 建的，
仓库里没有 DDL；install/init.sql 要在新库复现全部结构，必须有一份权威基线迁移。

做法：pg_dump --schema-only（在线库 = 结构的既成事实），逐行加护栏：
  CREATE TABLE     → CREATE TABLE IF NOT EXISTS
  CREATE INDEX/SEQ → CREATE ... IF NOT EXISTS
  CREATE VIEW      → CREATE OR REPLACE VIEW
基线在迁移之前执行（先建出现状结构，迁移重放在已有库上是 no-op，在新库上补数据种子）。

⚠ 在线库结构变化后重跑本脚本刷新基线。

    python tools/make_baseline.py
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "migrations" / "2026-11-29-baseline-all.sql"
SRC_DB = "mem"
CONTAINER = "zhishu-mem-pg"
SCHEMAS = ("mem", "growth", "ai", "guoxue", "app", "cms")


def guarded_dump() -> str:
    cmd = ["docker", "exec", CONTAINER, "pg_dump", "-U", "postgres", "-d", SRC_DB,
           "--schema-only", "--no-owner", "--no-privileges"]
    r = subprocess.run(cmd, text=True, encoding="utf-8", capture_output=True)
    lines = []
    for ln in r.stdout.splitlines():
        if ln.startswith("\\restrict") or ln.startswith("\\unrestrict"):
            continue
        m = re.match(r"^CREATE SCHEMA (\S+)", ln)
        if m:
            lines.append(f"CREATE SCHEMA IF NOT EXISTS {m.group(1)}")
            continue
        m = re.match(r"^CREATE TABLE (\S+)", ln)
        if m:
            lines.append(f"CREATE TABLE IF NOT EXISTS {m.group(1)}" + ln[m.end():])
            continue
        m = re.match(r"^CREATE (INDEX|SEQUENCE) (CONCURRENTLY )?(\S+)", ln)
        if m:
            lines.append(re.sub(r"^CREATE (INDEX|SEQUENCE) ", r"CREATE \1 IF NOT EXISTS ", ln))
            continue
        m = re.match(r"^CREATE (OR REPLACE )?VIEW (\S+)", ln)
        if m:
            lines.append(f"CREATE OR REPLACE VIEW {m.group(2)}" + ln[len(m.group(0)):])
            continue
        lines.append(ln)
    return "\n".join(lines)


def main() -> None:
    dump = guarded_dump()
    header = (
        "-- 2026-11-29 基线迁移：整库权威结构（含历史上 ad-hoc 建的 mem.doc/mem.conv/cms/growth 等全部表）。\n"
        "-- 由 tools/make_baseline.py 从在线库 pg_dump --schema-only 导出并加 IF NOT EXISTS / OR REPLACE 护栏：\n"
        "-- 在已有库上执行是 no-op，在新库上补齐全部结构。在线库结构变化后重跑脚本刷新本文件。\n"
        + "".join(f"create schema if not exists {s};\n" for s in SCHEMAS)
    )
    OUT.write_text(header + dump, encoding="utf-8")
    print(f"wrote {OUT} ({len(dump)} chars)")


if __name__ == "__main__":
    main()
