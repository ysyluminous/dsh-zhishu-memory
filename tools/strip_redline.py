#!/usr/bin/env python
"""①类红线判据：统计 `logs/gate-strip.jsonl` 里 `no_rule_matched` 的条数。

背景（2026-12-01 定）：`gate-strip.jsonl` 原先只记「确实剥过」的请求，
于是「该剥但白名单没覆盖」的新前缀形态会静默漏过——「①类空召回必须为 0」这条红线
就没有判据。现在 `query_clean.log_strip` 对「以 '[' 开头但没命中任何规则」也记一行，
标 `reason="no_rule_matched"`。

**三态输出（2026-12-01 定，不许让「旧版无字段」被算成 0）**：
    PASS          新版字段在 + no_rule_matched = 0
    FAIL          新版字段在 + no_rule_matched > 0      → P1
    UNVERIFIABLE  日志里没有 reason 字段（旧版）        → 不许算通过，也不许算失败
判定「新版字段在」：取最近 N 行（默认 20），看是否出现 `reason` 或 `empty_after_strip` 键；
一个都没有就是旧版。**UNVERIFIABLE 在报告里要和 FAIL 一样醒目，只是处置不同（等版本生效）。**

通用原则（runbook §17）：任何判据脚本遇到「字段不存在」，一律输出 UNVERIFIABLE，
不许输出 0 / 通过。样本为 0 的「0 次违规」没有意义。

用法：
    python tools/strip_redline.py
    python tools/strip_redline.py --since 2026-12-01
    python tools/strip_redline.py --tail 5        # 打印最近 5 条未命中样本
    python tools/strip_redline.py --version-rows 50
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
    ap.add_argument("--version-rows", type=int, default=20, help="用最近多少行判断日志版本")
    args = ap.parse_args()

    if not LOG.exists():
        print(f"UNVERIFIABLE  log_version=missing  scanned_rows=0  ({LOG} 不存在)")
        return 2

    rows: list[dict] = []
    for line in LOG.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except Exception:
            continue

    # 版本判定：最近 N 行里有没有新版字段。
    # 只用 `reason` 键——`empty_after_strip` 旧版就有，拿它判版本会误判成 new（2026-12-01 实测踩到）。
    recent = rows[-args.version_rows:] if args.version_rows > 0 else rows
    log_version = "new" if any("reason" in r for r in recent) else "old"

    scoped = [r for r in rows if not args.since or str(r.get("at", ""))[:10] >= args.since]
    scanned = len(scoped)

    reasons: Counter[str] = Counter()
    applied: Counter[str] = Counter()
    no_match: list[dict] = []
    for r in scoped:
        reasons[r.get("reason") or ""] += 1
        for name in r.get("applied") or []:
            applied[name] += 1
        if r.get("reason") == "no_rule_matched":
            no_match.append(r)
    bad = reasons.get("no_rule_matched", 0)

    if log_version == "old":
        verdict = "UNVERIFIABLE"
        why = "日志无 reason 字段（旧版 query_clean），判据不成立，等版本生效"
        code = 2
    elif bad == 0:
        verdict = "PASS"
        why = "新版字段在，no_rule_matched = 0"
        code = 0
    else:
        verdict = "FAIL"
        why = f"新版字段在，no_rule_matched = {bad} → P1（看 query_raw 补白名单）"
        code = 1

    print(f"{verdict}  log_version={log_version}  scanned_rows={scanned}  "
          f"no_rule_matched={bad}  stripped={scanned - bad}")
    print(f"  why: {why}")
    if applied:
        print("  applied=" + ", ".join(f"{k}:{v}" for k, v in applied.most_common()))
    if args.tail and no_match:
        print(f"  --- 最近 {min(args.tail, len(no_match))} 条未命中 ---")
        for r in no_match[-args.tail:]:
            print(f"  {r.get('at')}  {str(r.get('query_raw'))[:80]!r}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
