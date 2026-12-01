"""策展人（Curator）：用 LLM 做「规则做不好」的那部分判断（2026-11-20）。

## 为什么需要这一层

用户问「立即跑一轮维护是调用 AI 吗」，答案是**不是**——现有维护全是规则：
词表子串匹配、正则清洗、状态位判断。规则能做的是机械活：

    能靠规则（已实现）                     只能靠语义判断（本模块）
    ─────────────────────                ─────────────────────────
    path 里的非法字符清洗                  碎片事项该挂到树的哪一支
    磁盘路径型标题收敛成「本机配置」        两个事项是不是同一件事（该合并）
    会话有没有产出结论 → 推进状态          这件事的主线该怎么一句话讲
    links 去重、幂等                      复盘该提炼哪三条

后者不是阈值能调的：树有 87 个节点、分支名是「智枢」「guoxue」「记忆系统」这类
语义标签，判断一条碎片归哪个分支，本质上是理解内容，不是字面匹配。

## 设计原则：AI 判断，规则执行

- LLM **只输出结构化决策**（挂哪一枝、要不要合并、主线一句话），不直接改数据
- 真正的写入仍走 `issues.set_path` / `issues.link`，可审计、可回滚
- **没配端点就整体跳过**，绝不悄悄降级成规则——否则面板会显示"AI 跑过"，那是撒谎
- 复用系统里已有的 LLM 通道（`growth_llm` 的 LLM_BASE_URL / LLM_MODEL / LLM_API_KEY）

## 成本控制

- 批量：一次请求处理多个候选，而不是一条一次
- 只处理「规则确实判不了」的：没有主题归属的碎片、疑似重复的节点
- 结果按内容哈希缓存（`data/curator/cache.json`），同样的内容不重复问
- 有上限：单轮最多处理 N 条（默认 20），超出留到下轮
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import time
from typing import Any

from .config import DATA_DIR

_DIR = pathlib.Path(os.environ.get("MEM_CURATOR_DIR", str(DATA_DIR / "curator")))
_CACHE = _DIR / "cache.json"
MAX_ITEMS = int(os.environ.get("MEM_CURATOR_MAX") or 20)

_SYSTEM = (
    "你是记忆库的策展人。用户有一套「事项树」，每个节点有 path（如 工作/编程/智枢/guoxue）"
    "和一句标题。给你若干条尚未归类的内容，你要判断每条该挂到树上的哪个位置。\n"
    "只输出 JSON，不要解释、不要代码块。格式：\n"
    '{"placements":[{"id":"<内容id>","path":"<父节点path 或 新分支建议>",'
    '"action":"attach|new_branch|skip","confidence":0.0-1.0,"reason":"<20字内中文理由>"}]}\n'
    "规则：\n"
    "1. 优先挂到已有节点（path 必须从给定的节点列表里选），confidence ≥0.7 才算有把握；\n"
    "2. 确实属于一个全新领域时才给 action=new_branch，path 写建议的父级+新分支名；\n"
    "3. 内容太泛、看不出归属的给 skip，不要硬塞；\n"
    "4. 理由要具体（提到内容里的哪个词让你这么判断），不要写「相关」这种空话。"
)


def available() -> bool:
    """有端点才能用；没配就整体跳过，不降级。

    2026-12-01：判断从「环境变量有没有」改成「llm_config 能不能取到端点」，
    这样面板写进 registry.json 或复用本地 Strata 也能算「已配置」。
    """
    return _endpoint() is not None


def _endpoint():
    """统一取端点（环境变量 / registry.json / 本地 Strata 三档依次尝试）。"""
    try:
        from . import llm_config
    except ImportError:  # 脚本方式直接跑 curator.py
        import llm_config  # type: ignore
    return llm_config.get_endpoint() or llm_config.local_strata_endpoint()


def _hash(text: str) -> str:
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()[:16]


def _load_cache() -> dict[str, Any]:
    try:
        data = json.loads(_CACHE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_cache(data: dict[str, Any]) -> None:
    try:
        _CACHE.parent.mkdir(parents=True, exist_ok=True)
        _CACHE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def _post(payload: dict[str, Any], timeout: float) -> dict[str, Any] | None:
    """转发到已有的 LLM 通道，避免再写一套 HTTP。"""
    try:
        from . import growth_llm as _llm

        return _llm._post_json(payload, timeout)  # noqa: SLF001
    except Exception:
        return None


def _pick_json(text: str) -> dict[str, Any] | None:
    raw = (text or "").strip()
    if not raw:
        return None
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.S)
    if fenced:
        raw = fenced.group(1)
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(raw[start:end + 1])
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def propose_placements(candidates: list[dict[str, Any]],
                       tree_nodes: list[dict[str, Any]]) -> dict[str, Any]:
    """给一批「规则判不了」的内容提归位建议。

    candidates: [{id, title, summary}]
    tree_nodes: [{path, title, count}]
    返回 {ok, placements: [...], ms, cached}
    """
    if not available():
        return {"ok": False, "reason": "LLM 未配置（LLM_BASE_URL / LLM_MODEL）", "placements": []}
    if not candidates or not tree_nodes:
        return {"ok": True, "placements": [], "ms": 0}

    cache = _load_cache()
    todo: list[dict[str, Any]] = []
    placements: list[dict[str, Any]] = []
    for item in candidates[:MAX_ITEMS]:
        key = _hash(json.dumps([item.get("title"), item.get("summary")], ensure_ascii=False))
        hit = cache.get(key)
        if hit:
            placements.append({**hit, "id": item.get("id"), "cached": True})
            continue
        todo.append(item)

    if todo:
        listing = "\n".join(
            f'- {n.get("path")}  （{n.get("title") or ""}，{n.get("count") or 0} 条）'
            for n in tree_nodes
        )
        payload_in = "\n\n".join(
            f'[id={item.get("id")}]\n标题：{item.get("title")}\n内容：{(item.get("summary") or "")[:400]}'
            for item in todo
        )
        user = (
            f"## 现有事项树节点\n{listing}\n\n## 待归类内容（{len(todo)} 条）\n{payload_in}"
        )
        started = time.monotonic()
        ep = _endpoint()
        if ep is None:
            return {"ok": False, "reason": "LLM 未配置", "placements": placements, "ms": 0}
        base = ep.base
        model = ep.model
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": _SYSTEM},
                {"role": "user", "content": user},
            ],
            "temperature": 0.1,
        }
        resp = _post(body, float(os.getenv("MEM_CURATOR_TIMEOUT") or 30))
        ms = int((time.monotonic() - started) * 1000)
        if not resp:
            return {"ok": False, "reason": "LLM 调用失败", "placements": placements, "ms": ms}
        text = ""
        try:
            text = resp["choices"][0]["message"]["content"]
        except Exception:
            return {"ok": False, "reason": "LLM 返回结构异常", "placements": placements, "ms": ms}
        data = _pick_json(text)
        if not data:
            return {"ok": False, "reason": "LLM 输出不是合法 JSON", "placements": placements, "ms": ms,
                    "raw": (text or "")[:400]}
        for row in data.get("placements") or []:
            if not isinstance(row, dict):
                continue
            aid = str(row.get("id") or "")
            if not aid:
                continue
            clean = {
                "path": str(row.get("path") or ""),
                "action": str(row.get("action") or "attach"),
                "confidence": float(row.get("confidence") or 0),
                "reason": str(row.get("reason") or "")[:60],
            }
            placements.append({**clean, "id": aid})
            src = next((c for c in todo if str(c.get("id")) == aid), None)
            if src:
                key = _hash(json.dumps([src.get("title"), src.get("summary")], ensure_ascii=False))
                cache[key] = clean
        _save_cache(cache)
        return {"ok": True, "placements": placements, "ms": ms, "asked": len(todo)}

    return {"ok": True, "placements": placements, "ms": 0, "asked": 0}
