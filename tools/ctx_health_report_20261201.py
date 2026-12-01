#!/usr/bin/env python3
"""
上下文健康报告：算真实缓存命中率 + 红色批注 + 关键词相关度，写进 mem.doc 让面板可见。

零建表零重启（2026-12-01）：
  - 复用 mem.token_daily（真实缓存命中，整体 98%）
  - 复用 mem.ctx_trace（上下文占用/压缩）
  - 复用 mem.conv / mem.conv_message（会话清单与内容）
  - 复用 mem.doc（path=ctx/health-latest）做面板可见副本
  - 复用面板现有「上下文」页（Ctx.jsx）加 Tab 读这份报告

相关度口径：用户 2026-12-01 拍板 B｜关键词命中——
  任务关键词在注入内容里出现的比例，便宜、看得懂、不额外花钱。

默认 dry-run；--apply 才写库。幂等（hash 相同不更新）。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from collections import Counter

APPLY = "--apply" in sys.argv
USER = "owner"
DOC_PATH = "ctx/health-latest"
DOC_TITLE = "上下文健康报告（缓存/批注/相关度）"

# 关键词命中口径：任务关键词表。可从命令行 --keywords=a,b,c 覆盖，默认用 41013/看板任务主题。
DEFAULT_KEYWORDS = ["看板", "会话", "上下文", "缓存", "记忆", "任务", "决策", "验收", "整理", "ai"]


def _arg_keywords() -> list[str]:
    for a in sys.argv[1:]:
        if a.startswith("--keywords="):
            return [x.strip() for x in a.split("=", 1)[1].split(",") if x.strip()]
    return DEFAULT_KEYWORDS


def hit_rate(conn) -> dict:
    row = conn.execute(
        """select
             count(*) as days,
             sum(calls)::bigint as calls,
             sum(input_tokens)::bigint as input_tokens,
             sum(cache_read)::bigint as cache_read,
             round(sum(cache_read)::numeric / nullif(sum(input_tokens) + sum(cache_read), 0) * 100, 2) as hit_pct,
             count(*) filter (where cache_read > 0) as days_with_cache,
             max(cache_read)::bigint as max_cache_read
           from mem.token_daily"""
    ).fetchone()
    d = dict(zip([x.name for x in conn.execute("select * from mem.token_daily limit 0").description] if False
                 else ["days", "calls", "input_tokens", "cache_read", "hit_pct", "days_with_cache", "max_cache_read"], row))
    return d


def ctx_stats(conn) -> dict:
    row = conn.execute(
        """select
             count(*) as traces,
             round(avg(ctx_pct)::numeric, 2) as avg_ctx_pct,
             round(max(ctx_pct)::numeric, 2) as max_ctx_pct,
             count(*) filter (where compaction->>'action' = 'drop') as drops,
             count(*) filter (where compaction->>'action' = 'keep') as keeps,
             count(*) filter (where compaction->>'summary_source' = 'stub') as stub_summaries,
             count(*) filter (where cache_read_tokens is not null) as ctx_rows_with_cache
           from mem.ctx_trace"""
    ).fetchone()
    names = ["traces", "avg_ctx_pct", "max_ctx_pct", "drops", "keeps", "stub_summaries", "ctx_rows_with_cache"]
    return dict(zip(names, row))


def conv_stats(conn) -> dict:
    row = conn.execute(
        """select
             count(*) as convs,
             count(*) filter (where meta <> '{}'::jsonb) as meta_filled,
             count(*) filter (where model is not null and model <> '') as has_model,
             count(distinct source) as sources
           from mem.conv"""
    ).fetchone()
    return dict(zip(["convs", "meta_filled", "has_model", "sources"], row))


def keyword_relevance(conn, keywords: list[str]) -> dict:
    """关键词命中：取最近 30 门控的 query + 注入内容，算关键词覆盖率。"""
    if not keywords:
        keywords = DEFAULT_KEYWORDS
    # gate_log 有 query / hit_ids / injected_chars，没有 injected 正文列。
    # 关键词命中口径：用 query + 命中文档 id（标题里带主题词）近似"注入内容"。
    rows = conn.execute(
        """select id, coalesce(query,'') as query,
                  coalesce(hit_ids::text,'') as hits,
                  coalesce(injected_chars,0) as injected_chars
           from mem.gate_log order by created_at desc limit 30"""
    ).fetchall()

    scored = []
    for rid, query, hits, injected_chars in rows:
        text = (query + " " + hits).lower()
        matched = [k for k in keywords if k.lower() in text]
        ratio = round(len(matched) / len(keywords) * 100, 1)
        scored.append({"id": rid, "ratio_pct": ratio, "hits": matched,
                       "injected_chars": injected_chars})

    if not scored:
        # 门控表无 query 字段时，退到 ctx_trace.payload 的 roles/chars 无法判主题，如实报缺数据
        return {"mode": "keyword", "keywords": keywords, "samples": 0,
                "avg_pct": None, "rows": [], "note": "门控表无 query 字段或暂无样本，相关度无法计算"}

    avg = round(sum(x["ratio_pct"] for x in scored) / len(scored), 1)
    return {"mode": "keyword", "keywords": keywords, "samples": len(scored), "avg_pct": avg, "rows": scored}


def _table_has(conn, table: str, col: str) -> bool:
    return bool(conn.execute(
        "select 1 from information_schema.columns where table_schema='mem' and table_name=%s and column_name=%s",
        (table.split(".")[-1], col),
    ).fetchone())


def red_flags(hr: dict, cs: dict, cv: dict, rel: dict) -> list[dict]:
    """磁盘整理式批注：颜色 + 判据 + 建议动作。"""
    flags: list[dict] = []

    if (hr.get("hit_pct") or 0) >= 90:
        flags.append({"color": "green", "target": "缓存", "evidence": f"命中率 {hr['hit_pct']}%（{hr['cache_read']} token）",
                      "action": "健康，保持前缀稳定，无需改动"})
    else:
        flags.append({"color": "red", "target": "缓存", "evidence": f"命中率仅 {hr.get('hit_pct')}%",
                      "action": "检查前缀是否被改动"})

    if cs.get("max_ctx_pct", 0) >= 70:
        flags.append({"color": "red", "target": "上下文占用",
                      "evidence": f"峰值 {cs['max_ctx_pct']}% ≥ 70% 阈值",
                      "action": "应该触发压缩：只丢最旧历史，前缀逐字不动"})
    else:
        flags.append({"color": "green", "target": "上下文占用", "evidence": f"峰值 {cs.get('max_ctx_pct')}%",
                      "action": "未触发压缩，保持"})

    if cs.get("stub_summaries", 0) > 0:
        flags.append({"color": "amber", "target": "压缩摘要",
                      "evidence": f"{cs['stub_summaries']} 次压缩用 stub 占位摘要",
                      "action": "该补真摘要：丢历史前把要点留下来"})

    if cs.get("ctx_rows_with_cache", 0) == 0:
        flags.append({"color": "amber", "target": "数据表口径",
                      "evidence": "ctx_trace 全无缓存字段，真实缓存在 token_daily",
                      "action": "已在本报告接过来显示；不要再拿 ctx_trace 判断缓存"})

    if cv.get("convs", 0) - cv.get("meta_filled", 0) > 100:
        flags.append({"color": "amber", "target": "会话标注",
                      "evidence": f"{cv['convs'] - cv['meta_filled']} 条会话没填工具/模型/优缺点",
                      "action": "该整理：按来源批量补 meta，优先长会话"})

    if rel.get("samples", 0) and (rel.get("avg_pct") or 0) < 50:
        flags.append({"color": "red", "target": "上下文相关性",
                      "evidence": f"关键词命中率 {rel['avg_pct']}% < 50% 目标",
                      "action": "该渐进替换：把不相关注入换掉，前缀不动"})
    elif rel.get("samples", 0):
        flags.append({"color": "green", "target": "上下文相关性",
                      "evidence": f"关键词命中率 {rel['avg_pct']}% ≥ 50%",
                      "action": "相关度达标，保持"})

    return flags


def markdown(hr, cs, cv, rel, flags) -> str:
    lines = [
        f"# {DOC_TITLE}",
        "",
        "> 这是面板「上下文」页读的可见副本。真源：`mem.token_daily` / `mem.ctx_trace` / `mem.conv`。",
        "> 相关度口径：关键词命中（用户 2026-12-01 拍板 B），不用向量、不额外花钱。",
        "",
        "## 一、缓存命中（真源 token_daily）",
        "",
        f"- 覆盖天数：{hr['days']} 天，调用 {hr['calls']} 次",
        f"- 输入 token：{hr['input_tokens']:,}；缓存读取：{hr['cache_read']:,}",
        f"- **命中率：{hr['hit_pct']}%**（有缓存记录的天数 {hr['days_with_cache']}/{hr['days']}）",
        "",
        "## 二、上下文占用与压缩（真源 ctx_trace）",
        "",
        f"- 记录 {cs['traces']} 条；平均占用 {cs['avg_ctx_pct']}%，峰值 {cs['max_ctx_pct']}%",
        f"- 压缩：丢 {cs['drops']} 次 / 保留 {cs['keeps']} 次；stub 摘要 {cs['stub_summaries']} 次",
        "",
        "## 三、会话清单（真源 conv）",
        "",
        f"- 共 {cv['convs']} 条 / {cv['sources']} 个来源；有模型标注 {cv['has_model']} 条；填了 meta 的 {cv['meta_filled']} 条",
        "- 逐条清单与内容在面板「会话」页查看（复用现成页面）",
        "",
        "## 四、相关度（关键词命中）",
        "",
        f"- 关键词：{'、'.join(rel['keywords'])}",
        f"- 样本 {rel['samples']} 轮，平均命中 **{rel['avg_pct'] if rel['avg_pct'] is not None else '无数据'}%**",
        f"- {rel.get('note', '')}",
        "",
        "## 五、红色批注建议（磁盘整理式）",
        "",
    ]
    icon = {"red": "🔴 该处理", "amber": "🟡 该整理", "green": "🟢 健康"}
    for f in flags:
        lines.append(f"- **{icon[f['color']]}｜{f['target']}**：{f['evidence']} → {f['action']}")
    lines += [
        "",
        "## 六、整理节奏（用户关心的问题）",
        "",
        "- 不是固定 10%：按 **压力 ≥70%** 或 **相关度 <50% 持续 N 轮** 触发",
        "- 动作：只丢最旧历史，前缀逐字节不动，丢之前生成真摘要",
        "- 目标回落到 55%；压缩前后算前缀哈希，不一致就报警",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    import psycopg
    conn = psycopg.connect(os.environ["MEM_DSN"])
    keywords = _arg_keywords()
    hr = hit_rate(conn)
    cs = ctx_stats(conn)
    cv = conv_stats(conn)
    rel = keyword_relevance(conn, keywords)
    flags = red_flags(hr, cs, cv, rel)
    body = markdown(hr, cs, cv, rel, flags)

    print("=== 缓存命中 ===", json.dumps(hr, ensure_ascii=False, default=str))
    print("=== 上下文 ===", json.dumps(cs, ensure_ascii=False, default=str))
    print("=== 会话 ===", json.dumps(cv, ensure_ascii=False, default=str))
    print("=== 相关度 ===", json.dumps({k: v for k, v in rel.items() if k != "rows"}, ensure_ascii=False, default=str))
    print("=== 批注 ===", json.dumps(flags, ensure_ascii=False))
    print("\n--- 报告预览 ---\n", body[:900])

    if not APPLY:
        print("\n dry-run 结束，未写库。要落库加 --apply")
        return

    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    with conn.cursor() as cur:
        cur.execute(
            """insert into mem.doc (path,kind,title,body,hash,user_id,visibility,updated_at)
               values (%s,'ctx-health',%s,%s,%s,%s,'personal',now())
               on conflict (path) do update set
                 title=excluded.title, body=excluded.body, hash=excluded.hash, updated_at=now()
               where mem.doc.hash <> excluded.hash""",
            (DOC_PATH, DOC_TITLE, body, digest, USER),
        )
    conn.commit()
    print(f"\n已写入 mem.doc path={DOC_PATH} hash={digest[:12]}")


if __name__ == "__main__":
    main()
