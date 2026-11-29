"""导出 install/init.sql：别人装完 zhishu-memory 后一把得到全部表结构 + 公开预设。

2026-11-29 用户定：预设不住本地文件，住 PG；分发单元是一份 init.sql（DDL + 公开种子），
新库跑 `psql -d mem -f install/init.sql` 即可，面板「预设」页在线看/在线改。

组成（全部内联，单文件自足）：
  1. migrations/2026-11-29-baseline-all.sql：整库权威结构基线（tools/make_baseline.py 从在线库导出，全带 IF NOT EXISTS 护栏）
  2. 仓库根 schema-*.sql（护栏写法，基线之后重放为 no-op/增量）
  3. migrations/*.sql 按文件名时序重放（迁移即事实来源，含 guoxue 等种子数据）
  4. 种子：mem.preset_registry 登记的公开预设（mem.doc kind=preset, visibility=public）正文

内容红线：只导出 visibility='public' 的正文——私人预设/个人规则永不进 init.sql。

    python tools/build_init_sql.py            # 生成 install/init.sql
    python tools/build_init_sql.py --print    # 只打印到 stdout
"""
from __future__ import annotations

import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import psycopg

REPO = Path(__file__).resolve().parent.parent
SCHEMA_FILES = sorted(REPO.glob("schema-*.sql"))
MIGRATIONS_DIR = REPO / "migrations"
OUT = REPO / "install" / "init.sql"

SEED_DOCS = """
select r.ref, r.group_name, d.title, d.body, d.hash, d.visibility
from mem.preset_registry r
join mem.doc d on d.path = r.ref
where r.kind = 'doc' and d.visibility = 'public'
order by r.group_name, r.ref
"""


def _read(p: Path) -> str:
    # 内联进外层事务：文件自带的 begin/commit 逐行剥掉，避免嵌套事务告警；pg_dump 的 \restrict 元命令剥掉。
    body = p.read_text(encoding="utf-8-sig")
    lines = [
        ln for ln in body.splitlines()
        if not re.match(r"^\s*(begin|commit|rollback)\s*;", ln, re.I)
        and not ln.startswith("\\restrict") and not ln.startswith("\\unrestrict")
        and "set_config('search_path'" not in ln
    ]
    return "\n".join(lines).strip().rstrip(";").strip()


def _seed_block(cur) -> str:
    cur.execute(SEED_DOCS)
    rows = cur.fetchall()
    lines = [
        "-- ── 预设种子（公开层，build_init_sql.py 从库里导出）────────────────────",
        "delete from mem.preset_registry where kind = 'doc';",
        "delete from mem.doc where path like 'presets/%';",
    ]
    for ref, group, title, body, h, vis in rows:
        cur.execute("select quote_literal(%s), quote_literal(%s), quote_literal(%s), quote_literal(%s)",
                    (ref, title, body, h))
        q_ref, q_title, q_body, q_hash = cur.fetchone()
        lines.append(
            "insert into mem.doc (path, kind, title, body, hash, updated_at, visibility) values ("
            f"{q_ref}, 'preset', {q_title}, {q_body}, {q_hash}, now(), {vis!r});"
        )
        cur.execute("select quote_literal(%s)", (f"preset:{ref}",))
        q_key = cur.fetchone()[0]
        lines.append(
            "insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at) values ("
            f"{q_key}, 'doc', {q_ref}, {quote(group)}, 'seed', now());"
        )
    return "\n".join(lines)


def quote(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def build() -> str:
    parts = [
        "-- zhishu-memory 初始化：整库结构 + 公开预设种子（单文件自足）",
        f"-- 由 tools/build_init_sql.py 生成于 {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        "-- 用法: psql -d mem -f install/init.sql",
        "-- 说明: 逐句自提交执行（不包大事务）——历史迁移在新库上会留下对已删除对象的 no-op 报错，",
        "--       逐句执行不受牵连；校验口径=末尾预设种子数与 mem 表清单。预设种子先清后灌，可反复执行。",
        "create schema if not exists mem;",
        "create extension if not exists pg_trgm;",
    ]
    # 基线迁移先建现状结构（含历史上 ad-hoc 建的表）；schema 文件与其余迁移都是 IF NOT EXISTS 护栏写法，在其后重放为 no-op/增量。
    parts.append("-- ── migrations/2026-11-29-baseline-all.sql（整库权威结构基线）──\n"
                 + _read(MIGRATIONS_DIR / "2026-11-29-baseline-all.sql") + ";")
    for p in SCHEMA_FILES:
        # prompt_library / prompt_template 的权威结构在基线里（在线库导出），跳过旧 schema 文件避免重复建表。
        if p.name == "schema-prompts.sql":
            continue
        parts.append(f"-- ── {p.name} ──\n{_read(p)};")
    migs = sorted(x.name for x in MIGRATIONS_DIR.glob("*.sql")
                  if not x.name.endswith("-rollback.sql") and x.name != "2026-11-29-baseline-all.sql")
    for name in migs:
        parts.append(f"-- ── migrations/{name} ──\n{_read(MIGRATIONS_DIR / name)};")

    with psycopg.connect(os.environ["MEM_PG_DSN"]) as conn:
        cur = conn.cursor()
        parts.append(_seed_block(cur))
    parts.append("-- init.sql 结束")
    return "\n\n".join(parts) + "\n"


def main() -> None:
    sql = build()
    if "--print" in sys.argv:
        print(sql)
        return
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(sql, encoding="utf-8", newline="\n")  # 固定 LF：种子正文字面量里不能被 CRLF 污染
    n_seed = sql.count("insert into mem.doc (path, kind, title, body, hash, updated_at, visibility)")
    print(f"wrote {OUT} ({len(sql)} chars, seeds={n_seed})")


if __name__ == "__main__":
    main()
