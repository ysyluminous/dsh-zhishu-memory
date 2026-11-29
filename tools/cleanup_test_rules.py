"""清掉测试往生产规则层灌进去的假规则（WO-F3）。2026-11-29 夜间维护。

来源：tests/test_rules.py 在全套一起跑时把 cloud/u/*.md 写进了真实 rules.jsonl。
只追加 deleted 墓碑（append-only，不改历史行），墓碑 by 标 test-cleanup 便于追溯。
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app import rules  # noqa: E402

TEST_PATHS = ["cloud/u/pending/a.md", "cloud/u/a.md", "cloud/u/b.md", "cloud/u/c.md"]

state = rules._fold()
print("清理前 active('u') =", [r.get("path") for r in rules.active("u")])
for p in TEST_PATHS:
    rec = state.get(p)
    if rec and rec.get("uid") == "u" and not rec.get("deleted"):
        rules.remove(p)
        print("墓碑", p)
print("清理后 active('u') =", [r.get("path") for r in rules.active("u")])
print("rules.jsonl =", rules._PATH, "行数", len(rules._PATH.read_bytes().decode("utf-8", "replace").splitlines()))
