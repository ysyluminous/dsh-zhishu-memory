#!/usr/bin/env python
"""①类红线判据：统计 `logs/gate-strip.jsonl` 里 `no_rule_matched` 的条数。

背景（2026-12-01 定）：`gate-strip.jsonl` 原先只记「确实剥过」的请求，
于是「该剥但白名单没覆盖」的新前缀形态会静默漏过——「①类空召回必须为 0」这条红线
就没有判据。现在 `query_clean.log_strip` 对「以 '[' 开头但没命中任何规则」也记一行，
标 `reason="no_rule_matched"`。

判据：
- `no_rule_matched = 0` → 通过；
- `> 0` → 有新的前缀形态进来，按 P1 处理：看 `query_raw` 前 80 字，补白名单规则或确认不该剥。

用法：
    python tools/strip_redline.py                 # 全量
    python tools/strip_redline.py --since 2026-12-01
    python tools/strip_redline.py --tail 5        # 顺便打印最近 5 条未命中样本
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

LOG = Path(__file__).resolve().parent.parent / "logs" / "gate-strip.jsonl"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="", help="只统计该日期及之后的记录，如 2026-12-01")
    ap.add_argument("--tail", type=int, default=0, help="额外打印最近 N 条未命中样本")
    args = ap.parse_args()

    if not LOG.exists():
        print(f"NO_LOG {LOG}")
        return 2

    total = 0
    reasons: Counter[str] = Counter()
    applied: Counter[str] = Counter()
    no_match: list[dict] = []
    for line in LOG.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except Exception:
            continue
        if args.since and str(row.get("at", ""))[:10] < args.since:
            continue
        total += 1
        reasons[row.get("reason") or ""] += 1
        for name in row.get("applied") or []:
            applied[name] += 1
        if row.get("reason") == "no_rule_matched":
            no_match.append(row)

    print(f"total={total}  no_rule_matched={reasons.get('no_rule_matched', 0)}  "
          f"stripped={total - reasons.get('no_rule_matched', 0)}")
    if applied:
        print("applied=" + ", ".join(f"{k}:{v}" for k, v in applied.most_common()))
    if args.tail and no_match:
        print(f"--- 最近 {min(args.tail, len(no_match))} 条未命中 ---")
        for row in no_match[-args.tail:]:
            print(f"{row.get('at')}  {str(row.get('query_raw'))[:80]!r}")
    return 0 if reasons.get("no_rule_matched", 0) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
