"""mem 只读查询入口（给 pi 等外部智能体用）。

设计目的：让外部智能体能查 mem 记忆库，但**结构上写不了**。
- 仅允许 SELECT / WITH / SHOW / EXPLAIN / TABLE / DESCRIBE 语句；
- 提供 --tables / --schema / --sample 便捷子命令；
- 底层走 docker exec zhishu-mem-pg psql，不引入新凭据。

用法：
    python tools/mem_ro.py --tables
    python tools/mem_ro.py --schema mem.extract
    python tools/mem_ro.py --sample mem.extract 5
    python tools/mem_ro.py "select id,kind,confidence,left(body,80) b from mem.extract order by confidence desc nulls last limit 10"

安全：任何非只读语句直接拒绝并退出非 0；不解析多语句（分号一律拒绝）。
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys

CONTAINER = "zhishu-mem-pg"
DB = "mem"

_READONLY = re.compile(r"^\s*(select|with|show|explain|table|describe)\b", re.I)
_STRIP = re.compile(r"^\s*(--[^\n]*\n|/\*.*?\*/|\s)*", re.S)


def _reject(msg: str) -> "NoReturn":  # type: ignore[name-defined]
    print(f"[mem_ro] 拒绝：{msg}", file=sys.stderr)
    raise SystemExit(2)


def _psql(sql: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", "exec", CONTAINER, "psql", "-U", "postgres", "-d", DB,
         "-P", "pager=off", "-c", sql],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
    )


def _run_readonly(sql: str) -> None:
    s = _STRIP.sub("", sql).strip().rstrip(";").strip()
    if not s:
        _reject("空语句")
    if ";" in s:
        _reject("不允许多语句")
    if not _READONLY.match(s):
        _reject("只允许只读语句（select/with/show/explain/table/describe）")
    r = _psql(s)
    sys.stdout.write(r.stdout or "")
    if r.returncode != 0:
        sys.stderr.write(r.stderr or "")
        raise SystemExit(r.returncode or 1)


def main() -> int:
    ap = argparse.ArgumentParser(description="mem 只读查询入口")
    ap.add_argument("sql", nargs="?", help="单条只读 SQL")
    ap.add_argument("--tables", action="store_true", help="列出 mem schema 的表")
    ap.add_argument("--schema", metavar="TABLE", help="查看表结构")
    ap.add_argument("--sample", nargs=2, metavar=("TABLE", "N"), help="抽样 N 行")
    ap.add_argument("--count", metavar="TABLE", help="统计表行数")
    a = ap.parse_args()

    if a.tables:
        _run_readonly(
            "select tablename from pg_tables where schemaname='mem' order by 1")
        return 0
    if a.schema:
        t = a.schema.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?", t):
            _reject("表名不合法")
        _run_readonly(f"describe {t}")
        return 0
    if a.sample:
        t, n = a.sample[0].strip(), a.sample[1]
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?", t):
            _reject("表名不合法")
        if not re.fullmatch(r"\d+", n or ""):
            _reject("行数不合法")
        _run_readonly(f"select * from {t} limit {int(n)}")
        return 0
    if a.count:
        t = a.count.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?", t):
            _reject("表名不合法")
        _run_readonly(f"select count(*) from {t}")
        return 0
    if not a.sql:
        ap.print_help()
        return 1
    _run_readonly(a.sql)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
