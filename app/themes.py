"""主题（theme）：比事项粗一级的**稳定**分类（2026-11-20）。

## 为什么加这一层

上一轮确认了根因：事项是**句子级碎片**——86 个事项里 80 个只挂 1 条、31 个挂 0 条，
标题长这样：

    「伤寒论注家映射：53 个里 23 个不是人，需新建 11 人、进孤儿池 6 人」
    「实体编码落地：只 cms_tags 加列，验证分三级」

拿「伤寒论划线怎么对不上」去比这种标题，2-gram 覆盖率也救不了——**粒度不对**，
不是算法不对。

主题是 8–10 个稳定领域（国学经典 / 智枢主站 / 记忆检索 / 部署运维 / 内容线 /
工作流 / 数据知识库 / 工具环境 / 安全红线），词表 `data/topics.json` 可编辑。
归类是**规则匹配**：确定性、可复现、可解释，出了问题你能一眼看出是哪条词命中的。

## 与事项的关系（三层，不是取代）

```
主题（theme）   8-10 个稳定领域，粗粒度，几乎不变     ← 新增，导航层首选
  └ 事项（issue）句子级结论，细粒度，随写入增长        ← 已有
      └ 文档（doc）具体记录                            ← 已有
```

一个文档可以同时属于多个主题（多对多，links.jsonl 本来就是多对多）。
主题作为 issue 存在（`theme-*`），复用 ensure_issue / link，不另造存储。
"""
from __future__ import annotations

import json
import os
import pathlib
from typing import Any

from .config import DATA_DIR

_THEMES_PATH = pathlib.Path(os.environ.get("MEM_TOPICS", str(DATA_DIR / "topics.json")))
_cache: dict[str, Any] = {"stamp": None, "data": []}


def _load() -> list[dict[str, Any]]:
    """读主题表；按 mtime 缓存，改文件即时生效。"""
    try:
        stamp = _THEMES_PATH.stat().st_mtime
    except OSError:
        return []
    if _cache["stamp"] == stamp:
        return _cache["data"]
    try:
        data = json.loads(_THEMES_PATH.read_text(encoding="utf-8-sig"))
        if not isinstance(data, list):
            data = []
    except Exception:
        data = []
    for item in data:
        item["match"] = [str(w).lower() for w in (item.get("match") or []) if str(w).strip()]
    _cache["stamp"] = stamp
    _cache["data"] = data
    return data


def themes() -> list[dict[str, Any]]:
    return _load()


def match(text: str) -> list[dict[str, Any]]:
    """命中哪些主题：返回 [{id, title, hits:[词...], score}]，按命中词数降序。"""
    low = (text or "").lower()
    if not low:
        return []
    out: list[dict[str, Any]] = []
    for theme in _load():
        hits = [w for w in theme["match"] if w in low]
        if not hits:
            continue
        out.append({
            "id": theme.get("id"),
            "title": theme.get("title") or theme.get("id"),
            "project": theme.get("project") or "",
            "hits": hits,
            # 命中越多越可信；单个词命中给低分，避免「列表」这种泛词把人骗进去
            "score": min(0.95, 0.45 + 0.1 * len(hits)),
        })
    out.sort(key=lambda r: (r["score"], len(r["hits"])), reverse=True)
    return out


def seed_issues() -> dict[str, Any]:
    """确保每个主题在事项表里有一个条目（幂等）。"""
    from . import issues as _issues

    created = 0
    for theme in _load():
        tid = theme.get("id") or ""
        if not tid:
            continue
        before = tid in _issues.load_issues(include_archived=True)
        _issues.ensure_issue(tid, theme.get("title") or tid,
                             theme.get("project") or "",
                             summary=f"主题层：{theme.get('title')}（词表见 topics.json）",
                             method="theme-seed",
                             path=theme.get("path") or tid)
        if not before:
            created += 1
    return {"ok": True, "themes": len(_load()), "created": created}


def apply(user_id: str = "owner", dry_run: bool = True, limit: int = 4000) -> dict[str, Any]:
    """按主题词表给文档挂接主题。只读库 + 写 links（dry_run 不写）。"""
    import psycopg
    from .config import MEM_DSN
    from . import issues as _issues

    if not dry_run:
        seed_issues()

    with psycopg.connect(MEM_DSN, connect_timeout=5,
                         options="-c statement_timeout=30000") as conn:
        with conn.cursor() as cur:
            cur.execute(
                """select path, kind, coalesce(title,''), coalesce(body,'')
                     from mem.doc
                    where user_id = %(uid)s
                      and kind <> 'event'
                      and path not like '%%/pending/%%'
                      and path not like '%%/rejected/%%'
                    order by updated_at desc nulls last
                    limit %(lim)s""",
                {"uid": user_id, "lim": int(limit)},
            )
            docs = cur.fetchall()

    existing = {(r.get("issue_id"), r.get("entity_id"))
                for r in _issues.folded_links()
                if (r.get("status") or "active") == "active"}

    per_theme: dict[str, int] = {}
    matched_docs = 0
    planned: list[dict[str, Any]] = []
    for path, kind, title, body in docs:
        hits = match(f"{title}\n{body[:600]}")
        if not hits:
            continue
        matched_docs += 1
        for hit in hits:
            tid = hit["id"]
            if (tid, path) in existing:
                per_theme[tid] = per_theme.get(tid, 0) + 1
                continue
            per_theme[tid] = per_theme.get(tid, 0) + 1
            planned.append({"theme": tid, "entity": path, "hits": hit["hits"][:4],
                            "score": hit["score"]})
            if not dry_run:
                _issues.link(tid, path, "belongs", "theme", hit["score"])

    return {
        "ok": True, "dry_run": dry_run,
        "docs_scanned": len(docs),
        "docs_matched": matched_docs,
        "coverage": round(matched_docs / len(docs), 4) if docs else None,
        "links_planned": len(planned),
        "per_theme": dict(sorted(per_theme.items(), key=lambda kv: -kv[1])),
        "sample": planned[:12],
    }
