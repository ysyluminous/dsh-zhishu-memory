"""Skill 库的 MCP 工具：让 AI 在干活时能「按需发现 → 按需加载」。

2026-12-01 用户定的核心矛盾：
- 37+ 个本地 skill 的 description 常驻系统提示，每轮都吃 token；
- 但真正用得上的是当次任务那 1~2 个，其余全是背景噪音。

所以工具分三档，**严格区分"看元数据"和"取正文"**：
- `skill_recall(query)` → 候选 3 条，只给 title/description/when_to_use/when_not。
  这是"先判断要不要用"，成本约 200~400 字。
- `skill_list(category/tag)` → 按分类或标签列清单，同样只有元数据。
  这是"我知道要找哪一类，但不知道叫什么"。
- `skill_get(id)` → 取全文。**只在确定要用时调**，这才是真正花钱的那一步，
  同时自动记一次 hit（load），用于日后复盘哪些 skill 常被用、哪些是僵尸。

与 gate 的关系：skill 不参与 gate 的无条件注入（那是 rule/redline 的活儿）。
skill 是"工具书"，需要时自己翻，不该每轮塞进上下文。
"""
from __future__ import annotations

import logging
from typing import Any

from . import skills

log = logging.getLogger("dsh-zhishu-memory.skills-mcp")


def register_skills_tools(mcp, need_user) -> None:  # noqa: ANN001
    """need_user 由 app/mcp_server.py 注入（`_need_user`，沿用 API key 认人）。"""

    @mcp.tool
    def skill_recall(query: str, category: str = "", limit: int = 3) -> dict[str, Any]:
        """【先想清楚要不要用 skill】用当前任务的原话召回最贴的 skill，只返回元数据。

        什么时候调：接到一个任务、准备动手前。把用户原话或任务一句话传进来。
        返回值里每条只有 title / description / when_to_use / when_not，**没有正文**——
        先看「适合场景」和「不适合场景」，判断这条到底适用不适用。
        确定要用哪一个，再调 skill_get(id) 取全文。不要靠 description 猜内容直接开工。

        本调用会记一次 recall 命中（不记 load），用于日后复盘「哪些 skill 常被想起却很少真用」。
        """
        user = need_user()
        return skills.recall(query, category=category, limit=limit,
                             user_id=user["id"], record=True, source="mcp")

    @mcp.tool
    def skill_list(category: str = "", tag: str = "", q: str = "",
                   source: str = "", limit: int = 50) -> dict[str, Any]:
        """【按分类/标签浏览 skill 清单】只返回元数据，不含正文。

        什么时候调：知道要找哪一类（category="审查类"/"上下文类"/"会话类"/"需求类"/"工程类"/
        "工具类"/"写作类"/"主题类"），或记得某个标签（tag="证据阶梯"），但不确定确切 id。
        也可用 q 做关键词模糊查（匹配 title/description/tags）。
        source 可筛 "local"（本机 37 个）/ "mcode-stack"（外部引入）/ "manual"（手写）。
        """
        user = need_user()
        return skills.list_skills(category=category, tag=tag, q=q, source=source,
                                  enabled="on", limit=limit, user_id=user["id"])

    @mcp.tool
    def skill_get(skill_id: str, reason: str = "") -> dict[str, Any]:
        """【取 skill 全文】按需加载的最后一步——只在 skill_recall/skill_list 后确定要用时调。

        返回完整正文（markdown），照着它的步骤/清单执行。
        reason 可选：写一句为什么用它（进命中审计，复盘时能看到使用动机）。
        每调一次会计一次 load 命中，hit_count +1——这是判断 skill 有没有价值的主要依据。
        """
        user = need_user()
        res = skills.get_skill(skill_id, user_id=user["id"], record=True,
                               action="load", query=reason, source="mcp")
        if not res.get("ok"):
            return res
        return res

    @mcp.tool
    def skill_save(skill_id: str, title: str, body: str, description: str = "",
                   when_to_use: str = "", when_not: str = "", category: str = "",
                   tags: str = "", source: str = "manual", priority: int = 50,
                   note: str = "") -> dict[str, Any]:
        """【把一次"值得复用的做法"固化成 skill】新建或更新一条。

        什么时候用：同一个做法你用了两次以上、或用户说"以后都这么做"。
        这比写完就忘强——下次同类任务 skill_recall 就能召回它。
        skill_id 用小写字母/数字/`-`/`_`/`/`（可带来源前缀，如 mcode/agent-brief）。
        tags 用逗号分隔（如 "证据阶梯,审查,降噪"）。
        body 写完整的可执行步骤/清单，不要写成一句话感想。
        """
        user = need_user()
        try:
            return skills.save_skill(skill_id, title=title, description=description,
                                     body=body, category=category, tags=tags,
                                     source=source, when_to_use=when_to_use,
                                     when_not=when_not, priority=priority,
                                     note=note, user_id=user["id"])
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}

    @mcp.tool
    def skill_stats(days: int = 30) -> dict[str, Any]:
        """【复盘 skill 资产】哪些在用、哪些从没被召回过（僵尸）、命中分布。

        什么时候用：定期体检，或用户问"我的 skill 都用上了吗"。
        never_hit 列表就是清理/改造候选；by_category 少的分组说明那类能力有缺口。
        """
        user = need_user()
        return skills.stats(days=days, user_id=user["id"])
