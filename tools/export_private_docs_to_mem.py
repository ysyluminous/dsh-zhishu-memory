# -*- coding: utf-8 -*-
"""把判定为 PRIVATE 的仓库文档抽取进 mem.doc（visibility=personal），并生成映射表。

背景：dsh-zhishu-memory 仓库推送前终审（卡 t-20261205-0eab3a）。
仓库里 tracked 的 md 混有个人执行记录（docs/ops/*、review/* 等），公开前要：
  1) 抽到用户的私有 doc 库（mem.doc，visibility=personal），数据不丢；
  2) 生成「git 路径 ↔ mem.doc path ↔ sha256」映射表，供删除后追溯；
  3) 幂等：同路径 ON CONFLICT 更新，正文变化才记一次版本。

只读仓库文件、只写 mem.doc；**不动 git、不删文件**。删除动作由用户确认后另行执行。

用法：
    python tools/export_private_docs_to_mem.py            # 用内置清单
    python tools/export_private_docs_to_mem.py --list x.json
    python tools/export_private_docs_to_mem.py --dry-run  # 只打印将写入什么

DSN 只从 docker/.env 的 MEM_PG_PASSWORD 拼装（与 board_card_io 同口径），值不外流。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / "docker" / ".env"
PG_HOST, PG_PORT, PG_DB, PG_USER = "127.0.0.1", "41023", "mem", "postgres"

# mem.doc 里 visibility 只有 public / personal 两值（见 doc_visibility_check），
# 卡面写的 "private" 在本库口径里就是 personal。
VISIBILITY = "personal"
MAP_PATH = "spec/private-docs-map-20261204.md"

# (git 相对路径, kind)；kind ∈ report/note/state/review
PRIVATE_DOCS: list[tuple[str, str]] = [
    ("docs/PLAN-PYRAMID-NAV.md", "note"),
    ("review/fly-telemetry-accept-20261202.md", "review"),
    ("docs/ops/ai-gateway-plan-20261201.md", "note"),
    ("docs/ops/ai-session-orchestration-20261130.md", "note"),
    ("docs/ops/board-taxonomy-20261129.md", "note"),
    ("docs/ops/consolidation-plan-20261129.md", "note"),
    ("docs/ops/context-management-plan-20261130.md", "note"),
    ("docs/ops/decision-backfill-dryrun-20261130.md", "note"),
    ("docs/ops/dispatch-to-pi-20261201.md", "note"),
    ("docs/ops/handoff-pi-20261129.md", "note"),
    ("docs/ops/item-state-decision-20261130.md", "note"),
    ("docs/ops/item-state-impl-20261130.md", "note"),
    ("docs/ops/night-reports/2026-11-29.md", "report"),
    ("docs/ops/night-reports/2026-11-30.md", "report"),
    ("docs/ops/night-reports/2026-12-01-nightly-131.md", "report"),
    ("docs/ops/night-reports/2026-12-01.md", "report"),
    ("docs/ops/night-reports/2026-12-02.md", "report"),
    ("docs/ops/proto/board-20261129-accept.md", "review"),
    ("docs/ops/retrieval-bench-baseline-20261201.md", "report"),
    ("docs/ops/triage-ledger-20261130.md", "state"),
    ("docs/ops/version-scheme-20261129.md", "note"),
    ("docs/ops/version-triage-2026-11-29.md", "report"),
    ("docs/ops/version-triage-2026-11-30.md", "report"),
    ("docs/ops/version-triage-2026-12-01.md", "report"),
    ("docs/ops/version-triage-2026-12-02.md", "report"),
    # 非 md 的个人/内部产物：一并抽取留档（数据不丢），删除前可回溯
    ("docs/ops/archive-live-event.json", "state"),
    ("docs/ops/proto/board-20261129.html", "state"),
    ("docs/ops/retrieval-ranking-20261203.patch", "state"),
    ("docs/ops/retrieval-vec-20261203.patch", "state"),
]


def dsn() -> str:
    env = os.getenv("MEM_DSN", "").strip()
    if env:
        return env
    pwd = ""
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line.startswith("MEM_PG_PASSWORD="):
                pwd = line.split("=", 1)[1].strip().strip("'\"")
    if not pwd:
        raise SystemExit("取不到 MEM_PG_PASSWORD")
    return f"postgresql://{PG_USER}:{pwd}@{PG_HOST}:{PG_PORT}/{PG_DB}"


def mem_path(rel: str) -> str:
    return "spec/private-docs/" + rel


def kind_of(rel: str, fallback: str) -> str:
    return fallback


def build_map(rows: list[dict]) -> str:
    lines = [
        "# 私有文档映射表（git 路径 ↔ mem.doc path ↔ sha256）",
        "",
        "> 卡 t-20261205-0eab3a。本表由 tools/export_private_docs_to_mem.py 生成。",
        "> 这些文档已从公开仓库移除（待用户确认后执行 git rm），正文保留在 mem.doc",
        "> （visibility=personal）。删除后如需追溯，按 git 路径查本表拿 mem.doc path 与哈希。",
        "",
        "| git 路径 | mem.doc path | kind | sha256 |",
        "|---|---|---|---|",
    ]
    for r in rows:
        lines.append("| `%s` | `%s` | %s | `%s` |" % (r["rel"], r["mem"], r["kind"], r["sha"]))
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", help="JSON 文件：[{path,kind}]，覆盖内置清单")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    items = PRIVATE_DOCS
    if args.list:
        data = json.loads(Path(args.list).read_text(encoding="utf-8"))
        items = [(d["path"], d.get("kind", "note")) for d in data]

    import psycopg

    rows, missing = [], []
    for rel, kind in items:
        p = ROOT / rel
        if not p.is_file():
            missing.append(rel)
            continue
        body = p.read_text(encoding="utf-8", errors="replace")
        rows.append({
            "rel": rel, "mem": mem_path(rel), "kind": kind_of(rel, kind),
            "sha": hashlib.sha256(body.encode("utf-8")).hexdigest(),
            "body": body, "title": rel,
        })

    print("计划抽取 %d 篇；缺失 %d 篇 %s" % (len(rows), len(missing), missing))
    if args.dry_run:
        for r in rows:
            print("  %-58s %s  %s" % (r["rel"], r["kind"], r["sha"][:12]))
        return

    map_body = build_map(rows)
    with psycopg.connect(dsn(), connect_timeout=10) as c:
        with c.cursor() as cur:
            for r in rows:
                cur.execute(
                    """insert into mem.doc (path,kind,title,body,hash,user_id,visibility,version,updated_at)
                       values (%s,%s,%s,%s,%s,'owner',%s,1,now())
                       on conflict (path) do update
                         set title=excluded.title, body=excluded.body, kind=excluded.kind,
                             hash=excluded.hash,
                             version = case when mem.doc.hash <> excluded.hash
                                            then coalesce(mem.doc.version,1)+1 else mem.doc.version end,
                             prev_id = case when mem.doc.hash <> excluded.hash
                                            then mem.doc.path else mem.doc.prev_id end,
                             updated_at=now()
                       where mem.doc.hash <> excluded.hash""",
                    (r["mem"], r["kind"], r["title"], r["body"], r["sha"], VISIBILITY),
                )
            cur.execute(
                """insert into mem.doc (path,kind,title,body,hash,user_id,visibility,version,updated_at)
                   values (%s,'spec',%s,%s,%s,'owner',%s,1,now())
                   on conflict (path) do update
                     set body=excluded.body, hash=excluded.hash, updated_at=now()
                   where mem.doc.hash <> excluded.hash""",
                (MAP_PATH, "私有文档映射表（git 路径 ↔ mem.doc path ↔ sha256）",
                 map_body, hashlib.sha256(map_body.encode("utf-8")).hexdigest(), VISIBILITY),
            )
            cur.execute("select count(*) from mem.doc where path like 'spec/private-docs/%'")
            in_db = cur.fetchone()[0]
        c.commit()
    print("入库完成：spec/private-docs/* 共 %d 篇；映射表 %s" % (in_db, MAP_PATH))
    if missing:
        print("缺失文件（未入库）：", missing)


if __name__ == "__main__":
    main()
