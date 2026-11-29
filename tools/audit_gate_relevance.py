"""gate 注入相关性审计：量化「注入槽位被无关条目占了多少」。

运行：python tools/audit_gate_relevance.py
背景：2026-11-23 复盘发现——以「压缩 compact」为 query 的 gate 结果里
      10 条有 8 条无关（docs/parity、inbox、源码阅读会话），根因是
      文档层 0.35/0.30 相对下限过低、缺少绝对下限。

本脚本对一组真实 query 跑 select_recall，逐条打印 doc 命中及分数构成，
让人肉眼判断「这条该不该进」。不做自动判定（相关性无法用规则给出）。
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import service  # noqa: E402

QUERIES = [
    "压缩 compact summary 上下文 压缩 overview",
    "上下文压缩 触发阈值 渐进 阶梯 40 50 60",
    "CRM 知识库 knowDataSource 数据源",
    "审计 飞轮 top3 集中度 红线",
    "财税 wcl 绩效完工率 报表",
]


def audit(query: str, limit: int = 10) -> None:
    picked = service.select_recall(query, os.environ.get("MEM_DEFAULT_USER", "local"), limit)
    print(f"\n=== {query}  → {len(picked)} 条 ===")
    if not picked:
        print("  (空召回)")
        return
    for i, r in enumerate(picked, 1):
        score = float(r.get("recall_score") or 0)
        base = float(r.get("score") or 0)
        kind = r.get("kind") or r.get("source") or "?"
        title = (r.get("title") or "")[:46]
        rid = str(r.get("id") or "")[:52]
        mode = r.get("recall_mode") or ""
        print(f"  {i:2}. [{score:.3f} base={base:.3f}] {kind:<9} {mode:<18} {title}")
        print(f"      {rid}")


def main() -> None:
    print(f"now = {datetime.now(timezone.utc).isoformat()}")
    print(f"KIND_WEIGHT = {service._KIND_WEIGHT}")
    for q in QUERIES:
        try:
            audit(q)
        except Exception as exc:  # noqa: BLE001
            print(f"\n=== {q} → ERROR {exc}")


if __name__ == "__main__":
    main()
