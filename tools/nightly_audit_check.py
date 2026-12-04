#!/usr/bin/env python3
"""对账链完整性检查（t-20261202-1d298a 验收用）：连续 N 天 audit json 存在且字段完整。

用法：python tools/nightly_audit_check.py [--days 7] [--start 2026-11-27]
只读 data/audit/*.json，不改任何东西。
"""
from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIT_DIR = ROOT / "data" / "audit"

REQUIRED = ["day", "generated_at", "doc", "queue", "gate",
            "supersede", "dup_extract", "conv_gap", "diff_count", "diffs"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--start", default="2026-11-27")
    a = ap.parse_args()

    d0 = date.fromisoformat(a.start)
    rows, bad = [], []
    for i in range(a.days):
        d = (d0 + timedelta(days=i)).isoformat()
        p = AUDIT_DIR / f"audit-{d}.json"
        if not p.exists():
            bad.append((d, "缺失"))
            continue
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            bad.append((d, f"JSON 损坏: {exc}"))
            continue
        miss = [k for k in REQUIRED if k not in rec]
        doc_ok = rec.get("doc", {}).get("match")
        if miss or not doc_ok:
            bad.append((d, f"字段缺={miss} doc_match={doc_ok}"))
            continue
        rows.append((d, rec["doc"]["total"], rec["doc"]["sum_kind"],
                     rec["gate"]["calls"], rec["supersede"]["ok"],
                     rec["conv_gap"]["message"]["gap_days"], rec["diff_count"]))

    print(f"窗口 {a.start} ~ {(d0 + timedelta(days=a.days - 1)).isoformat()}  天数={a.days}")
    print(f"{'日期':<12}{'doc_total':>10}{'Σkind':>8}{'gate调用':>9}{'链OK':>6}{'断档天':>7}{'差异':>5}")
    for r in rows:
        print(f"{r[0]:<12}{r[1]:>10}{r[2]:>8}{r[3]:>9}{str(r[4]):>6}{str(r[5]):>7}{r[6]:>5}")
    print(f"\n通过 {len(rows)}/{a.days}" + ("" if not bad else f"；异常：{bad}"))
    return 0 if len(rows) == a.days and not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
