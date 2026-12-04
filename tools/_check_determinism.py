# -*- coding: utf-8 -*-
"""无随机性校验（t-20261201-256712）：两次 bench 结果剥离耗时字段后必须完全一致。"""
from __future__ import annotations

import json
import sys

VOLATILE = {"elapsed_s", "recall_s", "total_time_s", "avg_time_s"}


def strip(o):
    if isinstance(o, dict):
        return {k: strip(v) for k, v in o.items() if k not in VOLATILE}
    if isinstance(o, list):
        return [strip(v) for v in o]
    return o


def load(path):
    text = open(path, encoding="utf-8-sig", errors="replace").read()
    return strip(json.loads(text[text.index("{"):]))


a = load(sys.argv[1])
b = load(sys.argv[2])
same = a == b
print(json.dumps({
    "deterministic": same,
    "summary_run1": a["summary"],
    "summary_run2": b["summary"],
}, ensure_ascii=False, indent=2))
sys.exit(0 if same else 1)
