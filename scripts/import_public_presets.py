#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导入公开预设包（t-20261204-2534a4）。

    MEM_DSN=postgresql://... python scripts/import_public_presets.py presets/public-20261204.json
    MEM_DSN=... python scripts/import_public_presets.py presets/public-20261204.json --dry-run

行为：
  - 幂等：preset_registry 按 key upsert；prompt_template 按 (key, version) upsert。
  - 只增改预设本身，不删任何既有条目（导入是叠加，不是覆盖）。
  - 导入前同样跑一遍禁用正则，命中即拒绝。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import psycopg

from export_public_presets import check_safe  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("package")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    dsn = os.environ.get("MEM_DSN", "")
    if not dsn:
        print("请先设置 MEM_DSN。", file=sys.stderr)
        return 2

    pkg = json.load(open(args.package, encoding="utf-8"))
    if pkg.get("kind") != "zhishu-public-presets":
        print("不是预设包（kind 不符），已停止。", file=sys.stderr)
        return 1
    hits = check_safe(json.dumps(pkg, ensure_ascii=False))
    if hits:
        print("拒绝导入：命中禁用模式 ——", file=sys.stderr)
        for h in hits[:10]:
            print("  -", h, file=sys.stderr)
        return 1

    presets = pkg.get("presets", [])
    templates = pkg.get("prompt_templates", [])
    print(f"包内：{len(presets)} 条预设 + {len(templates)} 条提示词模板")
    if args.dry_run:
        for p in presets:
            print("  [would upsert preset]", p["key"])
        for t in templates:
            print("  [would upsert template]", t["key"], "v%s" % t["version"])
        return 0

    with psycopg.connect(dsn) as conn:
        for p in presets:
            conn.execute(
                """insert into mem.preset_registry (key, kind, ref, group_name, enabled, note, updated_at)
                   values (%s,%s,%s,%s,%s,%s, now())
                   on conflict (key) do update set kind=excluded.kind, ref=excluded.ref,
                     group_name=excluded.group_name, enabled=excluded.enabled,
                     note=excluded.note, updated_at=now()""",
                (p["key"], p["kind"], p["ref"], p["group"], p["enabled"], p["note"]),
            )
        for t in templates:
            conn.execute(
                """insert into mem.prompt_template
                     (key, version, source_type, title, description, template,
                      output_schema, model, temperature, enabled, created_at)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s, now())
                   on conflict (key, version) do update set
                     source_type=excluded.source_type, title=excluded.title,
                     description=excluded.description, template=excluded.template,
                     output_schema=excluded.output_schema, model=excluded.model,
                     temperature=excluded.temperature, enabled=excluded.enabled""",
                (t["key"], t["version"], t["source_type"], t["title"], t["description"],
                 t["template"], json.dumps(t["output_schema"], ensure_ascii=False),
                 t["model"], t["temperature"], t["enabled"]),
            )
        conn.commit()
    print("导入完成（幂等 upsert，未删除任何既有条目）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
