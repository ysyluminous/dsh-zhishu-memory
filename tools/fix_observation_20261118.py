"""一次性修数据（2026-11-18）：把昨天验收留下的两处不一致补齐。

背景：昨天接替阈值那条时，写侧还没补 `supersede.add()`，所以
  - supersede.jsonl 里没有 8ba7c091 → 55396baf 这条指针（检索因此没隐藏旧条）；
  - review 把 537fadd0 归档到 rejected/ 后没通知 Observation，留下一条指向
    pending 路径的 active 幽灵记录。

本脚本幂等：重复跑不会重复登记（supersede.add 幂等；relocate 目标已存在则跳过）。
只读检查 + 两次追加，不删任何数据。
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, ".")

import psycopg

from app import observation as obs
from app import supersede as sup

OLD = "cloud/owner/20261116-8ba7c091.md"                    # 被接替的旧条
NEW = "cloud/owner/20261118-55396baf.md"                    # 接替它的新条（已过 review）
GHOST = "cloud/owner/pending/20261118-537fadd0.md"          # 幽灵 active（已被 review 归档）
GHOST_TO = "cloud/owner/rejected/20261118-537fadd0.md"      # 它现在真实的路径


def _doc_paths() -> set[str]:
    """线上 mem.doc 现有路径集合（只读）。"""
    from dotenv import load_dotenv
    load_dotenv(".env")
    with psycopg.connect(os.environ["MEM_DSN"], connect_timeout=8) as c, c.cursor() as cur:
        cur.execute("select path from mem.doc where path like %s", ("cloud/owner/%",))
        return {r[0] for r in cur.fetchall()}


def _heal_missing(state: dict, docs: set[str]) -> list[tuple[str, str, str]]:
    """obs 指着的路径在库里不存在 → 按尾部 8 位 id 找到真实路径，跟过去。

    返回 [(old, new, status)]。review 现在会主动 relocate；这里只补历史遗留。
    """
    fixed = []
    for oid, item in list(state.items()):
        if oid in docs:
            continue
        tail = oid.rsplit("-", 1)[-1].replace(".md", "")
        cands = [d for d in docs if d.endswith(f"-{tail}.md")]
        if len(cands) != 1:
            continue
        new = cands[0]
        status = "archived" if "/rejected/" in new else "active"
        obs.relocate(oid, new, item.get("user_id") or "owner", status=status,
                     reason="文档搬家未跟随，2026-11-18 按 id 尾号补齐")
        fixed.append((oid, new, status))
    return fixed


def main() -> int:
    print("== 1. 补 supersede 指针（旧条 → 新条）==")
    before = sup.superseded_ids()
    print("  修补前 superseded_ids =", sorted(before))
    res = sup.add(OLD, NEW, reason="2026-11-18 补登记：显式接替当时漏写 supersede", actor="admin")
    print("  supersede.add ->", res.get("skipped") and "already" or "added")
    print("  修补后 superseded_ids =", sorted(sup.superseded_ids()))

    print("\n== 2. 幽灵记录跟随归档 ==")
    state = obs.load("owner")
    ghost = state.get(GHOST)
    if ghost is None:
        print("  幽灵记录已不存在，跳过")
    else:
        print("  当前 ghost status =", ghost.get("status"), "→ 归档到", GHOST_TO)
        obs.relocate(GHOST, GHOST_TO, "owner", status="archived",
                     reason="review rejected 时未跟随，2026-11-18 补登记")
    state = obs.load("owner")
    print("  归档后仍指向 pending 的 active 记录：",
          [k for k, v in state.items()
           if v.get("status") == "active" and "/pending/" in k] or "无")

    print("\n== 3. 通用补漏：obs 指向的路径在库里不存在就跟着搬 ==")
    docs = _doc_paths()
    fixed = _heal_missing(obs.load("owner"), docs)
    if not fixed:
        print("  没有需要补的")
    for old, new, status in fixed:
        print(f"  {old}\n    -> {new}  status={status}")

    print("\n== 4. 收口核对 ==")
    st = obs.stats("owner")
    print("  观测统计 =", st)
    for k, v in sorted(state.items()):
        print(f"   - {k}  status={v.get('status')}  superseded_by={v.get('superseded_by')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
