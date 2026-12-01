"""Skill 库：把 AI 技能从「本地文件目录」升级为「数据库真源 + 元数据 + 审计 + 按需加载」。

2026-12-01 用户定：AI 时代 skill 是很核心的东西，ROI 高，值得单独建表长期维护。
本地 `~/.workbuddy/skills/` 有 37 个 skill，每个的 description 都常驻系统提示，
再加外部 skill 会持续吃上下文；靠 file 系统也没法在线统一管理、打标签、看命中率。
所以：**元数据进 PG（可筛可查可审计），正文只在真正要用时才取（按需加载）**。

三表分工（与 presets 的「registry + doc」同一套路）：
- `mem.skill`     —— 元数据注册表：title/description/when_to_use/when_not/category/tags/
                     priority/pinned/enabled/version/hit_count。**列表页只读这张表**，不碰正文。
- `mem.doc`       —— 正文真源，`kind='skill'`，`path='skills/<id>.md'`。复用版本历史与全文搜索。
- `mem.skill_hit` —— 命中审计：谁在什么场景下召回了哪个 skill、有没有真的展开。

设计约束（沿用库内既有规矩）：
- 幂等：save 走 `on conflict do update`，同一 id 重复导入只更新不重复建行。
- 正文改一次 version +1（版本号是「内容变更计数」，不是乐观锁）。
- 停用走 `enabled=false`，不物理删，历史命中记录仍可复盘。
- 只认 `skills/` 前缀下自己的路径，不接受任意路径输入。
- 列表接口默认**不返回正文**（这是按需加载的关键：37 个 skill 的正文一起返回就白建了）。
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
from pathlib import Path
from typing import Any

from .config import DEFAULT_USER, MEM_DSN
from .console import _count, _rows
from .task_board import _exec

log = logging.getLogger("dsh-zhishu-memory.skills")

_TS = "to_char({col} at time zone 'Asia/Shanghai','YYYY-MM-DD HH24:MI')"

# id 规则：小写字母数字 + `/` `-` `_`，避免注入路径（允许 `mcode/agent-brief` 这种带来源前缀的）。
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9/_-]{0,95}$")
# 正文路径固定前缀，防止有人传 ../ 越界。
_REF_PREFIX = "skills/"

# 分类白名单：这套是按「用户找东西时的心理分类」切的，不是按技术栈切的。
# - 审查类：找问题、把关、体检（review/audit/检查）
# - 工程类：写代码、前端实现、重构、迁移
# - 主题类：跟某类具体对象打交道（NAS/文件/照片/音乐/知识库）
# - 写作类：产出给人看的东西（文档/PPT/设计稿/公众号）
# - 规划类：动手前想清楚（需求/设计文档/决策）
# - 上下文类：管 AI 自身的上下文/会话/token
# - 工具类：杂项实用工具
CATEGORIES = ("审查类", "工程类", "主题类", "写作类", "规划类", "上下文类", "工具类")

# 已知 skill 的人工分类表（2026-12-01 用户导入本地 35 个时逐条过了一遍）。
# 为什么需要它：靠名称/描述关键词猜分类会误判——实测 `file-sorter` 因为描述里写了
# 「压缩包」被猜成上下文类，`ugreen-nas-cli` 被猜成写作类。分类错了「按分类浏览」就废了。
# 这张表是**初值**，面板里改完以库里的值为准（save 时传 category 就会覆盖）。
_CURATED_CATEGORY: dict[str, str] = {
    # 主题类：跟具体业务对象打交道
    "ai-native-self-vault": "主题类", "nas-organizer": "主题类", "nas-report": "主题类",
    "ugreen-nas-cli": "主题类", "dedup-finder": "主题类", "file-sorter": "主题类",
    "photo-organizer": "主题类", "music-organizer": "主题类", "download-cleaner": "主题类",
    "work-organizer": "主题类", "backup-auditor": "主题类",
    # 写作类：产出给人看的材料
    "gzh-design": "写作类", "guizang-ppt-skill": "写作类", "huashu-design": "写作类",
    "docx-to-markdown": "写作类", "create-design-md": "写作类", "dashboard-anything": "写作类",
    # 工程类：前端实现与代码
    "baseline-ui": "工程类", "impeccable": "工程类", "improve-ui": "工程类",
    "ui-design-languages": "工程类", "ui-skills-root": "工程类",
    "mirror-to-dynamic-frontend": "工程类", "static-site-mirror": "工程类",
    "chrome-extensions": "工程类", "modern-web-guidance": "工程类",
    "langgraph4j-langchain4j-integration": "工程类", "video-low-reroll": "工程类",
    # 审查类：找问题、把关
    "fixing-accessibility": "审查类", "fixing-metadata": "审查类",
    "fixing-motion-performance": "审查类", "migration-review": "审查类",
    # 规划类：动手前想清楚
    "egm": "规划类", "darwin-skill": "规划类",
    # 工具类：杂项
    "repair-mojibake": "工具类", "happy-bean-evaluator": "工具类",
}


# ── 基础工具 ────────────────────────────────────────────────────────────────

def _norm_tags(tags: Any) -> list[str]:
    """tags 允许 list / JSON 字符串 / 逗号分隔，统一成去重后的字符串数组。"""
    if tags is None:
        return []
    if isinstance(tags, str):
        raw = re.split(r"[,，\s]+", tags.strip()) if tags.strip() else []
    elif isinstance(tags, (list, tuple, set)):
        raw = [str(t) for t in tags]
    else:
        raw = [str(tags)]
    out: list[str] = []
    for t in raw:
        t = str(t).strip()
        if t and t not in out:
            out.append(t)
    return out


def _ref_of(skill_id: str) -> str:
    return f"{_REF_PREFIX}{skill_id}.md"


def _sha(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]


def _row_out(r: dict[str, Any]) -> dict[str, Any]:
    """统一出参：把库里的字段整理成前端/模型直接用得上的形状（不含正文）。"""
    return {
        "id": r.get("id"),
        "title": r.get("title") or "",
        "description": r.get("description") or "",
        "when_to_use": r.get("when_to_use") or "",
        "when_not": r.get("when_not") or "",
        "category": r.get("category") or "",
        "tags": _norm_tags(r.get("tags")),
        "source": r.get("source") or "",
        "ref": r.get("ref") or "",
        "priority": int(r.get("priority") or 50),
        "pinned": bool(r.get("pinned")),
        "enabled": bool(r.get("enabled")),
        "version": int(r.get("version") or 1),
        "hit_count": int(r.get("hit_count") or 0),
        "last_hit_at": r.get("last_hit_at"),
        "note": r.get("note") or "",
        "updated_at": r.get("updated_at"),
        "body_len": int(r.get("body_len") or 0),
    }


# ── 查询 ────────────────────────────────────────────────────────────────────

def list_skills(category: str = "", tag: str = "", q: str = "", source: str = "",
                enabled: str = "all", limit: int = 200, offset: int = 0,
                user_id: str | None = None) -> dict[str, Any]:
    """列表：只读元数据，**不带正文**（按需加载的关键）。

    enabled: all / on / off。q 匹配 title/description/tags 文本。
    """
    uid = user_id or DEFAULT_USER
    where = ["s.user_id = %s"]
    params: list[Any] = [uid]
    if category:
        where.append("s.category = %s")
        params.append(category)
    if source:
        where.append("s.source = %s")
        params.append(source)
    if enabled == "on":
        where.append("s.enabled = true")
    elif enabled == "off":
        where.append("s.enabled = false")
    if tag:
        where.append("s.tags ? %s")
        params.append(tag)
    if q:
        like = f"%{q}%"
        where.append("(s.title ilike %s or s.description ilike %s or s.tags::text ilike %s or s.id ilike %s)")
        params.extend([like, like, like, like])
    w = " and ".join(where)

    total = _count(f"select count(*) as n from mem.skill s where {w}", tuple(params))
    rows = _rows(
        f"""
        select s.id, s.title, s.description, s.when_to_use, s.when_not, s.category,
               s.tags, s.source, s.ref, s.priority, s.pinned, s.enabled, s.version,
               s.hit_count, {_TS.format(col='s.last_hit_at')} as last_hit_at, s.note,
               {_TS.format(col='s.updated_at')} as updated_at,
               coalesce(length(d.body), 0) as body_len
        from mem.skill s
        left join mem.doc d on d.path = s.ref
        where {w}
        order by s.pinned desc, s.priority desc, s.category, s.id
        limit %s offset %s
        """,
        (*params, max(1, min(int(limit), 500)), max(0, int(offset))),
    )
    cats = _rows(
        """select category, count(*) as n from mem.skill
           where user_id = %s group by 1 order by 2 desc, 1""", (uid,))
    return {
        "ok": True, "total": total, "items": [_row_out(r) for r in rows],
        "categories": [{"category": r["category"] or "(未分类)", "count": r["n"]} for r in cats],
        "known_categories": list(CATEGORIES),
    }


def get_skill(skill_id: str, user_id: str | None = None,
              record: bool = True, action: str = "load", query: str = "",
              source: str = "mcp", conversation_id: str = "", project: str = "") -> dict[str, Any]:
    """取单个 skill 的**全文**并按需加载语义记一次命中（record=True 时）。

    这是「按需加载」的入口：模型先 list 看元数据，确定要用哪个再 get 拿正文。
    """
    uid = user_id or DEFAULT_USER
    sid = (skill_id or "").strip()
    if not sid:
        return {"ok": False, "error": "缺少 skill id"}
    row = _rows(
        f"""
        select s.id, s.title, s.description, s.when_to_use, s.when_not, s.category,
               s.tags, s.source, s.ref, s.priority, s.pinned, s.enabled, s.version,
               s.hit_count, {_TS.format(col='s.last_hit_at')} as last_hit_at, s.note,
               {_TS.format(col='s.updated_at')} as updated_at,
               coalesce(d.body, '') as body, coalesce(length(d.body), 0) as body_len
        from mem.skill s
        left join mem.doc d on d.path = s.ref
        where s.user_id = %s and s.id = %s
        """, (uid, sid))
    if not row:
        return {"ok": False, "error": f"skill 不存在: {sid}"}
    r = row[0]
    out = _row_out(r)
    out.update({"ok": True, "body": r.get("body") or ""})
    if record:
        hit(sid, action=action, query=query, source=source,
            conversation_id=conversation_id, project=project, user_id=uid)
    return out


# 中文口语 → 书面语归一表（双向生效：query 和库里文本都替换成规范词）。
# 为什么必须有一层：实测「同一个毛病老是犯怎么固化」召不到 mcode/taste-to-checks，
# 不是打分错了，是**词根本不是同一个**——库里写「同一个问题反复纠正」，用户说「毛病」；
# 库里写「变成 test/lint/hook」，用户说「固化」。中文里这类口语/书面语落差极大，
# 靠 IDF 和权重调不出来，只能在词面层先对齐。
# 只收真正同义、且换成规范词后不会误伤的词；一对多歧义的（如「搞」）不收。
_SYNONYMS: dict[str, str] = {
    # 问题类（「bug」「报错」保留原词不归一：它们在库里也是专指，归一会丢精度）
    "毛病": "问题", "出错": "问题",
    # 固化 / 自动化
    "固化": "自动化", "沉淀": "自动化", "变成规则": "自动化", "成规则": "自动化",
    # 审查类口语
    "看看": "审查", "看下": "审查", "过一遍": "审查", "审一下": "审查",
    "把把关": "审查", "挑错": "审查", "查错": "审查",
    # 拆分
    "拆": "拆分", "切分": "拆分",
    # 上下文
    "撑爆": "超出", "吃满": "超出", "塞满": "超出", "爆了": "超出",
    "太长": "过长",
}
# 注意：**不要**把「老是 / 总是 / 一直」映射成「反复」。第一版这么干过，结果
# `上下文太长老是忘约束` 里的「老是」被换成「反复」，反而命中了
# `mcode/lifting-loops`（描述里写「反复当人工环节」），把 `mcode/long-session-check`
# 挤下去。口语频度副词在中文里指向的是"持续"，不是"重复纠正"这个特定动作。


def _apply_synonyms(text: str) -> str:
    """把文本里的口语词替换成规范词（长词优先，避免「老是犯」被「老是」抢先）。"""
    if not text:
        return text
    for src in sorted(_SYNONYMS, key=len, reverse=True):
        if src in text:
            text = text.replace(src, _SYNONYMS[src])
    return text


# 领域复合词保护表：这些词不能被 bigram 拆开。
# 为什么需要：`上下文` 会被切成 `上下` + `下文`，两个都是弱信号碎片；
# 实测 `上下文太长老是忘约束` 里 `上下`/`下文` 同时命中 `mcode/tool-budget-audit`
# 和 `mcode/lifting-loops`（都提到 context），把真正该排第一的
# `mcode/long-session-check`（专讲长会话遗忘）压到第三。整词保留后信号才干净。
_LEXICON: tuple[str, ...] = tuple(sorted({
    "上下文", "上下文预算", "会话", "压缩", "长会话", "记忆",
    "需求", "上线", "回滚", "验收", "优先级", "排期",
    "审查", "代码审查", "合并", "分支", "拆分", "大改动",
    "描述", "变更说明", "提交信息",
    "网站", "离线", "镜像", "照片", "音乐", "备份", "归档", "压缩包",
    "排版", "公众号", "短视频", "文案",
    "工具", "子代理", "轨迹", "证据",
    # 「自动化」必须整体保护：它被同义词表产出后若再切 bigram，会拆出「自动」，
    # 而「自动优化」「自动排版」都含「自动」——实测把 darwin-skill / gzh-design
    # 拉进了「同一个毛病老是犯怎么固化」的候选里，与问题毫无关系。
    "自动化", "自动优化", "自动排版",
}, key=len, reverse=True))


def _cjk_tokens(q: str, limit: int = 30) -> list[str]:
    """把中文 query 切成 bigram（双字）+ 英文单词，供无分词器的召回打分。

    为什么要这一步：`ilike '%帮我审查这个 PR%'` 在中文里几乎永远匹配不到——
    描述里写的是「审查 pull request」，用户说的是「帮我审查这个 PR」，
    整串不相等就 0 分，于是召回退化成"优先级最高的那两条"（实测就是这样错的）。
    切成 bigram 后「审查」/「这个」/「帮我」各自去命中，命中数才是有效信号。

    **第二层：先按虚词切段，再切 bigram**（2026-12-01 第三轮实测加的）。
    只切 bigram 有个硬伤：`拆一下这个大 PR` 会切出 `拆一/一下/下这/这个/个大`，
    真正的信号字「拆」一个都留不下来（因为它后面跟的是虚词），于是
    `mcode/pr-review` 靠「PR」压过 `mcode/engineering-small-prs`——排序完全反了。
    所以先用多字虚词把句子切开：`拆一下这个大` → `拆` + `大`（单字段保留单字）。
    只切**多字虚词**、不切单字，否则「上下文」会被「下」切坏、「这里」会被「里」切坏——
    这个库里的 skill 名恰好大量含「上下文」「文件」「会话」，切单字等于自残。
    """
    tokens: list[str] = []
    # 先做口语→书面语归一，否则「毛病/固化」这些词根本无法与库内文本对上。
    norm = _apply_synonyms(q or "")

    # 英文/数字词（归一后取，避免「bug」被替换前的形态变化影响）
    for w in re.findall(r"[A-Za-z][A-Za-z0-9+#.]{1,19}", norm):
        tokens.append(w.lower())

    text = norm
    for sw in _STOP_PHRASES:
        text = text.replace(sw, "\u0000")  # 切成段边界

    # 领域复合词先整体摘出来（上下文/代码审查/长会话…），剩下的残段才切 bigram。
    # 摘出来是为了防止「上下文」→「上下」+「下文」这种弱碎片污染打分。
    for word in _LEXICON:
        while word in text:
            tokens.append(word)
            text = text.replace(word, "\u0000", 1)

    for seg in re.findall(r"[\u4e00-\u9fa5]+", text):
        if len(seg) == 1:
            tokens.append(seg)
        elif len(seg) == 2:
            tokens.append(seg)  # 两字段本身就是词，别再切
        else:
            for i in range(len(seg) - 1):
                tokens.append(seg[i:i + 2])

    # 去重保序
    out: list[str] = []
    for t in tokens:
        if t and t not in out:
            out.append(t)
        if len(out) >= limit:
            break
    return out


# 中文虚词表（多字，按长度降序匹配，先长后短才不会「要不要」被「不要」抢先切坏）。
# 只收「不带实义」的口语连接词/代词/量词；像「整理」「检查」「上下文」这类实义词一个不入。
_STOP_PHRASES: tuple[str, ...] = tuple(sorted({
    "帮我", "帮忙", "请帮", "麻烦", "我想", "我要", "我需要", "我的", "你的", "他的",
    "这个", "那个", "这些", "那些", "这种", "那种", "这样", "那样",
    "一下", "一点", "一些", "一份", "一个", "一次", "一边",
    "能不能", "可不可以", "要不要", "是不是", "有没有", "会不会", "对不对",
    "怎么", "怎样", "如何", "什么", "为什么", "哪些", "哪个",
    "可以", "然后", "而且", "但是", "因为", "所以", "如果", "或者", "还是",
    "已经", "正在", "刚才", "现在", "马上", "立刻",
    "的话", "了吗", "呢", "吧", "啊", "呀", "哦", "嗯",
}, key=len, reverse=True))



def recall(query: str, category: str = "", limit: int = 3,
           user_id: str | None = None, record: bool = True,
           source: str = "mcp", conversation_id: str = "") -> dict[str, Any]:
    """按场景召回候选 skill —— **只返回元数据 + 正文摘要，不返回全文**。

    用法：模型拿用户原话来 recall，看哪几个"适合场景"贴着，再 get 拿正文。
    record=True 时把候选写进 skill_hit(action='recall')，用于复盘
    「哪些 skill 常被召回但很少被展开」「哪些从没召回」。

    打分（2026-12-01 两轮实测后定稿）：中文整串 ilike 命中率极低 → 切 bigram；
    再加 **IDF 降权**，否则高频词把精准词压死。实测两次失败都出在这里：
      - `检查网站 SEO` → 「检查」「网站」几乎人人都有，`fixing-metadata` 里的 `SEO`
        同分于 `mcode/req-ship` 的「检查」，最后靠优先级决胜负，精准项被挤到第 4 名。
      - `拆一下这个大 PR` → 「PR」人人都有，`engineering-small-prs` 的「拆」才是信号。
    IDF 用 BM25 形式 `ln(1 + (N-df+0.5)/(df+0.5))`，天然压制「这个/帮我/PR」这类。
    字段权重再乘上去：title 3.0 > tags 2.5 > when_to_use 2.0 > description 1.5 ——
    `when_to_use` 权重高于描述，是因为它是我手工提炼过的"用户原话语料"，最贴合查询。

    为什么在 Python 里算而不是在 SQL 里拼 case when：
    ① IDF 需要 df（每个 token 命中多少条），SQL 里算要再套一层窗口/子查询；
    ② 库里 skill 是几十到几百量级，全量取回来在内存里打分完全够快，且逻辑一眼能改。
    只返回**分数 > 0** 的候选——宁可不给，也不拿无关项凑数（凑数会让模型误信）。
    """
    uid = user_id or DEFAULT_USER
    q = (query or "").strip()
    if not q:
        return {"ok": True, "query": "", "candidates": []}

    where = ["s.user_id = %s", "s.enabled = true"]
    params: list[Any] = [uid]
    if category:
        where.append("s.category = %s")
        params.append(category)
    w = " and ".join(where)

    toks = _cjk_tokens(q)
    whole = q.lower()

    rows = _rows(
        f"""
        select s.id, s.title, s.description, s.when_to_use, s.when_not, s.category,
               s.tags, s.source, s.ref, s.priority, s.pinned, s.enabled, s.version,
               s.hit_count, {_TS.format(col='s.last_hit_at')} as last_hit_at, s.note,
               {_TS.format(col='s.updated_at')} as updated_at,
               coalesce(length(d.body), 0) as body_len
        from mem.skill s
        left join mem.doc d on d.path = s.ref
        where {w}
        """,
        tuple(params),
    )

    # 字段权重：who 出现在哪，比出现几次更重要。
    _FIELD_W = (("title", 3.0), ("tags", 2.5), ("when_to_use", 2.0), ("description", 1.5))

    def _tok_w(t: str) -> float:
        """token 自身可信度：英文术语 > 双字词 > 单字。

        单字必须重罚：实测 `同一个毛病老是犯怎么固化` 里单字「同」命中了
        `work-organizer` 的「合**同**」并把 `mcode/taste-to-checks` 挤出第一，
        `提个需求要不要做` 里单字「做」把三条 req 系列搅在一起。单字的偶然命中率
        太高，值 0.25 分就够了；反过来英文专有术语（`SEO`/`PR`/`diff`/`NAS`）
        在中文句子里几乎只可能指向一个主题，给 1.6 倍。
        """
        if re.match(r"^[a-z0-9]", t):
            return 1.6 if len(t) >= 4 else 1.4
        return 0.25 if len(t) == 1 else 1.0

    def _hay(r: dict[str, Any]) -> dict[str, str]:
        tags = r.get("tags")
        if isinstance(tags, (list, tuple)):
            tags_txt = " ".join(str(t) for t in tags)
        else:
            tags_txt = str(tags or "")
        h = {
            "title": (r.get("title") or "").lower(),
            "tags": tags_txt.lower(),
            "when_to_use": (r.get("when_to_use") or "").lower(),
            "description": (r.get("description") or "").lower(),
        }
        # 库内文本也过一遍同义词归一，和 query 侧对齐。不做这步就只有单向替换，
        # 「毛病」能对上「问题」但「问题」对不上「毛病」，命中面反而更窄。
        return {k: _apply_synonyms(v) for k, v in h.items()}

    hays = {r["id"]: _hay(r) for r in rows}
    n = len(rows) or 1

    # df：包含该 token 的 skill 条数（任一字段包含即算）。
    df: dict[str, int] = {}
    for t in toks:
        df[t] = sum(1 for h in hays.values() if any(t in v for v in h.values()))
    # BM25 IDF，恒正；df 越小权重越高，df=N 时趋近 0。
    idf = {t: math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) for t in toks}

    scored: list[tuple[float, dict[str, Any]]] = []
    for r in rows:
        h = hays[r["id"]]
        score = 0.0
        for t in toks:
            w_t = idf[t] * _tok_w(t)
            for field, fw in _FIELD_W:
                if t in h[field]:
                    score += w_t * fw
        # 整串精确命中（英文 skill 名 / 短语）额外加权，量级压过单词累加。
        sid, ttl = str(r.get("id") or "").lower(), (r.get("title") or "").lower()
        if whole and (whole in sid or whole in ttl or (len(whole) > 4 and whole in h["when_to_use"])):
            score += 6.0
        if score > 0:
            scored.append((score, r))

    scored.sort(key=lambda x: (-x[0], not x[1].get("pinned"),
                               -int(x[1].get("priority") or 0),
                               -int(x[1].get("hit_count") or 0)))

    # 相对阈值：只留「至少达到第一名 25% 分」的候选。
    # 为什么要这一步：单字命中（哪怕权重只有 0.25）总能凑出一点点分，于是
    # `同一个毛病老是犯怎么固化` 的第三名会是 `gzh-design`（只因含「个」字一路撞上），
    # 榜单尾巴全是这种噪声。加了阈值后模型看到的候选才真是"都像"的那几条。
    # 用 0.25 是实测取的值：再高会切掉本该出现的第二名/第三名（如「拆 PR」场景）。
    if scored:
        floor = scored[0][0] * 0.25
        scored = [x for x in scored if x[0] >= floor]

    cands = []
    for sc, r in scored[:max(1, min(int(limit), 20))]:
        item = _row_out(r)
        item["score"] = int(round(sc * 10))
        cands.append(item)

    if record:
        for c in cands:
            hit(c["id"], action="recall", query=q, source=source,
                conversation_id=conversation_id, user_id=uid, ok=False)
    log.info("skill recall q=%r tokens=%s candidates=%s", q[:40], len(toks), len(cands))
    if not cands:
        return {"ok": True, "query": q, "candidates": [],
                "hint": "没有 skill 命中这个场景。可以换个说法，或用 skill_list(category=...) 按分类浏览。"}
    return {"ok": True, "query": q, "candidates": cands,
            "hint": "先看 candidates 的 when_to_use / when_not，确定要用再调 skill_get 取全文。"}


# ── 写入 ────────────────────────────────────────────────────────────────────

def save_skill(skill_id: str, title: str = "", description: str = "", body: str = "",
               category: str = "", tags: Any = None, source: str = "manual",
               when_to_use: str = "", when_not: str = "", priority: int | None = None,
               pinned: bool | None = None, enabled: bool | None = None,
               note: str = "", user_id: str | None = None) -> dict[str, Any]:
    """新增或更新一个 skill：元数据进 mem.skill，正文进 mem.doc(kind='skill')。

    正文哈希不变 → 不升 version（反复导入同一份文件不制造噪音版本）。
    """
    uid = user_id or DEFAULT_USER
    sid = (skill_id or "").strip().lower()
    if not _ID_RE.match(sid):
        raise ValueError("id 只能用小写字母/数字/`-`/`_`/`/`，最多 96 字符")
    if not title.strip():
        raise ValueError("title 不能为空")

    ref = _ref_of(sid)
    h = _sha(body or "")
    tag_list = _norm_tags(tags)

    # ① 正文：只在内容变了时升 version，避免重复导入刷版本号。
    #    注意 hash 存在 mem.doc（正文真源），mem.skill 只记 version，所以要 join 取。
    old = _rows(
        """select d.hash, s.version from mem.skill s
           left join mem.doc d on d.path = s.ref
           where s.user_id=%s and s.id=%s""", (uid, sid))
    old_hash = old[0]["hash"] if old else None
    old_version = int(old[0]["version"]) if old else 0
    new_version = old_version if (old_hash == h and old_version) else old_version + 1

    _exec(
        """
        insert into mem.doc (path, kind, title, body, hash, updated_at, user_id, visibility)
        values (%s, 'skill', %s, %s, %s, now(), %s, 'personal')
        on conflict (path) do update
          set title = excluded.title, body = excluded.body, hash = excluded.hash,
              updated_at = now(), kind = 'skill'
        """,
        (ref, title.strip(), body or "", h, uid),
    )

    # ② 元数据：upsert。priority/pinned/enabled 传 None 时保留旧值（部分更新语义）。
    _exec(
        """
        insert into mem.skill (id, user_id, title, description, when_to_use, when_not,
                               category, tags, source, ref, priority, pinned, enabled,
                               version, note, updated_at)
        values (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s,
                coalesce(%s, 50), coalesce(%s, false), coalesce(%s, true), %s, %s, now())
        on conflict (id) do update set
          title = excluded.title,
          description = excluded.description,
          when_to_use = excluded.when_to_use,
          when_not = excluded.when_not,
          category = excluded.category,
          tags = excluded.tags,
          source = excluded.source,
          ref = excluded.ref,
          priority = coalesce(%s, mem.skill.priority),
          pinned = coalesce(%s, mem.skill.pinned),
          enabled = coalesce(%s, mem.skill.enabled),
          version = excluded.version,
          note = excluded.note,
          updated_at = now()
        """,
        (sid, uid, title.strip(), description or "", when_to_use or "", when_not or "",
         category or "", _jsonb(tag_list), source or "manual", ref,
         priority, pinned, enabled, new_version, note or "",
         priority, pinned, enabled),
    )
    log.info("skill saved id=%s version=%s tags=%s", sid, new_version, tag_list)
    return {"ok": True, "id": sid, "ref": ref, "version": new_version,
            "hash": h, "changed": old_hash != h}


def _jsonb(v: Any) -> str:
    import json
    return json.dumps(v, ensure_ascii=False)


def set_enabled(skill_id: str, enabled: bool, user_id: str | None = None) -> dict[str, Any]:
    """启停（停用不物理删，命中历史仍可复盘）。"""
    uid = user_id or DEFAULT_USER
    n = _exec("update mem.skill set enabled=%s, updated_at=now() where user_id=%s and id=%s",
              (bool(enabled), uid, skill_id))
    return {"ok": True, "id": skill_id, "enabled": bool(enabled), "updated": n}


def delete_skill(skill_id: str, purge_body: bool = False,
                 user_id: str | None = None) -> dict[str, Any]:
    """删除元数据行；默认**保留** mem.doc 里的正文（tombstone 思路，历史可追）。"""
    uid = user_id or DEFAULT_USER
    old = _rows("select ref from mem.skill where user_id=%s and id=%s", (uid, skill_id))
    ref = old[0]["ref"] if old else ""
    n = _exec("delete from mem.skill where user_id=%s and id=%s", (uid, skill_id))
    if purge_body and ref.startswith(_REF_PREFIX):
        _exec("delete from mem.doc where path=%s and kind='skill'", (ref,))
    return {"ok": True, "id": skill_id, "deleted": n, "body_purged": bool(purge_body and ref)}


def hit(skill_id: str, action: str = "load", query: str = "", source: str = "mcp",
        conversation_id: str = "", project: str = "", ok: bool = True,
        user_id: str | None = None) -> None:
    """记一次命中（失败不抛：审计不该影响主流程）。"""
    try:
        qh = hashlib.sha256((query or "").encode("utf-8")).hexdigest()[:16]
        _exec(
            """insert into mem.skill_hit (skill_id, action, query, query_hash, source,
                                          conversation_id, project, ok)
               values (%s,%s,%s,%s,%s,%s,%s,%s)""",
            (skill_id, action, (query or "")[:500], qh, source or "mcp",
             conversation_id or "", project or "", bool(ok)),
        )
        if action == "load":
            _exec("""update mem.skill set hit_count = hit_count + 1, last_hit_at = now()
                     where id = %s""", (skill_id,))
    except Exception as exc:  # noqa: BLE001 — 审计写入失败不能拖垮调用
        log.warning("skill hit 记录失败 id=%s action=%s err=%s", skill_id, action, exc)


# ── 统计与复盘 ──────────────────────────────────────────────────────────────

def stats(days: int = 30, user_id: str | None = None) -> dict[str, Any]:
    """复盘用：总量分布 + 命中 Top + **从未命中**（僵尸 skill 清理依据）。"""
    uid = user_id or DEFAULT_USER
    days = max(1, min(int(days), 365))
    summary = _rows(
        """select count(*) as total,
                  count(*) filter (where enabled) as enabled,
                  count(distinct category) as categories,
                  coalesce(sum(hit_count),0) as total_hits
           from mem.skill where user_id=%s""", (uid,))
    by_cat = _rows(
        """select coalesce(nullif(category,''),'(未分类)') as category, count(*) as n,
                  coalesce(sum(hit_count),0) as hits
           from mem.skill where user_id=%s group by 1 order by 2 desc""", (uid,))
    top = _rows(
        f"""select id, title, category, hit_count,
                   {_TS.format(col='last_hit_at')} as last_hit_at
            from mem.skill where user_id=%s and hit_count > 0
            order by hit_count desc limit 10""", (uid,))
    idle = _rows(
        """select id, title, category, enabled,
                  to_char(created_at at time zone 'Asia/Shanghai','YYYY-MM-DD') as created
           from mem.skill where user_id=%s and hit_count = 0
           order by created_at limit 20""", (uid,))
    actions = _rows(
        f"""select action, count(*) as n,
                   count(*) filter (where ok) as accepted
            from mem.skill_hit
            where created_at > now() - %s * interval '1 day'
            group by 1 order by 2 desc""", (days,))
    # psycopg 的 sum()/count() 会回 Decimal，统一转 int 再出参（json_out 也能兜，但不留脏值）。
    s = summary[0] if summary else {}
    return {"ok": True, "days": days,
            "summary": {k: int(v or 0) for k, v in s.items()},
            "by_category": [{"category": r["category"], "count": int(r["n"] or 0),
                             "hits": int(r["hits"] or 0)} for r in by_cat],
            "top_hit": [{"id": r["id"], "title": r["title"], "category": r["category"],
                         "hit_count": int(r["hit_count"] or 0),
                         "last_hit_at": r["last_hit_at"]} for r in top],
            "never_hit": idle,
            "actions": [{"action": r["action"], "count": int(r["n"] or 0),
                         "accepted": int(r["accepted"] or 0)} for r in actions]}


def recent_hits(limit: int = 50, skill_id: str = "", action: str = "") -> dict[str, Any]:
    """最近命中流水（复盘「谁在什么场景找它」）。"""
    where, params = ["1=1"], []
    if skill_id:
        where.append("skill_id = %s")
        params.append(skill_id)
    if action:
        where.append("action = %s")
        params.append(action)
    rows = _rows(
        f"""select id, skill_id, action, query, source, conversation_id, project, ok,
                   {_TS.format(col='created_at')} as created_at
            from mem.skill_hit where {' and '.join(where)}
            order by created_at desc limit %s""",
        (*params, max(1, min(int(limit), 500))))
    return {"ok": True, "items": rows}


# ── 本地 skill 导入 ─────────────────────────────────────────────────────────

def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """极简 YAML frontmatter 解析：顶层 `key: value`，支持 `|` / `>` 多行块标量。

    为什么不用 PyYAML：requirements.txt 只有四条依赖，为一个 frontmatter 加依赖不划算；
    实测本地 35 个 skill 里有多半用 `description: |` 或 `>` 写多行描述，
    只取第一行的简易版会把描述读成一个 `|` 字符，等于没有描述——那召回就废了。
    """
    meta: dict[str, str] = {}
    body = text
    if not text.startswith("---"):
        return meta, body
    parts = text.split("---", 2)
    if len(parts) < 3:
        return meta, body
    fm, body = parts[1], parts[2]

    lines = fm.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if ":" not in line or line.lstrip().startswith("#"):
            i += 1
            continue
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        # 块标量：`key: |`（保留换行）或 `key: >`（折叠成空格），续行是缩进更深的行。
        if v in ("|", ">", "|-", ">-", "|+", ">+"):
            fold = v.startswith(">")
            buf: list[str] = []
            i += 1
            while i < len(lines):
                nxt = lines[i]
                if nxt.strip() and not nxt.startswith((" ", "\t")):
                    break  # 回到顶层键
                buf.append(nxt.strip())
                i += 1
            chunk = (" " if fold else "\n").join(x for x in buf if x)
            meta[k] = chunk.strip()
            continue
        meta[k] = v.strip().strip('"').strip("'")
        i += 1
    return meta, body.lstrip("\n")


def import_local(root: str = "", dry_run: bool = False,
                 user_id: str | None = None) -> dict[str, Any]:
    """扫描本地 skill 目录（默认 ~/.workbuddy/skills/*/SKILL.md）导入数据库。

    只**镜像**，不动本地文件：本地仍是 AI 工具的运行真源，库里是可管理、可审计的副本。
    已存在同 id 且正文哈希相同 → 跳过（不刷版本号）。
    """
    uid = user_id or DEFAULT_USER
    base = Path(root).expanduser() if root else (Path.home() / ".workbuddy" / "skills")
    if not base.is_dir():
        return {"ok": False, "error": f"目录不存在: {base}"}

    imported, skipped, failed = [], [], []
    for d in sorted(base.iterdir()):
        if not d.is_dir():
            continue
        f = d / "SKILL.md"
        if not f.is_file():
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
            meta, body = _parse_frontmatter(text)
            name = (meta.get("name") or d.name).strip()
            sid = re.sub(r"[^a-z0-9/_-]+", "-", name.lower()).strip("-") or d.name.lower()
            desc = meta.get("description") or ""
            if dry_run:
                imported.append({"id": sid, "title": name, "desc_len": len(desc),
                                 "body_len": len(body)})
                continue
            r = save_skill(sid, title=name, description=desc, body=body,
                           category=_guess_category(name, desc), tags=_auto_tags(name, desc),
                           source="local", when_to_use=_extract_when(name, desc, body),
                           when_not=_extract_not(desc), note=f"imported from {f}", user_id=uid)
            (imported if r.get("changed") or r.get("version") == 1 else skipped).append(sid)
        except Exception as exc:  # noqa: BLE001
            failed.append({"skill": d.name, "error": str(exc)[:160]})
    log.info("skill import base=%s imported=%s skipped=%s failed=%s",
             base, len(imported), len(skipped), len(failed))
    return {"ok": True, "base": str(base), "dry_run": dry_run,
            "imported": imported, "skipped": skipped, "failed": failed}


# 按名称/描述猜分类：只在导入时给个初值，人工可在面板改。
# 顺序有意义：先匹配的先赢，所以把特征词更"专"的放前面。
_CAT_RULES = (
    ("审查类", ("review", "audit", "check", "lint", "审查", "审计", "体检", "调优", "修复")),
    ("上下文类", ("context", "token", "budget", "compact", "上下文", "压缩")),
    ("会话类", ("session", "conversation", "会话", "历史")),
    ("需求类", ("req", "prd", "tpm", "需求", "验收")),
    ("工程类", ("code", "refactor", "migration", "test", "ci", "代码", "重构", "迁移",
               "frontend", "react", "css", "html", "组件", "extension")),
    ("写作类", ("doc", "docx", "markdown", "ppt", "write", "写作", "文档", "报告", "设计稿")),
    ("主题类", ("nas", "music", "photo", "file", "vault", "文件", "归档", "整理", "备份")),
)


def _guess_category(name: str, desc: str) -> str:
    """先查人工表，再退回关键词猜测（猜测结果只作初值，面板里可改）。"""
    base = name.strip().lower()
    if base in _CURATED_CATEGORY:
        return _CURATED_CATEGORY[base]
    s = f"{name} {desc}".lower()
    for cat, keys in _CAT_RULES:
        if any(k in s for k in keys):
            return cat
    return "工具类"


# 「适合场景」提取：本地 skill 的描述里普遍带 Use when / Trigger / 触发词 这类句子，
# 把它抽出来单独成字段，才能支撑 recall 时「先看适合场景再决定要不要展开」。
# 实测本地 35 个里有 18 个只写中文，句式是「当用户说"备份还好吗"…时使用」，
# 所以中英两套都要认，否则一半的 skill 这个字段是空的，recall 就少了最关键的一维。
_WHEN_EN = re.compile(
    r"(?:invoke when|use (?:this skill )?(?:when|whenever|for|before)|"
    r"trigger(?:s)? (?:on|when|immediately for)|execute first for|"
    r"whenever the user|when the user (?:asks|wants|needs|says))"
    r"[:：]?\s*(.{10,300}?)(?:\.\s|。|\n|$)", re.I)
# 中文：「当用户说"…"」「当用户想…」「适用于…」「触发词：…」
# 中文：「当用户说"…"」「适用于…」「触发词：…」「触发场景：(1)…」
# 注意两个坑（都是实测踩到的）：
#   ① 「不用于生成普通网页」里的「用于」不能当适合场景抓 —— 加 (?<!不) 负向断言；
#   ② 描述里的表格行（`| 工作 | 10–50 豆 |`）会被贪婪匹配吃掉 —— 用 [^|。\n] 挡住竖线。
_WHEN_ZH = re.compile(
    r"(?:当用户(?:说|问|提到|想|需要|要求|报告)|或说|(?<!不)适用于|(?<!不)用于"
    r"|触发词|触发场景|使用场景|适用场景)"
    r"[:：]?\s*([^|。\n]{8,300}?)(?:。|\n|$)")
_QUOTED = re.compile(r"[「『\"\"'']([^」』\"\"'']{2,20})[」』\"\"'']")

# 「不适合场景」提取：描述里明确写「不用于/不适用/不要用/别用」的那半句。
# 这是防误用的关键——没有边界，模型会拿 UI skill 去做 PPT、拿镜像 skill 去做接口。
_NOT_ZH = re.compile(
    r"(?:不用于|不适用于|不要用(?:于|来)?|别用|不处理|不适合|"
    r"do not (?:use|trigger) for|not for|don't use for)"
    r"[:：]?\s*([^|。\n]{6,300}?)(?:。|\n|$)", re.I)


def _extract_not(desc: str) -> str:
    m = _NOT_ZH.search(desc or "")
    if not m:
        return ""
    got = m.group(1).strip().strip("，,、 ")
    return got[:240] if len(got) >= 6 else ""


def _extract_when(name: str, desc: str, body: str) -> str:
    """从描述/正文里抽一句「什么时候用它」。抽不到就留空（宁缺毋滥，不编）。"""
    for src in (desc, body[:1500]):
        if not src:
            continue
        for pat in (_WHEN_ZH, _WHEN_EN):
            m = pat.search(src)
            if not m:
                continue
            got = m.group(1).strip().strip('"').strip("'").strip("，,、")
            # 中文摘到引号里的话更精确，优先用「用户会说的那句话」
            quotes = _QUOTED.findall(got)
            if quotes and len(got) > 60:
                got = " / ".join(dict.fromkeys(quotes))[:240]
            if len(got) >= 8:
                return got[:240]
    return ""


# 标签：从分类 + 名称词根 + 描述里的高频术语来，供 tag 维度交叉检索。
_STOP = {"skill", "the", "and", "for", "with", "use", "when", "this", "that", "from", "your"}


def _auto_tags(name: str, desc: str) -> list[str]:
    tags: list[str] = []
    base = name.strip().lower()
    # 名称词根：nas-organizer → nas, organizer
    for part in re.split(r"[-_/]", base):
        if len(part) >= 3 and part not in _STOP and not part.isdigit():
            tags.append(part)
    # 描述里的英文术语（长度 4~20 的字母词），取前 6 个不重复的，避免标签爆炸。
    for w in re.findall(r"[A-Za-z][A-Za-z0-9]{3,19}", desc or ""):
        lw = w.lower()
        if lw in _STOP or lw in tags:
            continue
        tags.append(lw)
        if len(tags) >= 8:
            break
    return tags[:8]


# ── 注册 ────────────────────────────────────────────────────────────────────

def register_skills(mcp) -> None:  # noqa: ANN001
    """HTTP 端点（面板 + 脚本）。MCP 工具注册在 mcp_server.py（那里才拿得到 mcp 实例）。"""
    from .skills_api import (skills_list, skills_detail, skills_save, skills_delete,
                             skills_toggle, skills_import, skills_stats, skills_hits)

    mcp.custom_route("/console/api/skills", methods=["GET"])(skills_list)
    mcp.custom_route("/console/api/skills/detail", methods=["GET"])(skills_detail)
    mcp.custom_route("/console/api/skills/save", methods=["POST"])(skills_save)
    mcp.custom_route("/console/api/skills/delete", methods=["POST"])(skills_delete)
    mcp.custom_route("/console/api/skills/toggle", methods=["POST"])(skills_toggle)
    mcp.custom_route("/console/api/skills/import", methods=["POST"])(skills_import)
    mcp.custom_route("/console/api/skills/stats", methods=["GET"])(skills_stats)
    mcp.custom_route("/console/api/skills/hits", methods=["GET"])(skills_hits)
