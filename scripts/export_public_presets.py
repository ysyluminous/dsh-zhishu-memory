#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导出可公开分享的预设包（t-20261204-2534a4）。

数据来源：mem.preset_registry（预设目录）+ mem.prompt_template（提示词模板）。
产物：presets/public-<date>.json —— 只含**名称/描述/正文/激活条件**，不含任何
密钥、DSN、口令、本机路径（出现即失败，拒绝导出）。

用法：
    MEM_DSN=postgresql://... python scripts/export_public_presets.py
    MEM_DSN=... python scripts/export_public_presets.py --out presets/public-20261204.json

安全：
  1. 导出前把整包 JSON 序列化后跑一遍禁用正则（sk- / DSN / 口令 / Windows 路径等），命中即 abort；
  2. 打印将要导出的每一条（key + 类型），供人工过目；
  3. 默认只导出 enabled=true 的条目。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date
from decimal import Decimal

import psycopg

# 禁用模式：命中任意一条就拒绝导出（防止把密钥/本机路径带进公开包）
FORBIDDEN = [
    (r"sk-[A-Za-z0-9]{12,}", "sk- API key"),
    (r"postgresql(?:ql)?://[^\s\"']+:[^\s\"']+@[^\s\"']+", "含口令的 DSN"),
    (r"\b(?:password|passwd|secret)\s*[:=]\s*\S+", "password/secret 赋值"),
    (r"[A-Za-z]:[\\/]Users[\\/]", "Windows 用户目录"),
    (r"\bD:[\\/]code\b", "本机代码盘路径"),
    (r"\bC:\\Users\b", "本机用户路径"),
    (r"\basywr\b", "本机用户名"),
]


def _plain(v):
    """Decimal / datetime 等转成可 JSON 序列化的普通类型。"""
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    if isinstance(v, Decimal):
        return float(v)
    return str(v)


def check_safe(payload: str) -> list[str]:
    hits = []
    for pat, label in FORBIDDEN:
        m = re.search(pat, payload)
        if m:
            hits.append(f"{label}: {m.group(0)[:40]}")
    return hits


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=f"presets/public-{date.today().isoformat()}.json")
    ap.add_argument("--include-disabled", action="store_true", help="连未启用的预设一起导出（默认只导出 enabled）")
    args = ap.parse_args()

    dsn = os.environ.get("MEM_DSN", "")
    if not dsn:
        print("请先设置 MEM_DSN（本仓库不内置任何连接串）。", file=sys.stderr)
        return 2

    with psycopg.connect(dsn) as conn:
        presets = conn.execute(
            "select key, kind, ref, group_name, enabled, note from mem.preset_registry"
            + ("" if args.include_disabled else " where enabled = true")
            + " order by group_name, key"
        ).fetchall()
        templates = conn.execute(
            "select key, version, source_type, title, description, template,"
            " output_schema, model, temperature, enabled from mem.prompt_template"
            + ("" if args.include_disabled else " where enabled = true")
            + " order by key, version"
        ).fetchall()

    pkg = {
        "kind": "zhishu-public-presets",
        "version": 1,
        "exported_at": date.today().isoformat(),
        "source_tables": ["mem.preset_registry", "mem.prompt_template"],
        "note": "只含名称/描述/正文/激活条件；不含密钥、DSN 与本机路径。",
        "presets": [
            {"key": k, "kind": kind, "ref": ref, "group": g, "enabled": en, "note": note}
            for (k, kind, ref, g, en, note) in ((_r[0],_r[1],_r[2],_r[3],_r[4],_r[5]) for _r in presets)
        ],
        "prompt_templates": [
            {
                "key": k, "version": v, "source_type": st, "title": t, "description": d,
                "template": tpl, "output_schema": os_, "model": m, "temperature": _plain(temp),
                "enabled": en,
            }
            for (k, v, st, t, d, tpl, os_, m, temp, en) in templates
        ],
    }

    blob = json.dumps(pkg, ensure_ascii=False, indent=2)
    hits = check_safe(blob)
    if hits:
        print("拒绝导出：命中禁用模式 ——", file=sys.stderr)
        for h in hits[:10]:
            print("  -", h, file=sys.stderr)
        return 1

    print(f"将导出 {len(pkg['presets'])} 条预设 + {len(pkg['prompt_templates'])} 条提示词模板：")
    for p in pkg["presets"]:
        print(f"  [preset] {p['key']}  ({p['group']})")
    for t in pkg["prompt_templates"]:
        print(f"  [template] {t['key']} v{t['version']}  {t['title'] or ''}")

    with open(args.out, "w", encoding="utf-8") as f:
        f.write(blob + "\n")
    print(f"已写入 {args.out}（请人工过目后再提交）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
