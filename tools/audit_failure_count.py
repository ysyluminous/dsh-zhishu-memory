#!/usr/bin/env python
"""audit_failure_count.py — 从 mcp-audit.jsonl 数「真失败」，按固定判据，不靠人解释。

判据（ 2026-11-27 定，唯一口径）：
    **只有 `e` 不是字面 `ok=false` 的 `ok=false` 才算失败。**

为什么需要这个判据：`review` 的业务分支（`service.py:3645` skip、`:3699` reject）
在 2026-11-27 之前返回 `ok: False`，而返回值里没有 `error` 键，
审计中间件（`mcp_audit.py:255-257`）只能把 `e` 写成字面 `ok=false`。
所以「ok=false」这个字段把「业务拒绝/跳过」和「调用失败」混在一起，
直接数 ok=false 会得出 27.9% 这种假警报（真失败 3/215 = 1.4%）。

ⓘ 改口径之后的读法（ 2026-11-27 第三条）：
    四件改动上线后，`ok=false` 数量若从两位数掉到个位数，**属预期，不是失败率改善**。
    那是业务结果不再记成失败，不是质量问题变好了。日报里别写成「质量提升」。

用法：
    python tools/audit_failure_count.py                # 今天 vs 全历史
    python tools/audit_failure_count.py --date 2026-11-27
    python tools/audit_failure_count.py --json         # 给日报机器读

判据之外的已知边界：
  · `e` 为空字符串的 `ok=false`（老记录里没有）按失败计——空原因不等于有原因；
  · `k != "tool"` 的行（session / list 事件）不参与统计，只看工具调用；
  · 2026-11-27 之前的 `ok=false` 含业务结果，历史数不重算（ 2026-11-27 第五条）。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import sys
from collections import Counter

DEFAULT_LOG = pathlib.Path(__file__).resolve().parents[1] / "logs" / "mcp-audit.jsonl"
BUSINESS_MARK = "ok=false"


def load(path: pathlib.Path) -> tuple[list[dict], int]:
    rows: list[dict] = []
    bad = 0
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                bad += 1
    return rows, bad


def is_failure(row: dict) -> bool:
    """唯一判据：ok is False 且 e 不是字面 ok=false。"""
    if row.get("ok") is not False:
        return False
    e = (row.get("e") or "").strip()
    return e != BUSINESS_MARK


def is_business(row: dict) -> bool:
    """业务结果：ok is False 但 e 就是字面 ok=false（reject / skip 的老返回）。"""
    return row.get("ok") is False and (row.get("e") or "").strip() == BUSINESS_MARK


def summarize(rows: list[dict]) -> dict:
    tools = [r for r in rows if r.get("k", "tool") == "tool"]
    fails = [r for r in tools if is_failure(r)]
    biz = [r for r in tools if is_business(r)]
    causes = Counter((r.get("e") or "<空原因>").strip()[:120] for r in fails)
    return {
        "tool_calls": len(tools),
        "ok_true": sum(1 for r in tools if r.get("ok") is True),
        "failures": len(fails),
        "business_ok_false": len(biz),
        "failure_rate": round(len(fails) / len(tools) * 100, 2) if tools else 0.0,
        "causes": causes.most_common(10),
        "failure_rows": [
            {"t": r.get("t"), "tool": r.get("tool"), "ua": r.get("ua"), "e": (r.get("e") or "")[:160]}
            for r in fails[-15:]
        ],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default=str(DEFAULT_LOG))
    ap.add_argument("--date", default="", help="YYYY-MM-DD，默认今天（本机时区）")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    path = pathlib.Path(args.file)
    if not path.exists():
        print(f"日志不存在：{path}", file=sys.stderr)
        return 2
    day = args.date or dt.datetime.now().strftime("%Y-%m-%d")
    rows, bad = load(path)
    today = [r for r in rows if (r.get("t") or "")[:10] == day]
    all_sum = summarize(rows)
    day_sum = summarize(today)

    if args.json:
        print(json.dumps({"date": day, "today": day_sum, "all": all_sum,
                          "unparsable_lines": bad}, ensure_ascii=False))
        return 0

    print(f"判据：ok=false 且 e 不是字面 {BUSINESS_MARK} → 失败（其余 ok=false 是业务结果）")
    print(f"今天（{day}）失败数：{day_sum['failures']}")
    print(f"全历史失败数：{all_sum['failures']}")
    print("原因去重：")
    if all_sum["causes"]:
        for i, (cause, n) in enumerate(all_sum["causes"], 1):
            print(f"  {i}. {n} 次 · {cause}")
    else:
        print("  无")
    print(f"\n参照：全历史工具调用 {all_sum['tool_calls']} 次，"
          f"ok=false 共 {all_sum['failures'] + all_sum['business_ok_false']} 条，"
          f"其中业务结果 {all_sum['business_ok_false']} 条；真失败率 {all_sum['failure_rate']}%")
    print(f"今天：调用 {day_sum['tool_calls']} 次，真失败 {day_sum['failures']} 次，"
          f"被算成失败的业务结果 {day_sum['business_ok_false']} 条")
    if bad:
        print(f"⚠ 有 {bad} 行无法解析，未计入")
    print("\nⓘ 11-27 之前的 ok=false 含业务结果，历史数不重算（审计按脚注处理）。")
    print("ⓘ 口径改动上线后若 ok=false 掉到个位数：属预期，不是失败率改善。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
