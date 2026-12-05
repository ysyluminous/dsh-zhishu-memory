"""退化检查第六条：同一事项下互相矛盾的 active 结论。

为什么单独测：线上现在没有矛盾对（旧的 0.2 已经被 supersede，这正是想要的状态），
所以用一个**隔离目录**造样本，证明这条检查真的能抓到「0.2 和 0.3 同时 active」。
隔离靠环境变量：MEM_OBS_PATH / MEM_ISSUES_DIR，跑完不影响线上数据。

跑法：
  set MEM_OBS_PATH=<temp-dir>\\iss-test\\obs.jsonl
  set MEM_ISSUES_DIR=<temp-dir>\\iss-test\\issues
  python tests/test_issue_conflict.py
"""

from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TMP = os.environ.get("MEM_TEST_ROOT") or tempfile.mkdtemp(prefix="iss-")
os.environ.setdefault("MEM_OBS_PATH", os.path.join(TMP, "obs.jsonl"))
os.environ.setdefault("MEM_ISSUES_DIR", os.path.join(TMP, "issues"))

from app import issues, observation  # noqa: E402

FAILS: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("[PASS] " if ok else "[FAIL] ") + name + (("  " + detail) if detail else ""))
    if not ok:
        FAILS.append(name)


def main() -> int:
    print("隔离目录:", TMP)

    # 两条相互矛盾、都 active 的结论（真实语义：阈值 0.2 vs 0.3）
    observation.decide("压缩阈值仍为 0.2（DSH 口径）", "decision", "owner", "doc-a",
                       force_new=True)
    observation.decide("压缩阈值改成 0.3（重新评估后定）", "decision", "owner", "doc-b",
                       force_new=True, supersedes=None)
    # 上面第二次若被判成 update 会 supersede doc-a，那就不是「双 active」了，这里强制各自独立
    state = observation.load("owner")
    check("两条结论都是 active", all((state.get(d) or {}).get("status") == "active"
                                     for d in ("doc-a", "doc-b")),
          f"a={state.get('doc-a', {}).get('status')} b={state.get('doc-b', {}).get('status')}")

    issues.ensure_issue("issue-threshold", "压缩阈值口径")
    issues.link("issue-threshold", "doc-a", "belongs", "manual")
    issues.link("issue-threshold", "doc-b", "belongs", "manual")

    rep = issues.degrade_report()
    counts = rep["counts"]
    print("退化 counts:", counts)
    check("抓到 1 条矛盾", counts.get("conflicting_active") == 1, str(counts.get("conflicting_active")))
    detail = (rep["details"].get("conflicting_active") or [{}])[0]
    print("  明细:", detail)
    check("矛盾关键词是「阈值」", detail.get("keys") == ["阈值"], str(detail.get("keys")))
    check("两边数值是 0.2 / 0.3", detail.get("values", {}).get("阈值") == [0.2, 0.3],
          str(detail.get("values")))
    check("提示里说清怎么处理", any("矛盾" in t for t in rep.get("tips") or []))

    # 反向：把其中一条 supersede 掉，矛盾应消失（回到「唯一真源」）
    observation.decide("压缩阈值 0.3 作废，回到 0.2", "decision", "owner", "doc-c",
                       force_new=True, supersedes="doc-b")
    rep2 = issues.degrade_report()
    check("旧条被接替后矛盾归零", rep2["counts"].get("conflicting_active") == 0,
          str(rep2["counts"].get("conflicting_active")))

    print("\nCONCLUSION: " + ("PASS" if not FAILS else f"FAIL ({len(FAILS)}): " + "; ".join(FAILS)))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    raise SystemExit(main())
