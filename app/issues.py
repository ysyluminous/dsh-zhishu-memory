"""事项（Issue）实体：事后聚类 + 可复现的新旧判定 + 多对多关联 + 退化检查。

2026-11-18 用户要的模型（转述并加了六条约束），这里逐条落地：

1. **事后聚类，不是事前必填**：`auto_assign()` 由系统在写入后自己跑，挂不上就记 orphan，
   等工作台人工归并。任何路径都不许反过来要求「先建事项再干活」，也不许打断对话去问。
2. **新旧判定可复现**（三级，顺序固定）：① 路径/关键词硬信号 → ② 相似度 → ③（默认关闭的）模型。
   输出只有 `reuse` / `create` / `ambiguous`，挂不上的另记 `orphan`。阈值写在 `RULES` 里，能调。
3. **层级别做死**：树只是展示/聚合，真源是 `links.jsonl` 里的「事项 ↔ 实体」多对多。
   同一件事可以挂两个父（项目 + 模块），不靠 parent 字段表达。
4. **只删派生数据**：本模块从不删除原始事实；`archive` 只是状态，默认检索不含归档，
   但 `list_issues(include_archived=True)` 能翻出来。
5. **检索分工**：字段筛选 = 本模块的 `list_issues(...)` 过滤；向量/相似度 = `similarity`；
   图谱 = links（4 类节点 事项/决策/文档/事实，3 种边 belongs/evidence/supersedes）。
6. **退化检查**：`degrade_report()` 五条，输出人话，不是丢数字。

存储全部 append-only JSONL（零 DDL，与 core / supersede / observation 同一套）。
"""

from __future__ import annotations

import json
import math
import os
import pathlib
import re
import time
from datetime import datetime, timezone
from typing import Any

from .config import DEFAULT_USER, DATA_DIR
from .quality import jaccard

_ROOT = pathlib.Path(__file__).resolve().parents[2]
# 目录可用环境变量覆盖：验收/回归要在隔离目录里造矛盾样本，不能往线上库灌假结论。
_DIR = pathlib.Path(os.environ.get("MEM_ISSUES_DIR", str(DATA_DIR / "issues")))
_ISSUES = _DIR / "issues.jsonl"     # create / update / archive
_LINKS = _DIR / "links.jsonl"       # issue ↔ entity（belongs / evidence）
_ASSIGN = _DIR / "assign.jsonl"     # 每次判定的留痕（reuse/create/ambiguous/orphan + 信号）

# 阈值写死在这里，能复现、能调（2026-11-18 首版；没有数据支撑前不改）
REUSE_SIM = 0.55        # 相似度 ≥ 这个 → 直接 reuse
AMBIGUOUS_SIM = 0.30    # 落在 [AMBIGUOUS, REUSE) → ambiguous，交人工/模型
VAGUE_CHARS = 12        # 短于这个且没有任何硬信号 → orphan（「这个再改改」这类）
MAX_ISSUES = 500

