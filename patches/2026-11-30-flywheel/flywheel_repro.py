"""flywheel_repro.py — 给飞轮测评加「空召回复现 + 索引快照」两栏（2026-11-30，技术副总交审计线落地）。

为什么：
  审计手工实测过「定锚 5 条空召回 4 条复现出 3 条、流量 3 条全部复现出」，说明
  「空召回」里混着大量瞬时态。人手工复现不可持续，且每次环境不一样（08:30 漏跑、
  09:01 补跑就不是同一个环境）。这里把复现做成脚本的一栏，并给每轮带上索引快照。

用法（不改 flywheel_eval 的主流程，只在收尾挂一次）：
    from flywheel_repro import attach_repro
    summary["empty_repro"] = attach_repro(gate_rows, BASE)

判据与边界：
  · 只抽 **count==0** 的行，最多 5 条（ 2026-11-30 定的上限）；
  · 每条先立刻重打一次（"复现一"），仍未命中则隔 60 秒再打一次（"复现二"）；
  · 两栏口径：first（首采）与 repro（复现），复现里带 recovered 布尔；
  · 顺带记录当轮 index 快照（/stats documents、/health uptime、gate 返回的 index.ready/age_ms），
    这样「空召回是时序问题还是真没料」不用再靠猜；
  · 任何异常都不抛出，只在结果里写 error —— 复现是附加信息，不能把整轮测评搞挂。
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

MAX_SAMPLES = 5
RETRY_WAIT_SECONDS = 60


def _post(base: str, path: str, payload: dict, headers: dict, timeout: float):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(base + path, data=body, headers=headers, method="POST")
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data, (time.perf_counter() - started) * 1000.0, None
    except urllib.error.HTTPError as exc:
        return None, (time.perf_counter() - started) * 1000.0, f"HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001
        return None, (time.perf_counter() - started) * 1000.0, f"{type(exc).__name__}: {exc}"


def _get(base: str, path: str, headers: dict, timeout: float = 5.0):
    req = urllib.request.Request(base + path, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def snapshot_env(base: str, headers: dict) -> dict:
    """当轮环境快照：docs 数、uptime、index 状态都记下来（ 2026-11-30 要求）。"""
    stats = _get(base, "/stats", headers)
    health = _get(base, "/health", headers)
    return {
        "documents": stats.get("documents"),
        "conversations": stats.get("conversations"),
        "uptime_s": health.get("uptime_s") or health.get("uptime"),
        "container": health.get("container"),
        "image": health.get("image"),
        "require_key": health.get("require_key"),
        "git_head": health.get("code_sha") or health.get("git_head"),
    }


def _one(base: str, query: str, headers: dict, timeout: float) -> dict:
    data, ms, err = _post(base, "/gate", {"query": query, "limit": 3}, headers, timeout)
    if err:
        return {"count": None, "ms": round(ms, 1), "error": err,
                "index": None, "partial": None}
    results = data.get("results") or []
    return {
        "count": len(results),
        "ms": round(ms, 1),
        "index": data.get("index"),
        "partial": data.get("partial"),
        "degraded": data.get("degraded") or [],
        "recall_mode": data.get("recall_mode"),
    }


def attach_repro(gate_rows, base: str, headers: dict | None = None,
                 timeout: float = 30.0, max_samples: int = MAX_SAMPLES,
                 retry_wait: int = RETRY_WAIT_SECONDS, sleep=time.sleep) -> dict:
    """对空召回抽 ≤max_samples 条做首采/复现两栏比对。返回可直接塞进产物的 dict。"""
    out: dict = {"sampled": 0, "samples": [], "env": {}, "note": ""}
    hdrs = {"content-type": "application/json; charset=utf-8",
            "x-client": "probe:flywheel"}
    if headers:
        hdrs.update(headers)

    out["env"] = snapshot_env(base, hdrs)

    empties = [r for r in (gate_rows or []) if (r.get("count") == 0)]
    if not empties:
        out["note"] = "本轮没有空召回，无需复现"
        return out

    picked = empties[:max_samples]
    out["sampled"] = len(picked)
    for i, row in enumerate(picked):
        q = row.get("full_query") or row.get("query") or ""
        if not q:
            out["samples"].append({"query": "", "error": "缺少原始 query（补丁需在 gate_rows 里存 full_query）"})
            continue
        first = {"count": row.get("count"), "ms": row.get("ms"),
                 "index": row.get("index"), "partial": row.get("partial")}
        r1 = _one(base, q, hdrs, timeout)
        r2 = None
        if r1.get("count") == 0:
            sleep(retry_wait)
            r2 = _one(base, q, hdrs, timeout)
        recovered_1 = (r1.get("count") or 0) > 0
        recovered_2 = (r2 or {}).get("count", 0) > 0 if r2 else False
        out["samples"].append({
            "query": q[:120],
            "first": first,
            "repro_1": r1,
            "repro_2": r2,
            "recovered": bool(recovered_1 or recovered_2),
            "recovered_at_attempt": 1 if recovered_1 else (2 if recovered_2 else None),
        })
        if i + 1 < len(picked):
            time.sleep(1)  # 别把服务打满，逐条串行

    got = sum(1 for s in out["samples"] if s.get("recovered"))
    out["recovered"] = got
    out["recovered_pct"] = round(100.0 * got / len(out["samples"]), 1) if out["samples"] else None
    out["note"] = f"抽 {len(out['samples'])} 条空召回，复现出 {got} 条"
    return out
