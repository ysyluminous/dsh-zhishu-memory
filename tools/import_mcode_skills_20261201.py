"""一次性导入 mcode-stack（MiniMax-AI/mcode-stack）的 33 个 skill 到 mem.skill。

为什么单独写脚本、不走 import_local：
- 本地 skill 靠 frontmatter 猜分类就够，mcode 这批数量多且分类高度集中（一半是 review），
  靠关键词猜会全部落到「审查类」，等于没分类。所以分类/标签/优先级/适合不适合场景
  **逐条人工过一遍**写死在这张表里，脚本只负责搬运。
- id 统一加 `mcode/` 前缀：本地 skill 里以后可能出现同名（如 pr-review），前缀保住来源可辨。
- 正文照旧进 mem.doc(kind='skill')，与本地 skill 共用版本历史与全文检索。

用法：
    python tools/import_mcode_skills_20261201.py /tmp/mcode-skills [--dry]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.skills import _parse_frontmatter, save_skill  # noqa: E402

SOURCE = "mcode-stack"
PREFIX = "mcode/"

# id 短名 → (分类, 标签, 优先级, 适合场景, 不适合场景)
# 分类沿用既有 7 类（审查/工程/主题/写作/规划/上下文/工具），不新造桶。
SPEC: dict[str, tuple[str, list[str], int, str, str]] = {
    # ── 审查类：找问题、把关、体检 ──────────────────────────────────────────
    "pr-review": (
        "审查类", ["pr", "review", "git", "github", "gitlab", "merge"], 80,
        "用户说「帮我审一下这个 PR」「看下这个分支能不能合」「review 这个 MR」，"
        "或 MCode Review 流水线要跑一遍审查",
        "只是要写 PR 描述（用 pr-description）、只是要把大 PR 拆小（用 engineering-small-prs）",
    ),
    "engineering-code-review": (
        "审查类", ["code-review", "diff", "quality", "risk", "approval"], 85,
        "用户说「review 这段代码」「这个 diff 能合吗」「LGTM？」「这个改动安全吗」，"
        "或要看一个本地 diff 的工程质量、设计、测试、可维护性",
        "要写 PR 描述、要拆 PR、要改面向用户的文档说明",
    ),
    "independent-review": (
        "审查类", ["second-opinion", "clean-context", "diff", "merge"], 70,
        "agent 刚写完实现、合并之前想要一份「干净上下文」的第二意见，"
        "或用户要求独立复审 / 换个角度看这个 diff",
        "已经在同一上下文里审过一遍、只想要措辞润色",
    ),
    "evidence-first-review": (
        "审查类", ["evidence", "verification", "agent-output", "falsify"], 75,
        "agent 或 subagent 报告「任务完成」，要先看证据再看它的总结，"
        "再决定要不要采纳结论 / 合并它的 PR",
        "自己动手写代码、自己排查 bug，不需要验收别人的产出",
    ),
    "engineering-review-comments": (
        "审查类", ["review-comment", "wording", "severity", "tone"], 60,
        "要把粗糙的 review 笔记整理成清楚、客气、带严重级别的评论；"
        "或作者已经反驳、要重新措辞",
        "做完整的代码审查（用 engineering-code-review）",
    ),
    "engineering-review-feedback": (
        "审查类", ["review-reply", "author-side", "disagreement"], 60,
        "你是被 review 的一方，要回复评论、解释分歧、总结这一轮改了哪些",
        "自己是 reviewer、要写评论（用 engineering-review-comments）",
    ),
    "engineering-emergency-changes": (
        "审查类", ["hotfix", "incident", "fast-track", "qualification"], 55,
        "有人说了「紧急上线」「hotfix」「生产事故」「今天必须发」「跳过 review」，"
        "要判断这件事够不够格走快速通道",
        "只是赶进度、软 deadline、普通优先级高；也不用于直接放行不做审查",
    ),
    "pr-quiz": (
        "审查类", ["quiz", "author-understanding", "pipeline"], 40,
        "MCode Review 流水线明确要求给 PR 作者出一份理解测验题",
        "自己手工审 PR、写 PR 描述",
    ),
    "trajectory-review": (
        "审查类", ["trajectory", "process", "agent", "retrospective"], 65,
        "agent 任务完成或失败之后，要看它「怎么做到的」：调了哪些工具、绕了什么路、"
        "哪些假设没验证，而不只是结果对不对",
        "只看最终 diff 的代码质量（用 engineering-code-review）",
    ),
    "review-capacity-check": (
        "审查类", ["capacity", "backlog", "parallel", "weekly"], 50,
        "准备再开一批并行会话 / subagent 之前、一天下来堆了很多 agent PR 要收尾、"
        "周复盘想看「产出是不是超过我们能背书的量」",
        "审单个 PR 的代码质量",
    ),
    "taste-to-checks": (
        "审查类", ["automation", "lint", "hook", "ci", "repeat-mistake"], 70,
        "同一个问题反复纠正 agent（import 顺序、命名、禁用 API、缺测试），"
        "或同一条 review 意见第二次出现在另一个 PR 上",
        "只想过一次嘴瘾、不打算固化成检查",
    ),
    "harness-experiment": (
        "审查类", ["eval", "experiment", "harness", "cache", "tokens"], 55,
        "改 prompt / 工具 / skill / subagent 结构 / 压缩策略的前后，"
        "想量化「这次改动到底有没有用」",
        "没有可比基线、只跑一次就想下结论",
    ),
    "pr-review-ci": (
        "审查类", ["ci", "github-actions", "gitlab-ci", "onboarding", "troubleshoot"], 60,
        "要把 MCode Review 接到 GitHub Actions 或 GitLab CI、升级或回滚插件版本、"
        "改仓库规则包 / 语言 / 模型 / 影子或强制阶段、或排查一次跑失败的 review",
        "只想手工审一个 PR（用 pr-review）",
    ),
    "pr-review-tuning": (
        "审查类", ["review-bot", "tuning", "backtest", "metrics"], 55,
        "每周复盘 review bot 的表现：PR 里评论太吵、该抓的没抓到、想提最多三条规则改动并回测",
        "第一次接入 CI（用 pr-review-ci）",
    ),

    # ── 上下文类：管 AI 自身的上下文 / 会话 / token ─────────────────────────
    "context-tax-audit": (
        "上下文类", ["context", "cache", "prompt", "tokens", "overhead"], 75,
        "要审查一个 agent 每次请求到底塞了什么（系统提示、环境信息、skill 列表、工具定义、"
        "每轮上下文块）、缓存命中率低、或想砍每轮固定开销",
        "想改具体业务代码；也不用于单纯统计 token 用量",
    ),
    "tool-budget-audit": (
        "上下文类", ["tools", "mcp", "context", "trim", "tool-search"], 65,
        "agent 工具或 MCP server 太多、老是选错工具、工具输出把上下文吃爆，"
        "要决定裁剪目录 / 加工具检索 / 加程序化调用",
        "工具数量很少、上下文不是瓶颈",
    ),
    "long-session-check": (
        "上下文类", ["session", "compaction", "memory", "long-context"], 65,
        "长会话开始忘约束、压缩过几次之后、或要审查一个 agent 的压缩与记忆设计",
        "短会话、单轮问答",
    ),
    "long-command-check": (
        "上下文类", ["shell", "background-task", "timeout", "polling"], 55,
        "要设计或审查 agent 的 shell / 后台任务工具；或 agent 卡在 dev server、"
        "长构建、长测试上不动",
        "命令都是秒回的小命令",
    ),
    "handoff-doc": (
        "上下文类", ["handoff", "cross-session", "brief", "progress-doc"], 70,
        "换任务、压缩过几次、清会话之前，要写一份让新会话或另一个人不看聊天记录就能接手的文档",
        "当前会话还要继续用、上下文没丢",
    ),

    # ── 规划类：动手前想清楚 / 拆解 / 委派 / 需求链路 ───────────────────────
    "agent-brief": (
        "规划类", ["delegation", "brief", "subagent", "scope"], 70,
        "要把一件不简单的活交给 agent 或 subagent，动手前先写清楚赌注、自己的假设、"
        "目标与边界、什么算「验证过」",
        "任务只有一步、结果不需要判断",
    ),
    "subagent-split-check": (
        "规划类", ["subagent", "split", "multi-agent", "architecture"], 60,
        "判断一件事该交给 subagent 还是留在主循环；设计多 agent 架构；"
        "审查现有 subagent 集合里哪些该收回",
        "只有一个 agent、不打算并行",
    ),
    "engineering-small-prs": (
        "规划类", ["split", "stacked-pr", "reviewable", "sequence"], 65,
        "大功能 / 重构 / 迁移要拆成能被审的小 PR；用户说「这个 diff 太大了」「怎么拆」",
        "做完整代码审查（用 engineering-code-review）",
    ),
    "req-intake": (
        "规划类", ["requirement", "intake", "expected-outcome", "feishu"], 70,
        "有人提需求（「提需求」「我想要」「能不能加」），或需求一开始就没文档没工作项，"
        "要先挑战值不值得做并写下可验证的预期效果",
        "需求已经立项、文档和预期效果都齐了",
    ),
    "req-design": (
        "规划类", ["design", "options", "decision-record", "blast-radius"], 65,
        "需求已排期、开工前定方案；用户问「方案怎么定」「这个改动会影响哪些地方」",
        "需求还没受理、连值不值得做都没确认（先用 req-intake）",
    ),
    "req-prioritize": (
        "规划类", ["priority", "scheduling", "wip", "tradeoff"], 55,
        "已受理的需求要排优先级、和当前在手工作对比成本影响风险；用户问「能不能插队」",
        "需求还没受理",
    ),
    "req-ship": (
        "规划类", ["release", "readiness", "rollback", "dod"], 60,
        "上线前做就绪检查（回滚方案、可观测性、完成定义 DoD），证据齐了再推进工作项状态；"
        "用户问「可以上线了吗」",
        "还在写方案阶段；也不用于上线后验收效果",
    ),
    "req-outcome": (
        "规划类", ["outcome", "acceptance", "close", "evidence"], 55,
        "上线观察窗口到了，要对照当初写的预期效果收证据验收；"
        "用户问「这个需求效果怎么样」「可以关了吗」",
        "需求刚提出来、还没有预期效果基线",
    ),
    "req-track": (
        "规划类", ["tracking", "status", "work-item", "followup"], 45,
        "需求在跑的过程中要跟进状态、更新工作项、把卡点记下来",
        "需求已经关闭或还没受理",
    ),
    "lifting-loops": (
        "规划类", ["automation", "loop", "manual-step", "leverage"], 60,
        "发现用户反复在当 agent 的人工环节（重试、判断输出、批准、搬上下文、手工起同一个任务），"
        "想把人从循环里摘出来",
        "只是一次性的手工操作，不会重复",
    ),

    # ── 写作类：产出给人看的材料 ────────────────────────────────────────────
    "pr-description": (
        "写作类", ["pr-description", "template", "changelog"], 65,
        "开 PR 要写描述、MCode Review 提示描述缺章节、或用户直接说「帮我写个 PR 描述」",
        "写 commit message 或变更总结（用 engineering-change-descriptions）",
    ),
    "engineering-change-descriptions": (
        "写作类", ["commit-message", "changelog", "diff-summary"], 65,
        "写 / 改 / 审 PR 或 CL 的描述、commit message、代码变更总结，要讲清改了什么、为什么改",
        "代码审查、拆 PR、改写面向用户的发布说明",
    ),
    "making-content": (
        "写作类", ["rewrite", "de-ai", "xiaohongshu", "short-video", "tone"], 70,
        "用户说「按我的风格改」「去 AI 味」「润色」「帮我改改」，"
        "或要做小红书图文、短视频文案",
        "写技术文档、PR 描述、代码注释",
    ),
    "magic-move-deck": (
        "写作类", ["deck", "slides", "html", "motion", "architecture-diagram"], 55,
        "要做 Keynote 那种 Magic Move 效果的架构 / 流程演示 deck，单文件离线 HTML，"
        "两页共有的元素会变形飞过去而不是淡入淡出",
        "要可编辑的 .pptx（用 workbuddy-pptx）；也不用于纯静态图文",
    ),
}


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/mcode-skills")
    dry = "--dry" in sys.argv
    if not root.is_dir():
        print(f"目录不存在: {root}")
        return 1

    files = {p.stem: p for p in sorted(root.glob("*.md"))}
    print(f"发现 {len(files)} 个 SKILL.md，人工表登记 {len(SPEC)} 条")

    missing = sorted(set(files) - set(SPEC))
    extra = sorted(set(SPEC) - set(files))
    if missing:
        print(f"⚠ 未在人工表登记（会被跳过）: {missing}")
    if extra:
        print(f"⚠ 人工表有但文件不存在: {extra}")

    ok, skipped, failed = [], [], []
    for name in sorted(set(files) & set(SPEC)):
        cat, tags, priority, when, when_not = SPEC[name]
        text = files[name].read_text(encoding="utf-8", errors="replace")
        meta, body = _parse_frontmatter(text)
        title = (meta.get("name") or name).strip() or name
        desc = (meta.get("description") or "").strip()
        if dry:
            print(f"  [dry] {PREFIX}{name:<34} {cat} p{priority} body={len(body)}B tags={tags}")
            continue
        try:
            r = save_skill(f"{PREFIX}{name}", title=title, description=desc, body=body,
                           category=cat, tags=tags, source=SOURCE, when_to_use=when,
                           when_not=when_not, priority=priority, pinned=False,
                           note=f"mcode-stack/{name}")
            (ok if r.get("changed") or r.get("version") == 1 else skipped).append(name)
        except Exception as exc:  # noqa: BLE001
            failed.append((name, str(exc)[:160]))

    print(f"\nimported={len(ok)} skipped={len(skipped)} failed={len(failed)}")
    for n, e in failed:
        print(f"  FAIL {n}: {e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
