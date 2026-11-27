"""每日「不带 key 的请求数」统计（只读，不改任何行为）。

为什么有它（2026-11-26 定）：`MEM_REQUIRE_KEY=0` 期间，不带 key 的请求会落到默认用户，
等于本机任何脚本都能无鉴权读写记忆库——这是「假鉴权」。开关还没翻之前，这个风险必须**量化**，
不能靠感觉：每天统计一次不带 key 的请求数，>0 就报审计。

数据源是服务自己的 `logs/mcp-audit.jsonl`（每条带 auth / kf / ua / t），只读，不查库、不改库。

用法：
    python tools/keyless_report.py            # 今天
    python tools/keyless_report.py --day 2026-11-26
    python tools/keyless_report.py --all      # 按天全量
"""
from __future__ import annotations

import argparse
import collections
import json
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
AUDIT = REPO / "logs" / "mcp-audit.jsonl"


def load() -> list[dict]:
    out = []
    if not AUDIT.exists():
        return out
    with AUDIT.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except Exception:
                continue
    return out


def summarize(rows: list[dict], day: str) -> dict:
    same = [r for r in rows if str(r.get("t") or "").startswith(day)]
    keyless = [r for r in same if str(r.get("auth") or "default") != "key"]
    per_ua = collections.Counter(str(r.get("ua") or "-") for r in keyless)
    per_tool = collections.Counter(str(r.get("tool") or r.get("k") or "-") for r in keyless)
    return {
        "day": day,
        "total": len(same),
        "keyless": len(keyless),
        "keyed": len(same) - len(keyless),
        "by_ua": per_ua.most_common(6),
        "by_tool": per_tool.most_common(6),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", default="")
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()
    rows = load()
    if not rows:
        print(f"FATAL 没有审计数据：{AUDIT}")
        return 2

    if args.all:
        days = sorted({str(r.get("t") or "")[:10] for r in rows if r.get("t")})
        for d in days:
            s = summarize(rows, d)
            print(f"{s['day']} total={s['total']:5d} keyless={s['keyless']:5d} keyed={s['keyed']:5d} "
                  f"top_ua={s['by_ua'][:2]}")
        return 0

    day = args.day or date.today().isoformat()
    s = summarize(rows, day)
    print(f"DAY {s['day']}  total={s['total']}  keyless={s['keyless']}  keyed={s['keyed']}")
    print(f"KEYLESS_BY_UA {s['by_ua']}")
    print(f"KEYLESS_BY_TOOL {s['by_tool']}")
    print("VERDICT", "有绕过 key 的请求" if s["keyless"] else "本日无不带 key 的请求")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
