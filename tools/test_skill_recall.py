"""召回质量回归测试（2026-12-01 定稿基线）。

为什么要留一份在仓库里：`recall()` 的打分逻辑踩过五次坑，每次都靠肉眼看输出发现，
改一次就可能把别的场景改坏。这个文件把「用户真实会说的话 → 应该排第一的 skill」
固化成断言，改完打分逻辑跑一遍就知道有没有退化。

跑法（必须在容器里，宿主缺依赖）：
    docker cp tools/test_skill_recall.py zhishu-mem-app:/tmp/t.py
    docker exec -w /app -e PYTHONPATH=/app zhishu-mem-app python /tmp/t.py

不带 --strict 时只打印，返回码恒 0（当报告用）；
带 --strict 时断言失败返回 1（当 CI 用）。
"""
from __future__ import annotations

import sys

from app.skills import recall

# (用户原话, 期望 Top-1 的 id)。id 可以写全名，也可以只写后缀（`pr-review` 匹配 `mcode/pr-review`）。
CASES: list[tuple[str, str]] = [
    # 审查 / PR 链路
    ("帮我审查这个 PR", "mcode/pr-review"),
    ("这个 diff 能不能合", "mcode/engineering-code-review"),
    ("帮我写个 PR 描述", "mcode/pr-description"),
    ("拆一下这个大 PR", "mcode/engineering-small-prs"),
    ("检查网站 SEO", "fixing-metadata"),
    # 上下文 / 会话
    ("上下文太长老是忘约束", "mcode/long-session-check"),
    ("工具太多了老选错", "mcode/tool-budget-audit"),
    # 需求链路
    ("提个需求要不要做", "mcode/req-intake"),
    ("上线前要检查什么", "mcode/req-ship"),
    # 自动化 / 复盘
    ("同一个毛病老是犯怎么固化", "mcode/taste-to-checks"),
    ("这次改动到底有没有用", "mcode/harness-experiment"),
    # 主题类（本地 skill）
    ("整理 NAS 里的照片", "nas-organizer"),
    ("做一份公众号排版", "gzh-design"),
    ("去 AI 味，按我的风格改", "mcode/making-content"),
]


def _match(got: str, want: str) -> bool:
    return got == want or got.endswith("/" + want) or want.endswith("/" + got)


def main() -> int:
    strict = "--strict" in sys.argv
    passed, failed = 0, []
    for q, want in CASES:
        r = recall(q, limit=3, record=False)
        cands = r.get("candidates") or []
        top = cands[0]["id"] if cands else "(无)"
        ok = _match(top, want)
        mark = "OK  " if ok else "FAIL"
        print(f"{mark} {q}")
        print(f"     期望 {want} / 实际 {top}")
        for c in cands[:3]:
            print(f"       {c['score']:>4}  {c['id']}")
        if ok:
            passed += 1
        else:
            failed.append((q, want, top))
        print()

    print(f"通过 {passed}/{len(CASES)}")
    if failed:
        print("失败清单:")
        for q, want, top in failed:
            print(f"  {q}  期望 {want}  实际 {top}")
        if strict:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
