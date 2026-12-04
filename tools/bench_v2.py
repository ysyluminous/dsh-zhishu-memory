# -*- coding: utf-8 -*-
"""bench v2：四指标评测（t-20261201-c897de 建；t-20261201-256712 加排序层双口径）。

一条命令跑出 Recall@1/@3/@5 + MRR。
用法：python tools/bench_v2.py [--topk 5] [--json] [--rank legacy|scored|compare]

口径（排序层与召回层分治，方案 mem.doc: cloud/owner/pending/20261202-929e6221.md）：
  - 召回层不动：ilike OR 召回候选池（limit 200，order by updated_at desc, path asc 定序）；
  - --rank legacy：池内取 updated_at 最前 topk（= 基线口径，复现 2026-12-01 基线）；
  - --rank scored：app.ranking 排序层重排（精确串 > 标题 > 正文片段 + 数字串加权）；
  - --rank compare：同脚本跑双口径并输出对照表 + 候选池内金标准命中率（区分召回锅/排序锅）。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.bench_v2_queries import BENCH_V2_QUERIES  # noqa: E402
from app import ranking  # noqa: E402
from app import vec_recall  # noqa: E402
from app import hybrid  # noqa: E402

# 候选池上限：纯词面 recall@200 是基线报告给出的召回口径
POOL_LIMIT = 200


def _hit_at_k(results: list[dict], expected: str, k: int) -> bool:
    """expected doc path 是否在前 k 条结果里（按 path 匹配）。"""
    for r in results[:k]:
        rid = r.get("id") or r.get("path") or ""
        if rid == expected or expected in str(rid):
            return True
    return False


def _mrr(results: list[dict], expected: str) -> float:
    """Mean Reciprocal Rank：expected 首次出现的位次倒数。"""
    for i, r in enumerate(results, 1):
        rid = r.get("id") or r.get("path") or ""
        if rid == expected or expected in str(rid):
            return 1.0 / i
    return 0.0


def _recall_pool(cur, query: str, user_id: str = "owner") -> tuple[list[dict], float]:
    """召回层（与基线同一 WHERE，只扩池不定名次）：ilike OR → 候选池 200 条。

    order by updated_at desc, path asc 保证池成员与次序确定（无随机）。
    返回 (池, 耗时)。
    """
    t0 = time.time()
    terms = [t for t in query.replace("，", " ").replace(",", " ").split() if len(t) >= 2]
    if not terms:
        terms = [query[:4]]
    where_parts = []
    params: list = [user_id]
    for t in terms:
        where_parts.append("title ilike %s or body ilike %s")
        params.extend([f"%{t}%", f"%{t}%"])
    where_clause = " or ".join(where_parts)
    cur.execute(
        f"""select path, title, body, updated_at from mem.doc
            where user_id=%s and ({where_clause})
            order by updated_at desc, path asc
            limit {POOL_LIMIT}""",
        params,
    )
    pool = [
        {"path": r[0], "title": r[1] or "", "body": r[2] or "", "updated_at": r[3]}
        for r in cur.fetchall()
    ]
    return pool, time.time() - t0


def _aggregate(details: list[dict], topk: int) -> dict:
    n = len(details)
    r1 = sum(1 for d in details if d["hit@1"])
    r3 = sum(1 for d in details if d["hit@3"])
    rk = sum(1 for d in details if d[f"hit@{topk}"])
    mrr_sum = sum(d["mrr"] for d in details)
    return {
        "total": n,
        "recall@1": round(r1 / n, 3),
        "recall@3": round(r3 / n, 3),
        f"recall@{topk}": round(rk / n, 3),
        "mrr": round(mrr_sum / n, 3),
        "avg_time_s": round(sum(d["elapsed_s"] for d in details) / n, 2),
        "pool_hit": sum(1 for d in details if d.get("pool_hit")),
    }


def run_bench(topk: int = 5, rank_mode: str = "scored", recall_mode: str = "lexical") -> dict:
    """跑 20 条 query，返回四指标 + 逐条详情。

    rank_mode: legacy（updated_at 裸排序=基线）| scored（app.ranking 排序层）。
    recall_mode: lexical（纯词面候选池）| hybrid（词面池 ∪ 向量 top50，RRF 融合）。
    """
    import psycopg
    from app.config import MEM_DSN

    details: list[dict] = []
    conn = psycopg.connect(MEM_DSN)
    try:
        with conn.cursor() as cur:
            for q in BENCH_V2_QUERIES:
                query = q["query"]
                expected = q["expected"]
                pool, recall_s = _recall_pool(cur, query)
                pool_hit = any(p["path"] == expected for p in pool)
                vec_hits = []
                if recall_mode == "hybrid":
                    t0v = time.time()
                    vec_hits = vec_recall.recall(query, "owner", 50)
                    recall_s += time.time() - t0v
                    if vec_hits:
                        have = {p["path"] for p in pool}
                        extra = [v for v in vec_hits if v["path"] not in have]
                        if extra:  # 向量补召回的文档补齐 title/body 再进排序层
                            cur.execute(
                                "select path, title, body, updated_at from mem.doc "
                                "where user_id=%s and path = any(%s)",
                                ("owner", [v["path"] for v in extra]),
                            )
                            by_path = {r[0]: r for r in cur.fetchall()}
                            for v in extra:
                                r = by_path.get(v["path"])
                                if r:
                                    pool.append({"path": r[0], "title": r[1] or "",
                                                 "body": r[2] or "", "updated_at": r[3]})
                    pool_hit = pool_hit or any(v["path"] == expected for v in vec_hits)
                t0 = time.time()
                if rank_mode == "legacy":
                    rows = pool[:topk]
                elif recall_mode == "hybrid":
                    lex_ranked = ranking.rank(query, pool, len(pool))
                    rows = hybrid.fuse(query, lex_ranked, vec_hits, topk)
                else:
                    rows = ranking.rank(query, pool, topk)
                elapsed = time.time() - t0

                results = [{"id": r["path"], "title": r["title"]} for r in rows]
                h1 = _hit_at_k(results, expected, 1)
                h3 = _hit_at_k(results, expected, 3)
                hk = _hit_at_k(results, expected, topk)
                mrr = _mrr(results, expected)

                details.append({
                    "id": q["id"], "query": query, "expected": expected,
                    "hit@1": h1, "hit@3": h3, f"hit@{topk}": hk,
                    "mrr": round(mrr, 3),
                    "pool_hit": pool_hit,
                    "pool_size": len(pool),
                    "vec_hits": len(vec_hits),
                    "expected_vec_rank": next((i for i, v in enumerate(vec_hits, 1)
                                               if v["path"] == expected), None),
                    "recall_s": round(recall_s, 3),
                    "elapsed_s": round(elapsed, 2),
                    "top1_id": (results[0].get("id") or "")[:60] if results else "",
                })
    finally:
        conn.close()
    return {"summary": _aggregate(details, topk), "details": details}


def _print_report(result: dict, topk: int, title: str) -> None:
    s = result["summary"]
    print(f"{title}（{s['total']} 条 query, topk={topk}）")
    print(f"  Recall@1: {s['recall@1']:.1%}")
    print(f"  Recall@3: {s['recall@3']:.1%}")
    print(f"  Recall@{topk}: {s[f'recall@{topk}']:.1%}")
    print(f"  MRR:      {s['mrr']:.3f}")
    print(f"  平均耗时: {s['avg_time_s']}s/条")
    print(f"  候选池内金标准命中: {s.get('pool_hit', '-')}/{s['total']}")
    print()
    print("逐条命中：")
    for d in result["details"]:
        mark = "✓" if d["hit@1"] else ("△" if d["hit@3"] else "✗")
        pool_mark = "" if d.get("pool_hit") else " [池外]"
        print(f"  {mark} {d['id']} {d['query'][:30]:30s} → {d['top1_id'][:44]}{pool_mark}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--topk", type=int, default=5)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--rank", choices=["legacy", "scored", "compare"], default="scored")
    ap.add_argument("--recall", choices=["lexical", "hybrid"], default="lexical")
    args = ap.parse_args()

    t0 = time.time()
    if args.rank == "compare":
        legacy = run_bench(topk=args.topk, rank_mode="legacy")
        scored = run_bench(topk=args.topk, rank_mode="scored", recall_mode=args.recall)
        total_time = time.time() - t0
        _print_report(legacy, args.topk, "bench v2 [legacy=基线口径]")
        print()
        _print_report(scored, args.topk, "bench v2 [scored=排序层]")
        print()
        sl, ss = legacy["summary"], scored["summary"]
        print("前后对照（同一脚本、同一候选池，只换排序层）：")
        print(f"  指标          legacy 基线    scored 排序层   提升")
        for key in ("recall@1", "recall@3", f"recall@{args.topk}", "mrr"):
            dl, ds = sl[key], ss[key]
            print(f"  {key:12s}  {dl:>10.3f}    {ds:>10.3f}    {ds - dl:+.3f}")
        if not args.json:
            print(f"  总耗时: {total_time:.1f}s")
            return 0
        out = {
            "legacy": {**legacy, "total_time_s": round(total_time, 2)},
            "scored": scored,
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    result = run_bench(topk=args.topk, rank_mode=args.rank, recall_mode=args.recall)
    total_time = time.time() - t0

    if args.json:
        result["total_time_s"] = round(total_time, 2)
        result["rank_mode"] = args.rank
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        _print_report(result, args.topk, f"bench v2 [{args.rank}]")
        print(f"  总耗时: {total_time:.1f}s")

    return 0


if __name__ == "__main__":
    sys.exit(main())
