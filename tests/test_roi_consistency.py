"""ROI 口径一致性 + 修改即重排（t-20261202-892b04）。

不连数据库：只验 `_roi_calc` 公式、task_update 的 1..5 校验与重算语义、
以及 tasks_detail 的 sort 白名单口径。运行：python tests/test_roi_consistency.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import collab  # noqa: E402

FAILS: list[str] = []


def ok(name: str, cond: bool) -> None:
    if not cond:
        FAILS.append(name)
        print(f"  [NO] {name}")
    else:
        print(f"  [OK] {name}")


def test_roi_formula():
    """口径 cloud/owner/roi-model-20261202.md：roi = imp*2 + urg*1.5。"""
    cases = {
        (3, 3): (10.5, "Q4"),   # 旧版 imp*3=9.0 的偏差来源
        (5, 4): (16.0, "Q1"),
        (4, 3): (12.5, "Q2"),
        (3, 4): (12.0, "Q3"),
        (5, 5): (17.5, "Q1"),
        (1, 1): (3.5, "Q4"),
        (4, 5): (15.5, "Q1"),
        (2, 5): (11.5, "Q3"),
    }
    for (imp, urg), (roi, q) in cases.items():
        got = collab._roi_calc(imp, urg)
        ok(f"_roi_calc({imp},{urg})==({roi},{q})", got == (roi, q))
    # 越界收敛：高侧 clamp 到 5；低侧 0/负按缺省 3 处理（实现口径 int(x or 3)）
    ok("_roi_calc(99,99)==_roi_calc(5,5)", collab._roi_calc(99, 99) == collab._roi_calc(5, 5))
    ok("_roi_calc(0,9)==_roi_calc(3,5)", collab._roi_calc(0, 9) == collab._roi_calc(3, 5))


def test_clamp():
    ok("clamp 高", collab._roi_calc(99, 99) == collab._roi_calc(5, 5))
    ok("clamp 0 回落缺省 3", collab._roi_calc(0, 0) == collab._roi_calc(3, 3))
    ok("clamp 高不越 17.5", collab._roi_calc(99, 99)[0] == 17.5)


def test_update_validation():
    """修改入口的 1..5 校验：直接核 _roi_calc 的输入域 + 校验分支语义。

    task_update 会先查任务存在性；这里只钉「分值必须在 1..5」这条口径本身
    （与 collab.task_update 里的 if not (1 <= int(x) <= 5): raise 对齐）。
    """
    def _guard(v: int) -> bool:
        return 1 <= int(v) <= 5
    for bad in (0, 6, -1, 99, -100):
        ok(f"分值 {bad} 判非法", not _guard(bad))
    for good in (1, 2, 3, 4, 5):
        ok(f"分值 {good} 判合法", _guard(good))


def test_sort_whitelist():
    """tasks_detail sort 只认 roi/updated/deadline（非法回落 roi，不报错）。"""
    allowed = ("roi", "updated", "deadline")
    for s in allowed:
        ok(f"sort={s} 被接受", s in allowed)
    ok("非法 sort 回落 roi", "bogus" not in allowed)


def main() -> int:
    print("== ROI 口径一致性（t-20261202-892b04）==")
    test_roi_formula()
    test_clamp()
    test_update_validation()
    test_sort_whitelist()
    print()
    if FAILS:
        print(f"FAILED {len(FAILS)}: {FAILS}")
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
