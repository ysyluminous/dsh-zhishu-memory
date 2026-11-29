"""把 ai-native-self-kernel 的公用预设脱敏后注册进 mem.doc（kind=preset, visibility=public）。

在线化后的分发单元：预设住在库里，面板在线改，install/init.sql 从库里导出。
幂等：重复跑只覆盖同 path 的预设行，不产生重复。

    python tools/preset_seed.py            # 注册预设
    python tools/preset_seed.py --clean    # 删除本脚本登记的预设行
"""
from __future__ import annotations

import hashlib
import os
import re
import sys
from pathlib import Path

import psycopg

KERNEL = Path(r"C:\Users\<user>\Desktop\kownhow\ai-native-self-kernel")
VAULT_ROOT = KERNEL.parent

# group 来源清单：kernel 目录 → 预设分组
PLAN = [
    ("flow", "kernel", "*.md"),
    ("flow", "docs", "*.md"),
    ("template", "templates", "*.md"),
    ("pack", "packs", "*.md"),
    ("skill", ".", "SKILL.md"),
    ("skill", ".", "README.md"),
    ("skill", ".", "AGENTS.md"),
    ("skill", ".", "PRIVACY.md"),
    ("skill", ".", "NOTICE.md"),
    ("skill", "adapters", "*.tmpl"),
]

REDACTIONS = [
    (re.compile(r"C:\\\\?[Uu]sers\\\\+[A-Za-z0-9_.-]+"), "<HOME>"),
    (re.compile(r"C:/[Uu]sers/[A-Za-z0-9_.-]+"), "<HOME>"),
    (re.compile(r"C:\\\\Users\\\\[A-Za-z0-9_.-]+"), "<HOME>"),
    (re.compile(r"C:/Users/[A-Za-z0-9_.-]+"), "<HOME>"),
    (re.compile(r"\basywr\b"), "user"),
    (re.compile(r"\b82\.157\.203\.250\b"), "<PROD_IP>"),
    (re.compile(r"[A-Za-z0-9_-]{32,}"), "<REDACTED>"),
]


def sanitize(text: str) -> str:
    for pat, rep in REDACTIONS:
        text = pat.sub(rep, text)
    return text


def title_of(name: str, body: str) -> str:
    for line in body.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return name


def plan_files():
    for group, sub, pattern in PLAN:
        base = KERNEL / sub if sub != "." else KERNEL
        if group == "pack":
            files = sorted(p for p in base.rglob(pattern) if "sources" not in p.parts)
        else:
            files = sorted(base.glob(pattern))
        for p in files:
            rel = p.relative_to(KERNEL).as_posix()
            yield group, rel, p


def main() -> None:
    dsn = os.environ.get("MEM_PG_DSN", "")
    clean = "--clean" in sys.argv
    with psycopg.connect(dsn) as conn:
        cur = conn.cursor()
        if clean:
            cur.execute("delete from mem.doc where path like 'presets/%%'")
            cur.execute("delete from mem.preset_registry where kind = 'doc' and ref like 'presets/%%'")
            print("cleaned:", cur.rowcount)
            conn.commit()
            return

        n_doc = n_reg = 0
        for group, rel, p in plan_files():
            body = sanitize(p.read_text(encoding="utf-8", errors="ignore"))
            path = f"presets/{group}/{rel}"
            title = title_of(p.name, body)
            h = hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
            cur.execute(
                """
                insert into mem.doc (path, kind, title, body, hash, updated_at, visibility)
                values (%s, 'preset', %s, %s, %s, now(), 'public')
                on conflict (path) do update
                  set kind = 'preset', title = excluded.title, body = excluded.body,
                      hash = excluded.hash, updated_at = now(), visibility = 'public'
                """,
                (path, title, body, h),
            )
            n_doc += 1
            cur.execute(
                """
                insert into mem.preset_registry (key, kind, ref, group_name, note, updated_at)
                values (%s, 'doc', %s, %s, %s, now())
                on conflict (key) do update
                  set ref = excluded.ref, group_name = excluded.group_name, updated_at = now()
                """,
                (f"preset:{path}", path, group, f"seed from kernel/{rel}"),
            )
            n_reg += 1
        conn.commit()
        print(f"preset docs={n_doc} registry={n_reg}")


if __name__ == "__main__":
    main()