# 硬信号：路径前缀 / 关键词 → 事项种子。命中一条即 reuse，命中多条即 ambiguous。
# 这是第一级判据，最可靠；新增项目在这里加一行，不用改代码逻辑。
RULES: list[dict[str, Any]] = [
    {
        "issue": "issue-cms-book-page",
        "title": "CMS 图书页改造（详情页/分类/相关资源）",
        "project": "zhishu-web",
        "match": ["/cms/book", "cms/book", "书页", "图书页", "图书详情", "分类徽标", "相关资源"],
    },
    {
        "issue": "issue-memory-context",
        "title": "记忆与上下文编排（Observation / 压缩 / 插件）",
        "project": "memory-mcp",
        "match": ["memory-mcp", "记忆插件", "Observation", "supersede", "ctx_trace", "上下文压缩"],
    },
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _append(path: pathlib.Path, rec: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # errors="replace"：上游读进来的坏字节替换字符要能写出去，不能把写入方崩掉（WO-F1）
    with path.open("a", encoding="utf-8", errors="replace") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


_READ_ERRORS = _DIR / "read-error.log"


def _log_read_error(path: pathlib.Path, kind: str, detail: str) -> None:
    """读语料出问题时显式落一行日志（WO-F1：以前直接抛 UnicodeDecodeError 冒到 remember 外面）。

    只追加、限量，绝不抛：记录轨不能把主路径带崩。
    """
    try:
        _READ_ERRORS.parent.mkdir(parents=True, exist_ok=True)
        with _READ_ERRORS.open("a", encoding="utf-8", errors="replace") as fh:
            fh.write(f"{_now()}\t{kind}\t{path.name}\t{detail}\n")
    except Exception:
        pass


def _read(path: pathlib.Path) -> list[dict[str, Any]]:
    """按字节读 + errors="replace" 解码：坏字节只影响那一行，不能让整本事项库读不出来。

    2026-11-28 实测：issues.jsonl 末尾 290 字节是并发写入插进来的非 UTF-8 字节
    （pos 3486273 = 0x9a），read_text(encoding="utf-8") 直接抛 UnicodeDecodeError，
    后果是 remember 的 issue.ok=false。
    """
    if not path.exists():
        return []
    raw = path.read_bytes().decode("utf-8", errors="replace")
    out: list[dict[str, Any]] = []
    bad = 0
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            bad += 1
    if bad:
        _log_read_error(path, "skip-line", f"skipped={bad} lines_unparseable")
    return out


# ---------------- 事项状态 ----------------

# 2026-12-07（老大定 B）：同一请求内只读一次文件。
# 起因：容器读 Windows bind mount 单次 3.72MB 要 600-800ms（宿主机 40-50ms），
# 而 gate 一次调用 load_issues() 跑 2-3 次 → issue 段 1-2.4s。
# 这里只做「请求内复用」：跨请求不缓存（每次 gate 入口 begin_request() 清空），
# mtime 缓存是下一步 A，不要混在一起。
_REQ: dict[str, Any] = {"key": None, "issues": None, "links": None}


def begin_request() -> None:
    """gate 入口调用：换一个新 key，丢掉上一请求的原始行缓存。"""
    _REQ["key"] = object()
    _REQ["issues"] = None
    _REQ["links"] = None


def _raw_issues() -> list[dict[str, Any]]:
    """请求内只读一次 issues.jsonl。"""
    if _REQ["issues"] is None:
        _REQ["issues"] = _read(_ISSUES)
    return _REQ["issues"]


def load_issues(include_archived: bool = True) -> dict[str, dict[str, Any]]:
    """事件流折叠成当前事项；archive 只改状态，不删行。"""
    state: dict[str, dict[str, Any]] = {}
    for rec in _raw_issues():
        iid = (rec.get("issue_id") or "").strip()
        if not iid:
            continue
        action = rec.get("action")
        if action == "create":
            state[iid] = {
                "issue_id": iid,
                "title": rec.get("title") or "",
                "project": rec.get("project") or "",
                "path": rec.get("path") or "",
                "status": "active",
                "priority": rec.get("priority") or 2,
                "summary": rec.get("summary") or "",
                "created_at": rec.get("ts"),
                "updated_at": rec.get("ts"),
                "method": rec.get("method") or "seed",
            }
        elif action == "update" and iid in state:
            for k in ("title", "summary", "priority", "project", "path"):
                if rec.get(k) not in (None, ""):
                    state[iid][k] = rec[k]
            state[iid]["updated_at"] = rec.get("ts") or state[iid]["updated_at"]
        elif action == "archive" and iid in state:
            state[iid]["status"] = "archived"
            state[iid]["updated_at"] = rec.get("ts") or state[iid]["updated_at"]
        elif action == "restore" and iid in state:
            state[iid]["status"] = "active"
    if not include_archived:
        state = {k: v for k, v in state.items() if v["status"] == "active"}
    return state


def links() -> list[dict[str, Any]]:
    """请求内只读一次 links.jsonl。"""
    if _REQ["links"] is None:
        _REQ["links"] = _read(_LINKS)
    return _REQ["links"]


def folded_links() -> list[dict[str, Any]]:
    """按 (issue, entity) 折叠：后写的状态覆盖先写的（被拒 = status=rejected）。

    只追加不改行，所以「挂了但被拒」是链接的一个状态，不是删掉这条关联——
    工作台要能看见「这个东西本来挂在这，但结论被 review 拒了」。
    """
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for rec in links():
        key = (rec.get("issue_id") or "", rec.get("entity_id") or "")
        latest[key] = {**latest.get(key, {}), **rec}
    return list(latest.values())


def mark_rejected(entity_id: str, reason: str = "", new_entity_id: str = "") -> int:
    """review 拒绝一条结论时调用：把它名下的关联标成 rejected（不删关联）。

    文档会被 review 从 pending/ 挪到 rejected/，所以关联里的 entity_id 要跟着换成新路径，
    否则又制造一个「链接指向空路径」——和 Observation 幽灵记录同一类错。
    """
    n = 0
    for rec in folded_links():
        if rec.get("entity_id") != entity_id:
            continue
        if rec.get("status") == "rejected":
            continue
        moved = {**rec, "ts": _now(), "status": "rejected",
                 "reason": (reason or "")[:160], "moved_from": entity_id}
        if new_entity_id:
            # 旧键标 moved，避免「旧路径 + active」这条影子关联继续存在
            _append(_LINKS, {**rec, "ts": _now(), "status": "moved",
                             "moved_to": new_entity_id})
            moved["entity_id"] = new_entity_id
        _append(_LINKS, moved)
        n += 1
    return n


def mark_moved(old_entity: str, new_entity: str) -> int:
    """文档通过 review 从 pending/ 搬到正式区：关联跟着走（不新增关联，只是换 id）。

    注意：折叠的键是 (issue, entity)，换了 entity_id 就变成另一条，所以必须把旧键标成
    moved，否则旧关联会以「active」身份留在列表里，指向一个已经不存在的路径。
    """
    n = 0
    for rec in folded_links():
        if rec.get("entity_id") != old_entity:
            continue
        if rec.get("status") == "moved":
            continue
        prev_status = rec.get("status") or "active"
        _append(_LINKS, {**rec, "ts": _now(), "status": "moved",
                         "moved_to": new_entity})
        _append(_LINKS, {**rec, "ts": _now(), "entity_id": new_entity,
                         "status": prev_status, "moved_from": old_entity})
        n += 1
    return n


# ---------------- 事项导航：L1 金字塔顶层（2026-11-20） ----------------
#
# 为什么另起一层（用户 2026-11-20）：gate 现在对整库做全文召回，3754 篇文档、
# 65% 还是自动会话流水，每次几秒到几十秒，用户看到的是「又在扫上千条」。
# 但真正要找的东西几乎总挂在某个事项下——先认事项，再顺 links 取料，就不必扫全库。
#
# 这一层的硬约束：**只读 issues.jsonl + links.jsonl，不碰数据库**。
# 86 个事项 + 334 条关联全在内存里，匹配是字符串比较，所以能压在百毫秒级。
# 一旦这里开始查库，整个设计的意义就没了。

_NAV_HARD_SIGNAL = 0.60     # 硬信号命中：直接可用
_NAV_COVER_HIT = 0.22       # query 的 2-gram 有多少落在事项文本里，到这个线算命中
_NAV_BM25_HIT = 0.35        # BM25 归一化分数（IDF 加权 + 长度归一），治措辞变体
_NAV_RECENT_DAYS = 7        # 最近活跃加权窗口

_BY_ISSUE = {r.get("issue"): r for r in RULES}


def _issue_rule(issue_id: str) -> dict[str, Any]:
    return _BY_ISSUE.get(issue_id) or {}


def _text_grams(text: str) -> set[str]:
    """中英混排切 2-gram。中文没有空格，word 级切分对「意图描述 vs 结果描述」不成立
    （2026-11-20 首测：jaccard 拿「记忆系统出问题了怎么办」比「记忆系统故障分级规则上线」
    几乎不重叠，20 条真实 query 只命中 1 条）。2-gram 至少能吃到「记忆/系统」这种词根。"""
    flat = re.sub(r"[\s,，。;；、/|（）()：:]+", "", (text or "").lower())
    if len(flat) <= 1:
        return {flat} if flat else set()
    return {flat[i : i + 2] for i in range(len(flat) - 1)}


def _coverage(query_grams: set[str], text_grams: set[str]) -> float:
    """query 的 gram 有多少能在事项文本里找到（召回方向，不是对称相似度）。"""
    if not query_grams or not text_grams:
        return 0.0
    return len(query_grams & text_grams) / len(query_grams)


def _gram_counts(text: str) -> dict[str, int]:
    """2-gram 词频（BM25 要 TF，set 版本会丢掉词频）。"""
    flat = re.sub(r"[\s,，。;；、/|（）()：:]+", "", (text or "").lower())
    if len(flat) <= 1:
        return {flat: 1} if flat else {}
    counts: dict[str, int] = {}
    for i in range(len(flat) - 1):
        g = flat[i : i + 2]
        counts[g] = counts.get(g, 0) + 1
    return counts


# ---------------- BM25：措辞变体的匹配（2026-11-20） ----------------
#
# 为什么加它：2-gram 覆盖率只数「命中了几成」，对稀有词与常见词一视同仁。
# 「删掉」「能不能」这类口语变体和「删除」「怎么」在字面上就是不同的 gram，
# 覆盖率掉得厉害；BM25 用 IDF 加权 + 文档长度归一，稀有词（实体名、端口号、
# 专有名词）命中一次就能把分数顶起来。
#
# 明确的能力边界：它不解决「是不是死循环了帮我看为啥这么慢」这种**没有任何领域词**
# 的 query——所有事项里都没有「死循环」，BM25 也救不了，这类就该落到 L2/L3 兜底。
# 命中率不能、也不该追求 100%。

_BM25_CACHE: dict[str, Any] = {"stamp": None, "index": None}
_BM25_K1 = 1.2
_BM25_B = 0.75


class _BM25:
    """对事项文本建 2-gram BM25；分数归一化到 0-1（除以该 query 的 IDF 总和）。"""

    def __init__(self, docs: dict[str, str]):
        self.tfs: dict[str, dict[str, int]] = {k: _gram_counts(v) for k, v in docs.items()}
        self.dls: dict[str, int] = {k: sum(tf.values()) for k, tf in self.tfs.items()}
        self.avgdl = (sum(self.dls.values()) / len(self.dls)) if self.dls else 1.0
        df: dict[str, int] = {}
        for tf in self.tfs.values():
            for g in tf:
                df[g] = df.get(g, 0) + 1
        self.df = df
        self.n = max(1, len(self.tfs))
        self._idf: dict[str, float] = {}

    def idf(self, gram: str) -> float:
        cached = self._idf.get(gram)
        if cached is not None:
            return cached
        df = self.df.get(gram, 0)
        # 平滑 IDF：df=0 时给上限但不为 inf
        value = math.log(1.0 + (self.n - df + 0.5) / (df + 0.5))
        self._idf[gram] = value
        return value

    def scores(self, query: str) -> dict[str, float]:
        q_tf = _gram_counts(query)
        if not q_tf or not self.tfs:
            return {}
        idf_sum = sum(self.idf(g) for g in q_tf) or 1.0
        out: dict[str, float] = {}
        for did, tf in self.tfs.items():
            dl = self.dls.get(did) or 1
            total = 0.0
            for gram, _ in q_tf.items():
                f = tf.get(gram, 0)
                if not f:
                    continue
                denom = f + _BM25_K1 * (1 - _BM25_B + _BM25_B * dl / self.avgdl)
                total += self.idf(gram) * (f * (_BM25_K1 + 1)) / denom
            if total > 0:
                out[did] = total / idf_sum
        return out


def _bm25_scores(query: str) -> dict[str, float]:
    """带缓存的事项 BM25 打分（按 issues.jsonl mtime 失效）。"""
    try:
        stamp = _ISSUES.stat().st_mtime if _ISSUES.exists() else 0
    except OSError:
        stamp = 0
    if _BM25_CACHE["stamp"] != stamp or _BM25_CACHE["index"] is None:
        docs = {iid: _nav_text(item)
                for iid, item in load_issues(include_archived=False).items()}
        _BM25_CACHE["index"] = _BM25(docs)
        _BM25_CACHE["stamp"] = stamp
    try:
        return _BM25_CACHE["index"].scores(query)
    except Exception:
        return {}


def _nav_text(item: dict[str, Any]) -> str:
    """事项用于匹配的文本：标题 + 主线 + 摘要前 400 字。"""
    return " ".join([
        item.get("title") or "",
        _mainline(item),
        (item.get("summary") or "")[:400],
    ])


def _recency_bonus(updated_at: str | None) -> float:
    if not updated_at:
        return 0.0
    try:
        when = datetime.fromisoformat(str(updated_at).replace("Z", "+00:00"))
    except Exception:
        return 0.0
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    age_days = (datetime.now(timezone.utc) - when).total_seconds() / 86400
    if age_days <= 1:
        return 0.15
    if age_days <= _NAV_RECENT_DAYS:
        return 0.10
    return 0.0


def _mainline(item: dict[str, Any]) -> str:
    """事项主线：summary 的第一段有意义的话（表头/时间戳行跳过）。"""
    for raw in (item.get("summary") or "").splitlines():
        line = raw.strip().lstrip("#-* ").strip()
        if len(line) >= 8:
            return line[:160]
    return (item.get("title") or "")[:160]


def _relation_counts(issue_id: str, folded: list[dict[str, Any]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for rec in folded:
        if rec.get("issue_id") != issue_id:
            continue
        if (rec.get("status") or "active") in ("rejected", "moved"):
            continue
        rel = rec.get("relation") or "belongs"
        out[rel] = out.get(rel, 0) + 1
    return out


def render_card(item: dict[str, Any], counts: dict[str, int],
                recent: list[dict[str, Any]] | None = None) -> str:
    """把事项渲染成给人看的一张卡（也进 gate 的注入上下文）。"""
    title = item.get("title") or item.get("issue_id") or "（未命名事项）"
    status = item.get("status") or "active"
    updated = str(item.get("updated_at") or "")[:10]
    lines = [f"▌{title}  [{status}]" + (f"  最近 {updated}" if updated else "")]
    mainline = _mainline(item)
    if mainline:
        lines.append(f" 主线：{mainline}")
    if counts:
        parts = [f"{k} {v}" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])]
        lines.append(f" 关联：{' · '.join(parts)}")
    for rec in (recent or [])[:3]:
        label = rec.get("title") or rec.get("entity_id") or ""
        if label:
            lines.append(f" · {label[:100]}")
    return "\n".join(lines)


def navigate(query: str, limit: int = 3, include_cards: bool = True) -> dict[str, Any]:
    """L1 导航：query → 最像的几个事项（带卡）。

    三路信号（顺序固定、可复现）：
      ① 硬信号：RULES 里该事项的 match 词出现在 query 中 → 高置信
      ② 标题相似：jaccard(事项标题, query)
      ③ 活跃度：最近 7 天更新过的事项小幅加权（只做加权，不单独构成命中）

    返回 {matched, ms, issues: [{issue_id, title, score, signals, counts, card}]}
    """
    started = time.perf_counter()
    q = (query or "").strip()
    if not q:
        return {"matched": False, "ms": 0, "issues": [], "query": q}

    state = load_issues(include_archived=False)
    folded = folded_links()
    ql = q.lower()
    q_grams = _text_grams(q)
    scored: list[dict[str, Any]] = []

    # 主题（theme-*）用 topics.json 的词表做精确命中。
    # 2026-11-20：首版只拿事项标题算 2-gram 覆盖率，主题标题「部署与运维（服务/守护/
    # 端口/迁移）」里虽然没有「8787」「ddns」这些具体词，词表里有——所以主题要按词表匹配，
    # 不能按标题文本匹配。否则主题层挂 262 篇文档却一条都导航不出来。
    try:
        from . import themes as _themes
        theme_hits = {t["id"]: t["hits"] for t in _themes.match(q)}
    except Exception:
        theme_hits = {}
    bm25 = _bm25_scores(q)

    # 预计算每个事项的关联数（一次遍历）：既做碎片降权的依据，也避免
    # 原来「每个事项都扫一遍 1840 条 links」的 O(事项×关联)。
    counts_by_issue: dict[str, dict[str, int]] = {}
    for rec in folded:
        if (rec.get("status") or "active") in ("rejected", "moved"):
            continue
        iid2 = rec.get("issue_id")
        if not iid2:
            continue
        rel = rec.get("relation") or "belongs"
        counts_by_issue.setdefault(iid2, {})[rel] = \
            counts_by_issue.setdefault(iid2, {}).get(rel, 0) + 1

    for iid, item in state.items():
        score = 0.0
        signals: list[str] = []
        rule = _issue_rule(iid)
        hits = [w for w in (rule.get("match") or []) if w and str(w).lower() in ql]
        th = theme_hits.get(iid) or []
        if th:
            hits = list(dict.fromkeys([*hits, *th]))
        cov = _coverage(q_grams, _text_grams(_nav_text(item)))
        bm = bm25.get(iid, 0.0)
        # 活跃度只做加权，绝不单独构成命中：否则每个最近更新过的事项都会「命中」，
        # 导航层退化成「永远返回同一个事项」（2026-11-20 首测踩过，20/20 全是假命中）。
        if not hits and cov < _NAV_COVER_HIT and bm < _NAV_BM25_HIT:
            continue
        if hits:
            score += _NAV_HARD_SIGNAL + 0.1 * min(3, len(hits) - 1)
            signals.append("hit:" + "/".join(hits[:3]))
        if cov >= _NAV_COVER_HIT:
            score += cov * 1.5
            signals.append(f"cover:{cov:.2f}")
        if bm >= _NAV_BM25_HIT:
            score += bm * 1.8
            signals.append(f"bm25:{bm:.2f}")
        # 粒度校正（2026-11-20）：主题优先、碎片降权。
        # 不加这两条时，「dsh 和 mcp 接口要拆吗」会命中「REDLINE MCP 服务只读门禁」，
        # 「PG 库 mem 删除」会命中「方剂主表落 guoxue.recipe」——命中率虚高、全错。
        n_links = sum(counts_by_issue.get(iid, {}).values())
        if iid.startswith("theme-"):
            score += 0.30
        elif n_links <= 1:
            score *= 0.55
            signals.append("fragment")
        score += _recency_bonus(item.get("updated_at"))
        if score <= 0:
            continue
        counts = counts_by_issue.get(iid, {})
        scored.append({
            "issue_id": iid,
            "title": item.get("title") or iid,
            "project": item.get("project") or "",
            "path": item.get("path") or "",
            "ancestors": ancestors(item.get("path") or ""),
            "status": item.get("status") or "active",
            "score": round(score, 3),
            "signals": signals,
            "counts": counts,
            "is_theme": iid.startswith("theme-"),
            "updated_at": item.get("updated_at"),
        })

    # 主题永远排在碎片前面（2026-11-20）：用户要的是「先检索金字塔顶层」。
    # 不加这条时，「zhishu-memory 分几步做」的 top3 全是 REDLINE 碎片，
    # 主题「记忆与检索」连候选都进不去——碎片靠 cover×1.5 + bm25×1.8 能堆到 2.1 分。
    scored.sort(key=lambda r: (r.get("is_theme"), r["score"], r["updated_at"] or ""),
                reverse=True)
    top = scored[: max(1, int(limit))]
    if include_cards:
        for row in top:
            row["card"] = render_card(row, row["counts"])
    return {
        "matched": bool(top),
        "ms": round((time.perf_counter() - started) * 1000, 1),
        "issues": top,
        "candidates": len(scored),
        "corpus": len(state),
        "query": q,
    }


# ---------------- 归位飞轮（P4, 2026-11-20） ----------------
#
# 用户最初的原话：「找不到就继续找，找完放到顶层」。前一句是导航（L1，已落地），
# 后一句就是这里：**这一轮在问哪个事项，产出的新结论就归到那个事项**。
# 没有这一步，每次写入都在散建碎片事项（86 个事项里 80 个只挂 1 条就是这么来的），
# 金字塔的「藤」永远长不密。

_HINT = _DIR / "gate-hint.jsonl"


def note_nav_hit(conv_id: str, issue_id: str, query: str = "") -> None:
    """gate 导航命中时留痕。失败绝不抛出——记录轨不能拖累主路径。"""
    if not conv_id or not issue_id:
        return
    try:
        _append(_HINT, {"ts": _now(), "conv_id": conv_id, "issue_id": issue_id,
                        "query": (query or "")[:120]})
    except Exception:
        pass


def recent_nav_issue(conv_id: str, max_age_s: int = 1800) -> str:
    """该会话最近一次导航命中的事项（默认 30 分钟内有效）。"""
    if not conv_id:
        return ""
    cutoff = time.time() - max_age_s
    best = ""
    try:
        for rec in _read(_HINT):
            if rec.get("conv_id") != conv_id:
                continue
            try:
                ts = datetime.fromisoformat(
                    str(rec.get("ts")).replace("Z", "+00:00")).timestamp()
            except Exception:
                continue
            if ts >= cutoff:
                best = rec.get("issue_id") or best
    except Exception:
        return ""
    return best


# ---------------- 事项树（2026-11-20 用户设计） ----------------
#
# 用户的原话：事项要做成树（学习/生活/编程 → 公司/个人 → 智枢 → go、guoxue），
# 每个事项有 path，继承父级，可以顺藤摸瓜；AI 每轮提问和回复完都完善这棵树，
# 越用越精准，「类似磁盘整理，渐进整理」。
#
# 实现取向：**树由 path 前缀自动构建，不用 parent 指针**。
#   - 一个字符串就是位置，移动节点 = 改 path（append 一条 update，零 DDL）
#   - 祖先链 = 前缀切分，天然可算，不怕父节点被改名/删除后成孤儿
#   - 检索命中叶子时，自动把祖先链的摘要带进上下文（这才是「继承父级」）
#
# 路径约定：`工作/编程/智枢/go`，分隔符 `/`，层级名用中文或英文均可。

_PATH_SEP = "/"


def split_path(path: str) -> list[str]:
    return [p.strip() for p in (path or "").split(_PATH_SEP) if p.strip()]


def ancestors(path: str) -> list[str]:
    """'工作/编程/智枢/go' → ['工作', '工作/编程', '工作/编程/智枢']（不含自身）。"""
    parts = split_path(path)
    return [_PATH_SEP.join(parts[: i + 1]) for i in range(len(parts) - 1)]


def set_path(issue_id: str, path: str, reason: str = "") -> dict[str, Any]:
    """把事项移到树上的某个位置（append 一条 update，保留历史）。"""
    state = load_issues(include_archived=True)
    if issue_id not in state:
        return {"ok": False, "error": f"unknown issue: {issue_id}"}
    _append(_ISSUES, {"ts": _now(), "action": "update", "issue_id": issue_id,
                      "path": (path or "").strip(), "reason": (reason or "")[:160]})
    return {"ok": True, "issue_id": issue_id, "path": (path or "").strip()}


def by_path() -> dict[str, dict[str, Any]]:
    """path → 事项（同一 path 只保留第一个，供祖先链补摘要用）。"""
    out: dict[str, dict[str, Any]] = {}
    for item in load_issues(include_archived=False).values():
        p = (item.get("path") or "").strip()
        if p and p not in out:
            out[p] = item
    return out


def children_of(path: str) -> list[dict[str, Any]]:
    """直接子节点（path 恰好深一级）。"""
    depth = len(split_path(path))
    out = []
    for item in load_issues(include_archived=False).values():
        parts = split_path(item.get("path") or "")
        if len(parts) == depth + 1 and _PATH_SEP.join(parts[:depth]) == path.strip(_PATH_SEP):
            out.append(item)
    return out


def ancestor_chain(path: str) -> list[dict[str, Any]]:
    """祖先链上真实存在的事项（从根到父），用于「继承父级上下文」。"""
    index = by_path()
    return [index[p] for p in ancestors(path) if p in index]


def tree() -> dict[str, Any]:
    """把扁平事项折成树：{path, title, children, count}，用于工作台展示与自检。"""
    items = load_issues(include_archived=False)
    nodes: dict[str, dict[str, Any]] = {}

    def ensure(path: str) -> dict[str, Any]:
        if path not in nodes:
            nodes[path] = {"path": path, "title": "", "children": [], "count": 0,
                           "issue_id": ""}
        return nodes[path]

    for item in items.values():
        p = (item.get("path") or "").strip()
        if not p:
            continue
        parts = split_path(p)
        for i in range(len(parts)):
            sub = _PATH_SEP.join(parts[: i + 1])
            node = ensure(sub)
            node["count"] += 1
            if sub == p:
                node["title"] = item.get("title") or sub
                node["issue_id"] = item.get("issue_id") or ""
    for path, node in nodes.items():
        parent = _PATH_SEP.join(split_path(path)[:-1])
        if parent and parent in nodes:
            nodes[parent]["children"].append(path)
    roots = [p for p in nodes if not _PATH_SEP.join(split_path(p)[:-1])]
    roots.sort()
    return {"roots": roots, "nodes": nodes, "total": len(nodes)}


def render_ancestor_block(path: str, max_chars: int = 600) -> str:
    """把祖先链渲染成「父级上下文」块：越靠近根越简，越近的父级越详细。"""
    chain = ancestor_chain(path)
    if not chain:
        return ""
    lines = [f"## 事项路径：{path}", "（以下是上级事项，动手前先确认自己在哪一支）"]
    for item in chain:
        depth = len(split_path(item.get("path") or ""))
        title = item.get("title") or item.get("path")
        mainline = _mainline(item)
        lines.append(f"{'  ' * (depth - 1)}> {title}")
        if mainline and depth >= 2:
            lines.append(f"{'  ' * (depth - 1)}  {mainline[:120]}")
    block = "\n".join(lines)
    return block[:max_chars]


# 只认真正的磁盘路径：盘符（C:\ or C:/）、UNC（\\server）、家目录（~/ or ~\）。
# 不能把「/group 复刻老站」这种**路由/URL**开头的标题也算进去——2026-11-20 dry-run
# 就把三条 /group 相关的事项误判成磁盘路径，要往「本机配置」里塞。
_PATH_TITLE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|~[\\/])")


def _leaf_name(title: str, issue_id: str = "") -> str:
    """事项在树里的叶子名。

    2026-11-20：直接用标题前 16 字会把「C:\\Users\\<user>\\.workbuddy\\MEMORY.md」
    这类**磁盘路径**变成节点名，清洗后撞成 `CUsers<user>` 这种看不懂的东西（实测 5 个
    事项撞在一起）。这类标题统一收进「本机配置」——它们本来就是工具配置类条目。
    """
    raw = (title or "").strip()
    if _PATH_TITLE.match(raw) or (".md" in raw.lower() and "\\" in raw):
        return "本机配置"
    leaf = re.sub(r"[^\w\u4e00-\u9fff]+", "", raw[:16])
    return leaf or (issue_id[-8:] if issue_id else "未命名")


def maintain(dry_run: bool = True) -> dict[str, Any]:
    """渐进整理第二步：清理树里的垃圾节点（每轮可跑，幂等）。

    只做**能证明是垃圾**的三类，不猜：
      1. path 里含 `\\` / `:` 等非法字符（早期 leaf 没清洗留下的）
      2. 叶子名是磁盘路径的（`CUsers<user>` 这种）→ 收进「本机配置」
      3. 同一父亲下重名的兄弟 → 保留一个，其余挪到「-2/-3」

    不合并不归档、不动零挂接事项：零挂接不等于该删，它可能只是还没被检索打开过。
    """
    fixes: list[dict[str, Any]] = []
    seen: dict[str, int] = {}

    for iid, item in load_issues(include_archived=False).items():
        path = (item.get("path") or "").strip()
        if not path:
            continue
        title = item.get("title") or ""
        parts = split_path(path)
        if not parts:
            continue
        leaf = parts[-1]
        new_leaf = leaf
        reason = ""
        if re.search(r"[\\:]", path):
            new_leaf = _leaf_name(title, iid)
            reason = "path 含非法字符"
        elif _PATH_TITLE.match(title) and leaf != "本机配置":
            new_leaf = "本机配置"
            reason = "叶子名是磁盘路径"
        if reason:
            new_path = _PATH_SEP.join(parts[:-1] + [new_leaf])
            fixes.append({"issue_id": iid, "from": path, "to": new_path, "reason": reason})
            if not dry_run:
                set_path(iid, new_path, reason=f"maintain: {reason}")
            continue
        key = _PATH_SEP.join(parts)
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > 1:
            fixes.append({"issue_id": iid, "from": path, "to": "", "reason": "兄弟重名"})

    return {"ok": True, "dry_run": dry_run, "fixes": len(fixes), "sample": fixes[:15]}


def organize(dry_run: bool = True, limit: int = 300) -> dict[str, Any]:
    """渐进整理：把还没进树的碎片事项，按主题词表挂到对应分支下。

    用户的比喻是「类似磁盘整理，渐进整理」——所以这里**只做一步**：
    有明确主题归属的挂进去，没有的不猜（留在原地等下一轮或人工）。
    宁可慢，不要一次把 95 个事项硬塞进树，塞错了比不塞更糟。
    """
    from . import themes as _themes

    theme_index = {t.get("id"): t for t in _themes.themes()}
    state = load_issues(include_archived=False)
    moved: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for iid, item in state.items():
        if len(moved) + len(skipped) >= limit:
            break
        if (item.get("path") or "").strip():
            continue
        if iid.startswith("theme-"):
            continue
        hits = _themes.match(_nav_text(item))
        parent = theme_index.get(hits[0]["id"]) if hits else None
        if not parent or not parent.get("path"):
            skipped.append({"issue_id": iid, "title": (item.get("title") or "")[:40],
                            "reason": "无主题归属"})
            continue
        leaf = re.sub(r"[^\w\u4e00-\u9fff]+", "", (item.get("title") or "")[:16]) or iid[-8:]
        path = f"{parent['path']}/{leaf}"
        moved.append({"issue_id": iid, "path": path, "theme": parent["id"],
                      "title": (item.get("title") or "")[:40]})
        if not dry_run:
            set_path(iid, path, reason="渐进整理：按主题词表归位")
    return {
        "ok": True, "dry_run": dry_run,
        "candidates": len(moved) + len(skipped),
        "moved": len(moved), "skipped": len(skipped),
        "moved_sample": moved[:15],
        "skipped_sample": skipped[:8],
    }


def fragment_titles(limit: int = 5) -> list[dict[str, Any]]:
    """还没归位的碎片事项（id + 标题），给 gate 提示用。

    2026-11-20：语义归类不需要额外调模型——对话里的 AI 本身就是模型，
    把「碎片是什么 + 有哪些分支」摆到它面前，它顺手就能判断归哪一支。
    """
    out: list[dict[str, Any]] = []
    for iid, item in load_issues(include_archived=False).items():
        if (item.get("path") or "").strip() or iid.startswith("theme-"):
            continue
        out.append({"id": iid, "title": (item.get("title") or "")[:42]})
        if len(out) >= limit:
            break
    return out


def branch_list(limit: int = 24) -> list[str]:
    """可用分支（只到二级，避免提示过长）。"""
    paths = [p for p, n in tree()["nodes"].items() if (n.get("count") or 0) > 0]
    shallow = [p for p in paths if p.count("/") <= 1]
    return sorted(shallow)[:limit]


def pending_maintenance() -> dict[str, Any]:
    """维护欠账：告诉对话里的 AI「现在有什么该整理」。

    只读 JSONL，几毫秒内返回——它会被塞进 gate 的每轮上下文，不能查库。
    2026-11-20 用户的意思：维护不该靠后台定时或手动按钮，而应该由对话中的 AI
    在合适时机主动做。这个函数就是那个「时机信号」的数据来源。
    """
    state = load_issues(include_archived=False)
    fragments = [
        iid for iid, item in state.items()
        if not (item.get("path") or "").strip() and not iid.startswith("theme-")
    ]
    t = tree()
    bad_nodes = [p for p in t["nodes"] if re.search(r"[\\:]", p)]
    return {
        "fragments": len(fragments),
        "bad_nodes": len(bad_nodes),
        "total": len(fragments) + len(bad_nodes),
        "fragment_sample": fragments[:5],
        "bad_sample": bad_nodes[:3],
    }


def _issue_or_fallback(issue_id: str, title: str, project: str = "",
                       summary: str = "", method: str = "rule",
                       path: str = "") -> dict[str, Any]:
    """append 之后重新折叠该事项；读不到就回一个临时对象并落日志（WO-F1 的 KeyError 来源）。

    以前这里是 `load_issues()[issue_id]`：并发写入 / 文件末尾坏字节时直接 KeyError，
    整次 remember 的 issue.ok 变 false。事项挂不上不该连累写入本身。
    """
    state = load_issues()
    item = state.get(issue_id)
    if item is not None:
        return item
    _log_read_error(_ISSUES, "issue-missing", f"issue_id={issue_id} 写入后读不到")
    return {"issue_id": issue_id, "title": title, "project": project, "summary": summary,
            "path": path, "status": "active", "priority": 2, "method": method,
            "created_at": _now(), "updated_at": _now(), "degraded": True}


def ensure_issue(issue_id: str, title: str, project: str = "", summary: str = "",
                 method: str = "rule", path: str = "") -> dict[str, Any]:
    state = load_issues()
    if issue_id in state:
        if path and (state[issue_id].get("path") or "") != path:
            set_path(issue_id, path, reason="ensure_issue 校正路径")
            return _issue_or_fallback(issue_id, title, project, summary, method, path)
        return state[issue_id]
    _append(_ISSUES, {"ts": _now(), "action": "create", "issue_id": issue_id,
                      "title": title, "project": project, "summary": summary,
                      "path": path or "", "priority": 2, "method": method})
    return _issue_or_fallback(issue_id, title, project, summary, method, path)


def link(issue_id: str, entity_id: str, relation: str = "belongs",
         method: str = "rule", confidence: float = 1.0) -> dict[str, Any]:
    """事项 ↔ 实体 多对多（真源）。同一对只登记一次，重复调用幂等。"""
    for rec in links():
        if rec.get("issue_id") == issue_id and rec.get("entity_id") == entity_id \
                and rec.get("relation") == relation:
            return {"ok": True, "skipped": True, **rec}
    rec = {"ts": _now(), "issue_id": issue_id, "entity_id": entity_id,
           "relation": relation, "method": method, "confidence": round(float(confidence), 4)}
    _append(_LINKS, rec)
    # 把实体的标题并进事项摘要，供二级相似度复用（不建向量库，先用 3-gram Jaccard 顶着）
    issue = load_issues().get(issue_id)
    if issue is not None:
        merged = (issue.get("summary") or "") + " " + entity_id
        _append(_ISSUES, {"ts": _now(), "action": "update", "issue_id": issue_id,
                          "summary": merged[-2000:]})
    return {"ok": True, "skipped": False, **rec}


# ---------------- 三级判定 ----------------

def _rule_hits(text: str) -> list[dict[str, Any]]:
    low = (text or "").lower()
    hits = []
    for rule in RULES:
        for kw in rule.get("match") or []:
            if kw.lower() in low:
                hits.append({"issue_id": rule["issue"], "title": rule["title"],
                             "project": rule.get("project") or "", "signal": kw})
                break
    return hits


def _has_hard_signal(text: str) -> bool:
    """路径 / 文件名 / 网址这类硬信号——有它才允许 create，没有就别瞎猜。"""
    return bool(re.search(r"(/[\w\-./]{3,}|\.(?:md|go|tsx?|py|json|yml)\b|https?://|pid=\d+)", text or ""))


def similarity(text: str) -> list[tuple[str, float]]:
    """二级判据：跟每个 active 事项的文本比，降序返回。

    2026-11-20 换口径：原来用 3-gram Jaccard，中文上几乎不命中——导航层实测
    「记忆系统出问题了怎么办」比「记忆系统故障分级规则上线」只共享「记忆系」，
    20 条真实 query 仅命中 1 条。换 2-gram 覆盖率后同一批数据到 50%。

    这里保留 jaccard 一起取 max：短文本靠覆盖率（召回方向），长文本两边都稳。
    """
    base = " ".join((text or "").split())
    q_grams = _text_grams(text)
    scored: list[tuple[str, float]] = []
    for iid, issue in load_issues(include_archived=False).items():
        seed = f"{issue.get('title') or ''} {issue.get('summary') or ''}"
        cov = _coverage(q_grams, _text_grams(seed))
        jac = jaccard(base, seed)
        scored.append((iid, max(cov, jac)))
    scored.sort(key=lambda kv: kv[1], reverse=True)
    return scored


def decide_issue(text: str, kind: str = "event") -> dict[str, Any]:
    """判定一条新内容属于哪个事项。输出只有 reuse / create / ambiguous（外加 orphan）。

    决不做的事：不调模型去猜、不打断对话、不要求先建事项。默认路径全确定性。
    """
    raw = (text or "").strip()
    hits = _rule_hits(raw)

    # ① 硬信号
    if len(hits) == 1:
        return {"decision": "reuse", "issue_id": hits[0]["issue_id"],
                "confidence": 0.95, "method": "rule", "signal": hits[0]["signal"],
                "candidate": hits[0]}

    # 多条规则同时命中 → 不猜，交人工
    if len(hits) > 1:
        return {"decision": "ambiguous", "confidence": 0.5, "method": "rule",
                "candidates": [{"issue_id": h["issue_id"], "title": h["title"],
                                "signal": h["signal"], "confidence": 0.5} for h in hits]}

    # ② 相似度
    scored = similarity(raw)
    if scored:
        best_id, best = scored[0]
        if best >= REUSE_SIM:
            return {"decision": "reuse", "issue_id": best_id, "confidence": round(best, 4),
                    "method": "similarity"}
        if best >= AMBIGUOUS_SIM:
            # 两次 load_issues 之间可能有并发写入；取不到就退回 id，不再抛 KeyError（WO-F1）
            known = load_issues()
            cands = [{"issue_id": i, "title": (known.get(i) or {}).get("title") or i,
                      "confidence": round(s, 4)} for i, s in scored[:3] if s >= AMBIGUOUS_SIM]
            return {"decision": "ambiguous", "confidence": round(best, 4),
                    "method": "similarity", "candidates": cands}

    # ③ 模型级留给将来；现在不启用，落到下面的规则
    # 会话流水（kind=event 且没有任何硬信号命中）不建事项：
    # 每轮对话都新建一个事项，工作台当天就会被几百个「session-xxx」淹掉——那正是
    # 用户说的「什么都很乱」。它们落 orphan 池，等人工归并（约束①：挂不上记 orphan）。
    if kind == "event":
        return {"decision": "orphan", "confidence": 0.2, "method": "rule",
                "reason": "会话流水没有命中任何项目信号，进孤儿池等人工归并"}

    # 没有任何硬信号、又太短 → orphan（「这个再改改」这种，别猜）
    if not _has_hard_signal(raw) and len(raw) < VAGUE_CHARS:
        return {"decision": "orphan", "confidence": 0.2, "method": "rule",
                "reason": "没有可识别的实体信号，且文本过短"}
    if not _has_hard_signal(raw) and kind not in ("decision", "artifact"):
        return {"decision": "orphan", "confidence": 0.3, "method": "rule",
                "reason": "没有路径/文件名/项目等硬信号"}

    return {"decision": "create", "confidence": 0.4, "method": "rule"}


def auto_assign(entity_id: str, title: str, body: str, kind: str = "event",
                project: str = "") -> dict[str, Any]:
    """写入后自动挂靠（事后聚类）。永不抛异常、永不阻塞写入。"""
    text = f"{title}\n{body}".strip()
    try:
        verdict = decide_issue(text, kind)
    except Exception as exc:                      # 判定失败不能连累 remember
        # 显式落日志：以前这里只把 ok=false 返给调用方，第二天没人知道为什么挂不上
        _log_read_error(_ASSIGN, "assign-fail",
                        f"entity={entity_id} kind={kind} {type(exc).__name__}: {exc}")
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    action = verdict["decision"]
    issue_id = verdict.get("issue_id")

    if action == "reuse":
        cand = verdict.get("candidate") or {}
        ensure_issue(issue_id, cand.get("title") or issue_id, cand.get("project") or "")
        link(issue_id, entity_id, "belongs", verdict.get("method", "rule"),
             verdict.get("confidence", 0.9))
    elif action == "create":
        issue_id = f"issue-{entity_id.rsplit('-', 1)[-1].replace('.md', '')}"
        # 树归属（2026-11-20）：内容命中哪个主题，就挂到那支下面，别让新事项飘在根上。
        # 路径取「主题路径 + 标题前 16 字」，保证唯一（同一 path 会被 by_path 折叠成一条）。
        tree_path = ""
        try:
            from . import themes as _themes

            hits = _themes.match(text)
            if hits:
                parent = next((t for t in _themes.themes() if t.get("id") == hits[0]["id"]), None)
                if parent and parent.get("path"):
                    leaf = re.sub(r"[^\w\u4e00-\u9fff]+", "", (title or "")[:16]) or issue_id[-8:]
                    tree_path = f"{parent['path']}/{leaf}"
        except Exception:
            tree_path = ""
        ensure_issue(issue_id, title[:80] or entity_id, project, summary=body[:400],
                     method="auto-create", path=tree_path)
        link(issue_id, entity_id, "belongs", "auto-create", verdict.get("confidence", 0.4))
    # ambiguous / orphan：不建事项、不挂，等工作台人工归并（这就是 orphan 池）

    try:
        _append(_ASSIGN, {"ts": _now(), "entity_id": entity_id, "kind": kind,
                          "decision": action, "issue_id": issue_id,
                          "confidence": verdict.get("confidence"),
                          "method": verdict.get("method"),
                          "signal": verdict.get("signal"),
                          "candidates": verdict.get("candidates"),
                          "reason": verdict.get("reason")})
    except Exception as exc:
        _log_read_error(_ASSIGN, "assign-append-fail",
                        f"entity={entity_id} {type(exc).__name__}: {exc}")
        return {"ok": False, "decision": action, "issue_id": issue_id,
                "error": f"assign append 失败: {type(exc).__name__}: {exc}"}
    return {"ok": True, "decision": action, "issue_id": issue_id, **verdict}


# ---------------- 回填：给从没参与过聚类的文档补跑判定（2026-11-20） ----------------
#
# 为什么需要：库里 3754 篇文档，assign.jsonl 只覆盖约 700 个实体。剩下那 3000 篇
# 是 collect / import / 早于聚类功能上线的历史写入，**从没走过 auto_assign**。
# 事项只挂着 201 篇（5.4%），所以金字塔的「藤」几乎没有——导航命中率低不是因为
# 匹配算法，是因为料根本没挂上去。

_BACKFILL_KINDS = ("decision", "artifact", "postmortem", "rule", "redline",
                   "fact", "doc", "review", "note", "lesson")


def _assigned_entities() -> set[str]:
    return {(a.get("entity_id") or "") for a in _read(_ASSIGN) if a.get("entity_id")}


def backfill_candidates(user_id: str = "owner", limit: int = 500,
                        kinds: tuple[str, ...] = _BACKFILL_KINDS) -> list[tuple]:
    """没参与过聚类的非 event 文档（最新的优先）。只读。"""
    import psycopg
    from .config import MEM_DSN

    known = _assigned_entities()
    with psycopg.connect(MEM_DSN, connect_timeout=5,
                         options="-c statement_timeout=20000") as conn:
        with conn.cursor() as cur:
            cur.execute(
                """select path, kind, coalesce(title,''), coalesce(body,'')
                     from mem.doc
                    where user_id = %(uid)s and kind = any(%(kinds)s)
                      and path not like '%%/pending/%%'
                      and path not like '%%/rejected/%%'
                    order by updated_at desc nulls last
                    limit %(lim)s""",
                {"uid": user_id, "kinds": list(kinds), "lim": int(limit)},
            )
            rows = cur.fetchall()
    return [r for r in rows if r[0] not in known]


def backfill_assign(user_id: str = "owner", dry_run: bool = True,
                    limit: int = 500, apply: tuple[str, ...] = ("reuse",)) -> dict[str, Any]:
    """补跑判定并挂接。默认只应用 reuse——不建新事项。

    为什么不默认连 create 一起跑：2026-11-20 dry-run 487 篇里 create 337 条。
    现有 86 个事项已经有一堆「一条决策一个事项」的碎片（issue-29fb46b0 这种），
    再建 337 个会把事项体系彻底打散，导航的噪声比漏挂更糟。
    正确做法是先重新定义事项粒度（主题级，不是句子级），这件事留到下一轮。
    """
    cands = backfill_candidates(user_id, limit)
    plan: list[dict[str, Any]] = []
    for path, kind, title, body in cands:
        try:
            verdict = decide_issue(f"{title}\n{body}", kind or "doc")
        except Exception as exc:
            plan.append({"entity_id": path, "decision": "error",
                         "reason": f"{type(exc).__name__}: {exc}"})
            continue
        plan.append({
            "entity_id": path, "kind": kind, "title": (title or path)[:70],
            "decision": verdict.get("decision"),
            "issue_id": verdict.get("issue_id"),
            "confidence": verdict.get("confidence"),
            "method": verdict.get("method"),
            "reason": verdict.get("reason"),
        })
    counts: dict[str, int] = {}
    for item in plan:
        counts[item["decision"]] = counts.get(item["decision"], 0) + 1

    if dry_run:
        return {"ok": True, "dry_run": True, "candidates": len(cands),
                "counts": counts, "sample": plan[:20]}

    applied = 0
    for item in plan:
        if item["decision"] not in apply:
            continue
        iid = item.get("issue_id")
        if not iid:
            continue
        try:
            link(iid, item["entity_id"], "belongs", "backfill",
                 item.get("confidence") or 0.5)
            _append(_ASSIGN, {"ts": _now(), "entity_id": item["entity_id"],
                              "kind": item.get("kind"), "decision": "reuse",
                              "issue_id": iid, "confidence": item.get("confidence"),
                              "method": "backfill", "signal": None,
                              "candidates": None, "reason": "回填：与已有事项匹配"})
            applied += 1
        except Exception:
            continue
    return {"ok": True, "dry_run": False, "candidates": len(cands),
            "applied": applied, "apply": list(apply), "counts": counts}


# ---------------- 工作台四格 ----------------

def workbench() -> dict[str, Any]:
    """首页四格：汇集 / 抽取 / 关联 / 维护。每格只给一个数和一句人话。"""
    assigns = _read(_ASSIGN)
    # reuse/create 按全部算（明确命中项目信号的会话流水也算真关联）；
    # orphan/ambiguous 只按可抽取实体算——会话流水在第①步「汇集」里数过了，
    # 拿它算待归并会让孤儿数天天爆炸（实测一天 10 条以上）。
    linkable = [a for a in assigns if a.get("kind") not in ("event",)]
    reuse = sum(1 for a in assigns if a.get("decision") == "reuse")
    created = sum(1 for a in assigns if a.get("decision") == "create")
    amb = [a for a in linkable if a.get("decision") == "ambiguous"]
    orph = [a for a in linkable if a.get("decision") == "orphan"]
    issues = load_issues(include_archived=True)
    active = [i for i in issues.values() if i["status"] == "active"]

    return {
        "collect": {"entities": len({a.get("entity_id") for a in assigns}),
                    "note": "已进入聚类流程的实体数（对话/文档写回都算）"},
        "extract": {"entities": len({a.get("entity_id") for a in assigns}),
                    "kinds": _kind_counts()},
        "link": {"reuse": reuse, "create": created,
                 "orphan": len(orph), "ambiguous": len(amb),
                 "issues_active": len(active), "issues_total": len(issues)},
        "maintain": {"pending": _pending_count(),
                     "archived_issues": len(issues) - len(active),
                     "rejected_links": _rejected_link_count(),
                     "degrade": degrade_report()["counts"]},
    }


def _rejected_link_count() -> int:
    return sum(1 for r in folded_links() if r.get("status") == "rejected")


def _pending_count() -> int:
    try:
        from . import service as _service
        return int(_service.pending_summary(DEFAULT_USER).get("count") or 0)
    except Exception:
        return 0


def _kind_counts() -> dict[str, int]:
    observations = 0
    try:
        from . import observation as _obs
        observations = len(_obs.load(""))
    except Exception:
        pass
    return {"issues": len(load_issues(include_archived=True)),
            "links": len(links()),
            "observations": observations}


# ---------------- 退化检查（六条里的第 5 条） ----------------

_CLAIM_RE = re.compile(r"(阈值|上限|下限|比例|数量|金额|天数|超时|价格|容量|并发|阈值比)\D{0,8}([0-9]+(?:\.[0-9]+)?)")


def _numeric_claims(text: str) -> dict[str, float]:
    """从一句话里抽「关键词 + 数值」，只用来发现互相矛盾的 active 结论。

    例：「压缩阈值仍为 0.2（DSH 口径）」→ {"阈值": 0.2}
    同一事项下两条 active 对同一个关键词给出不同数值 → 判矛盾（可复现，不猜语义）。
    """
    out: dict[str, float] = {}
    for key, val in _CLAIM_RE.findall(text or ""):
        try:
            out.setdefault(key, float(val))
        except ValueError:
            continue
    return out


def degrade_report(stale_days: int = 90, pending_days: int = 7) -> dict[str, Any]:
    """五条退化检查，输出人话 + 条数。原始事实不在这里被删，只报告。"""
    from . import observation as _obs
    from . import supersede as _sup

    state = _obs.load("")
    superseded = {k for k, v in state.items() if v.get("status") == "superseded"}

    # ① 被 supersede 的旧结论还在被引用：links 里还挂着、或别的事项摘要里提到
    still_linked = []
    for rec in links():
        if rec.get("entity_id") in superseded:
            still_linked.append({"entity": rec.get("entity_id"),
                                 "issue": rec.get("issue_id")})

    # ② 同一事实存在多版本：active 记录里相似度 > 0.9 的成对
    actives = [(k, v.get("statement") or "") for k, v in state.items()
               if v.get("status") == "active"]
    duplicates = []
    for i in range(len(actives)):
        for j in range(i + 1, len(actives)):
            s = jaccard(actives[i][1], actives[j][1])
            if s >= 0.90:
                duplicates.append({"a": actives[i][0], "b": actives[j][0],
                                   "similarity": round(s, 3)})

    # ③ 僵尸事项：active 且超过 stale_days 没更新
    now = datetime.now(timezone.utc)
    zombies = []
    for iid, issue in load_issues(include_archived=False).items():
        ts = issue.get("updated_at") or issue.get("created_at") or ""
        try:
            age = (now - datetime.fromisoformat(ts.replace("Z", "+00:00"))).days
        except Exception:
            continue
        if age >= stale_days:
            zombies.append({"issue_id": iid, "title": issue["title"], "idle_days": age})

    # ④ 孤儿实体：只在「抽取层」的实体里算（decision/artifact/…）。
    # 会话流水（event）属于第①步「汇集」，不是待归并的候选——把它算进孤儿池，
    # 每天几百条写回摘要会把孤儿数顶到几十上百，退化报告直接失去意义。
    merged = {(r.get("entity_id")) for r in folded_links()}
    orphans = [a for a in _read(_ASSIGN)
               if a.get("decision") in ("orphan", "ambiguous")
               and a.get("kind") not in ("event",)
               and a.get("entity_id") not in merged]

    # ⑤ 超过 N 天还在 pending 的待审
    old_pending = []
    try:
        from . import service as _service          # 延迟导入避免循环
        info = _service.pending_summary(DEFAULT_USER)
        age_days = (info.get("oldest_age_hours") or 0) / 24
        if int(info.get("count") or 0) > 0 and age_days >= pending_days:
            old_pending.append({"count": info["count"],
                                "oldest_age_days": round(age_days, 1),
                                "oldest_at": info.get("oldest_at")})
    except Exception:
        pass

    # ⑥ 同一事项下互相矛盾的 active 结论（2026-11-18 新增，点名）
    # 判据是「同一关键词 + 不同数值」，比如「压缩阈值 0.2」和「压缩阈值 0.3」都 active。
    # 只认关键词+数字这一种形态（可复现、不猜语义）；语义级矛盾留给将来的模型级判定。
    conflicts = []
    by_issue: dict[str, list[str]] = {}
    for rec in folded_links():
        if rec.get("status") == "rejected":
            continue
        by_issue.setdefault(rec.get("issue_id") or "", []).append(rec.get("entity_id") or "")
    for issue_id, entity_ids in by_issue.items():
        claims: list[tuple[str, str, dict[str, float]]] = []
        for eid in entity_ids:
            obs = state.get(eid) or {}
            if obs.get("status") != "active":
                continue
            got = _numeric_claims(obs.get("statement") or "")
            if got:
                claims.append((eid, obs.get("statement") or "", got))
        for i in range(len(claims)):
            for j in range(i + 1, len(claims)):
                shared = set(claims[i][2]) & set(claims[j][2])
                differ = [k for k in shared if claims[i][2][k] != claims[j][2][k]]
                if differ:
                    conflicts.append({
                        "issue_id": issue_id,
                        "a": {"entity": claims[i][0], "statement": claims[i][1][:80]},
                        "b": {"entity": claims[j][0], "statement": claims[j][1][:80]},
                        "keys": differ,
                        "values": {k: [claims[i][2][k], claims[j][2][k]] for k in differ},
                    })

    counts = {
        "superseded_still_linked": len(still_linked),
        "duplicate_facts": len(duplicates),
        "zombie_issues": len(zombies),
        "orphan_entities": len(orphans),
        "stale_pending": len(old_pending),
        "conflicting_active": len(conflicts),
    }
    return {
        "counts": counts,
        "total": sum(counts.values()),
        "details": {
            "superseded_still_linked": still_linked[:5],
            "duplicate_facts": duplicates[:5],
            "zombie_issues": zombies[:5],
            "orphan_entities": [{"entity": o.get("entity_id"), "decision": o.get("decision"),
                                 "reason": o.get("reason")} for o in orphans[:5]],
            "stale_pending": old_pending[:5],
            "conflicting_active": conflicts[:5],
        },
        "tips": _tips(counts),
    }


def _tips(counts: dict[str, int]) -> list[str]:
    out: list[str] = []
    if counts["superseded_still_linked"]:
        out.append("有旧结论已作废却还挂在事项上：检索会推旧口径，先摘掉再补新条。")
    if counts["duplicate_facts"]:
        out.append("同一事实存在多个版本：下次写入会判 evidence，建议人工指定保留哪条。")
    if counts["zombie_issues"]:
        out.append("有事项长期没动：要么归档，要么补一条进度，别让 active 变摆设。")
    if counts["orphan_entities"]:
        out.append("有实体没挂上任何事项：等你在工作台归并，系统不会替你猜。")
    if counts["stale_pending"]:
        out.append("有待审条目压太久：审核不通过就归档，别让 pending 变成垃圾场。")
    if counts["conflicting_active"]:
        out.append("同一事项下有互相矛盾的 active 结论：先确定哪个是对的，把错的那条接替掉，"
                   "否则检索会一会给这个值、一会给那个值。")
    return out or ["六项都没命中：当前没有退化迹象。"]


def archive_issue(issue_id: str, reason: str = "") -> dict[str, Any]:
    """归档一个事项（只改状态，不删数据）。被它挂着的关联一并标 archived。"""
    if issue_id not in load_issues():
        raise ValueError(f"事项不存在: {issue_id}")
    _append(_ISSUES, {"ts": _now(), "action": "archive", "issue_id": issue_id,
                      "reason": (reason or "")[:160]})
    for rec in folded_links():
        if rec.get("issue_id") == issue_id and (rec.get("status") or "active") == "active":
            _append(_LINKS, {**rec, "ts": _now(), "status": "archived",
                             "reason": "issue archived"})
    return {"ok": True, "issue_id": issue_id, "status": "archived"}


def list_issues(status: str = "active", project: str = "", kind: str = "",
                limit: int = 50) -> dict[str, Any]:
    """字段筛选（精确检索那一档）。status=all 时含归档。"""
    issues = load_issues(include_archived=True)
    rows = []
    for iid, issue in issues.items():
        if status != "all" and issue["status"] != status:
            continue
        if project and issue.get("project") != project:
            continue
        rows.append(issue)
    rows.sort(key=lambda r: (r.get("updated_at") or ""), reverse=True)
    return {"count": len(rows), "items": rows[:limit], "status": status}
