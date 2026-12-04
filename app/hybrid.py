# -*- coding: utf-8 -*-
"""召回融合层（t-20261202-602c16）：词面候选 × 向量候选 → RRF 融合去重。

分治边界：本模块只做「两路召回列表的融合」，不改 app/ranking.py 的打分权重
（那是 t-20261201-256712 的范围）。词面列表由 ranking.rank 产出，向量列表由
vec_recall.recall 产出。

RRF：score(d) = Σ_list  w_list / (k + rank_list(d))，默认 w_lex=1.0、w_vec=0.5
（词面主导，向量补位——词面必胜 query 的 Top1 不被向量翻盘）；k=60（论文默认）。
降级：vec_hits 为空 → 原样返回词面列表（嵌入不可用不报错）。
无随机：同分按 path 升序稳定排序。
"""
from __future__ import annotations

import os


def _env_float(name: str, default: float) -> float:
    try:
        v = float(os.getenv(name, "") or default)
        return v if v == v else default  # NaN 防
    except (TypeError, ValueError):
        return default


def fuse(query: str, lex_ranked: list[dict], vec_hits: list[dict], topk: int = 10) -> list[dict]:
    """lex_ranked: ranking.rank 的输出（含 rank_score）；vec_hits: [{path, sim}] 按相似度降序。"""
    if not vec_hits:
        return lex_ranked[: max(1, topk)]
    rrf_k = _env_float("MEM_HYBRID_RRF_K", 60.0)
    w_vec = _env_float("MEM_HYBRID_VEC_WEIGHT", 0.5)
    w_lex = _env_float("MEM_HYBRID_LEX_WEIGHT", 1.0)

    scores: dict[str, float] = {}
    rows: dict[str, dict] = {}
    for i, r in enumerate(lex_ranked, 1):
        p = str(r.get("path") or r.get("id") or "")
        scores[p] = scores.get(p, 0.0) + w_lex / (rrf_k + i)
        rows.setdefault(p, r)
    for i, v in enumerate(vec_hits, 1):
        p = str(v.get("path") or "")
        scores[p] = scores.get(p, 0.0) + w_vec / (rrf_k + i)
    ranked = sorted(rows.items(), key=lambda kv: (-scores[kv[0]], kv[0]))
    out = []
    for p, r in ranked[: max(1, topk)]:
        row = dict(r)
        row["rrf_score"] = round(scores[p], 6)
        row["vec_rank"] = next((i for i, v in enumerate(vec_hits, 1) if v["path"] == p), None)
        out.append(row)
    return out
