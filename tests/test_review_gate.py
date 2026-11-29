"""v1 review-gated 的验收用例（走 service，不连 MCP 层；自带清理）。

运行：python memory-mcp/tests/test_review_gate.py
六条对应 docs 里的验收：污染拦截 / 审核放行 / 冲突打回 / 无出处打回 / 积压可见 / 回归。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import service  # noqa: E402

U = "zz-v1-test"


def _cleanup() -> None:
    try:
        with service._conn(service.MEM_DSN) as c:
            with c.cursor() as cur:
                cur.execute("delete from mem.edge where user_id=%s", (U,))
                cur.execute("delete from mem.doc where user_id=%s", (U,))
                cur.execute("delete from mem.entity where user_id=%s", (U,))
            c.commit()
    except Exception:
        pass


def run() -> None:
    _cleanup()
    checks: list[bool] = []

    def check(name: str, cond: bool, detail: str = "") -> None:
        checks.append(bool(cond))
        print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))

    # 1) 污染拦截：错结论默认搜不到，include_pending 才搜得到
    r1 = service.remember(U, "wealth 六条全绿是白名单给的，这个判断是错的", kind="decision", topics="wealth")
    check("1a 写入落 pending/", "/pending/" in r1["id"], r1["id"])
    check("1b 默认检索搜不到", service.search("wealth 六条全绿", U, limit=5)["count"] == 0)
    check("1c include_pending 搜得到",
          service.search("wealth 六条全绿", U, limit=5, include_pending=True)["count"] >= 1)

    # 2) 审核放行
    r2 = service.remember(U, "wealth 四条是 login，证据 docs/org/tech/release-shas.md:44",
                          kind="decision", topics="wealth")
    rev2 = service.review(U, r2["id"])
    check("2a review 通过", rev2.get("ok") is True, str(rev2.get("problems_skipped")))
    check("2b 已移出 pending", "/pending/" not in rev2.get("id", ""))
    check("2c 正式检索能搜到",
          any(x["id"] == rev2["id"] for x in service.search("wealth 六条全绿", U, limit=5)["results"]))

    # 3) 冲突打回
    r3 = service.remember(U, "wealth 六条全绿不是那回事，应该作废；出处 docs/org/tech/release-shas.md:44",
                          kind="decision", topics="wealth")
    rev3 = service.review(U, r3["id"])
    check("3a 冲突被打回", rev3.get("ok") is False and rev3.get("decision") == "rejected")
    check("3b reason 指出冲突对象",
          any("冲突" in p and rev2["id"] in p for p in rev3.get("problems", [])), str(rev3.get("problems")))

    # 4) 无出处打回
    r4 = service.remember(U, "随手一句没有出处的结论", kind="decision")
    rev4 = service.review(U, r4["id"])
    check("4 无出处被打回", rev4.get("ok") is False and any("出处" in p for p in rev4.get("problems", [])))

    # 5) 积压可见
    p = service.pending_summary(U)
    check("5 能数出条数与最老年龄", p["count"] >= 2 and p["oldest_age_hours"] is not None,
          f"count={p['count']} age_h={p['oldest_age_hours']}")

    # 6) 回归：正式区不受影响
    check("6 正式区检索未受影响", service.search("往返自检", "owner", limit=3)["count"] >= 1)

    _cleanup()
    total = len(checks)
    print(f"\n通过 {sum(checks)}/{total}")
    if not all(checks):
        raise SystemExit(1)


if __name__ == "__main__":
    run()
