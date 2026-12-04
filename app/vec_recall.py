# -*- coding: utf-8 -*-
"""向量召回层（t-20261202-602c16）：只管「召回更多相关候选」，不动排序权重（那是
app/ranking.py / t-20261201-256712 的范围）。方案分治见 mem.doc:
cloud/owner/pending/20261202-929e6221.md。

实现（2026-12-03 用户定：用本地 Qwen3-Embedding-4B GGUF + 显卡）：
  - 嵌入通道 = 本地 llama-server（OpenAI 兼容 /v1/embeddings，端口 18501，
    模型 E:\\ai\\lmmodel\\qwen\\Qwen3-Embedding-4B 的 Q4_K_M GGUF 副本，
    -ngl 99 全层上 GPU，RTX 2080Ti 22GB）；原生 2560 维，last-token pooling，
    返回已归一化向量；
  - 索引离线批量构建，落磁盘 npz（**零 DDL**，不建表不建列）：
    app/.cache/vec_index_<user_id>.npz，按 user_id 分文件（user_id 隔离硬约束）；
  - query 期 numpy 余弦 top-k（5k 文档 × 2560 维内存内即可）；
  - **降级承诺**：嵌入服务不可达/超时/索引不存在 → 返回 []，不抛错，检索退回纯词面。

无随机性：服务端同模型同文本 → 同向量（实测两次逐值一致）；索引离线构建后查询期只读。
运行时依赖：构建与查询期都需要 llama-server 在 18501 存活；只跑词面检索则不需要。
"""
from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path

import numpy as np

_APP_DIR = Path(__file__).resolve().parent
EMBED_URL = os.getenv("MEM_EMBED_URL", "http://127.0.0.1:18501/v1/embeddings")
EMBED_TIMEOUT = float(os.getenv("MEM_EMBED_TIMEOUT", "300"))
INDEX_DIR = Path(os.getenv("MEM_VEC_INDEX_DIR", str(_APP_DIR / ".cache")))
DOC_HEAD_CHARS = int(os.getenv("MEM_VEC_DOC_HEAD", "1200"))  # 正文截断：标题+前 N 字
DEFAULT_TOPK = 50
BATCH = int(os.getenv("MEM_VEC_BATCH", "16"))


class _Unavailable(Exception):
    """嵌入通道不可用（服务不可达/超时/出错），调用方按降级处理。"""


def embed(texts: list[str]) -> np.ndarray:
    """批量嵌入（服务端已归一化，此处仅做形状/类型收敛）。失败抛 _Unavailable。"""
    if not texts:
        return np.zeros((0, 2560), dtype=np.float32)
    try:
        req = urllib.request.Request(
            EMBED_URL,
            data=json.dumps({"input": texts}, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=EMBED_TIMEOUT) as r:
            data = json.loads(r.read().decode("utf-8"))["data"]
    except Exception as e:
        raise _Unavailable(f"embed service unavailable: {e}") from e
    vecs = [d["embedding"] for d in data]
    if len(vecs) != len(texts):
        raise _Unavailable(f"embed service returned {len(vecs)} vectors for {len(texts)} texts")
    return np.asarray(vecs, dtype=np.float32)


def _doc_text(title: str, body: str) -> str:
    t = (title or "").strip()
    b = (body or "")[:DOC_HEAD_CHARS]
    return f"{t}\n{b}"


def index_path(user_id: str) -> Path:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in user_id)
    return INDEX_DIR / f"vec_index_{safe}.npz"


def build_index(user_id: str, dsn: str, batch_size: int = BATCH) -> dict:
    """离线批量构建该 user 的文档向量索引（mem.doc 全量，path 升序保证确定性）。

    返回统计；嵌入服务/库不可用抛 _Unavailable/原异常（构建是显式动作，失败应当暴露）。
    """
    import psycopg

    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "select path, title, body from mem.doc where user_id=%s order by path asc",
                (user_id,),
            )
            rows = cur.fetchall()
    paths = [r[0] for r in rows]
    texts = [_doc_text(r[1], r[2]) for r in rows]
    vecs: list[np.ndarray] = []
    for i in range(0, len(texts), batch_size):
        vecs.append(embed(texts[i : i + batch_size]))
    mat = np.vstack(vecs) if vecs else np.zeros((0, 2560), dtype=np.float32)
    out = index_path(user_id)
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, paths=np.array(paths, dtype=object), mat=mat)
    return {"user_id": user_id, "docs": len(paths), "dim": int(mat.shape[1]), "file": str(out)}


_idx_cache: dict = {}


def _load_index(user_id: str):
    """加载索引（按 mtime 缓存）。文件不存在 → None（调用方降级）。"""
    p = index_path(user_id)
    if not p.exists():
        return None
    mtime = p.stat().st_mtime
    cached = _idx_cache.get(user_id)
    if cached and cached[0] == mtime:
        return cached[1]
    data = np.load(p, allow_pickle=True)
    paths = [str(x) for x in data["paths"]]
    mat = data["mat"].astype(np.float32)
    _idx_cache[user_id] = (mtime, {"paths": paths, "mat": mat})
    return _idx_cache[user_id][1]


def recall(query: str, user_id: str, topk: int = DEFAULT_TOPK) -> list[dict]:
    """向量召回 top-k。嵌入服务不可用/索引缺失 → []（降级，不报错）。"""
    q = (query or "").strip()
    if not q:
        return []
    try:
        idx = _load_index(user_id)
        if not idx or not idx["paths"]:
            return []
        qv = embed([q])[0]
        sims = idx["mat"] @ qv  # 归一化向量点积=余弦
        order = np.argsort(-sims, kind="stable")
        out = []
        for i in order[: max(1, int(topk))]:
            out.append({"path": idx["paths"][int(i)], "sim": round(float(sims[int(i)]), 6)})
        return out
    except _Unavailable:
        return []
    except Exception:
        return []  # 降级承诺：任何嵌入期异常都不拖垮检索
