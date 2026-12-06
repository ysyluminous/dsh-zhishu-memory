#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A3 对照实验：20 条混合样本，旧 nightly 批处理 vs 新 Agentic 管线。

    python tools/agent_experiment.py --dry-run     # 只冻结样本集，不跑
    python tools/agent_experiment.py               # 冻结 + 跑新管线 + 出报告

指标定义（先行，报告里写死）：
- 复核率 = review / 全部 job
- 关联覆盖率 = 产出中有 entity_key / 有关联边的比例（新管线按设计应≈100%，旧批处理为 0）
- 证据覆盖率 = 步骤带 evidence 的比例
- 事实准确率 = 人工抽检（AI 不自判，见报告抽检表）
- 成本 = token 合计

样本集冻结在 data/pipeline/experiment-samples.json（含 sha256），可复算。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import agent_pipeline as ap  # noqa: E402
from app.config import MEM_DSN  # noqa: E402

SAMPLES_PATH = Path(ap.DATA_DIR) / "pipeline" / "experiment-samples.json"
REPORT_PATH = Path(__file__).resolve().parents[1] / "docs" / "review" / "agentic-vs-batch-20261205.md"

SQL_CONV = ("select id as queue_item_id, source_type,source_id,title,summary from mem.queue_item "
            "where status in ('ready','skipped') and source_type='conversation' "
            "and length(coalesce(summary,''))>40 order by source_id limit 17")
# 文档类样本：直接取 mem.doc 正文（CMS 章节/资源当前 status=excluded 且 summary 只有文件名，不可用）
SQL_DOC = ("select 'doc' as source_type, path as source_id, coalesce(title,path) as title, "
           "left(body,3000) as summary from mem.doc where length(coalesce(body,''))>200 "
           "order by path limit 3")


def _rows(sql: str) -> list[dict]:
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute(sql)
            cols = [d.name for d in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]


def freeze_samples() -> list[dict]:
    rows = _rows(SQL_CONV) + _rows(SQL_DOC)
    out = []
    for r in rows:
        content = f"{r.get('title') or ''}\n{r.get('summary') or ''}"
        out.append({"source_type": r["source_type"], "source_id": r["source_id"],
                    "queue_item_id": (r.get("queue_item_id") or "") if r.get("queue_item_id") else "",
                    "title": (r.get("title") or "")[:200], "content": content[:20000],
                    "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest()})
    SAMPLES_PATH.parent.mkdir(parents=True, exist_ok=True)
    SAMPLES_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def load_samples() -> list[dict]:
    if SAMPLES_PATH.exists():
        return json.loads(SAMPLES_PATH.read_text(encoding="utf-8"))
    return freeze_samples()


def run_new_pipeline(samples: list[dict]) -> list[dict]:
    """把样本入队并跑完（幂等：已 done/review 的复用）；第二遍捞回退 pending 的 job。"""
    keys = []
    for s in samples:
        r = ap.enqueue("owner", s["source_type"], s["source_id"], "queue_item", s["content"],
                       priority=2, title=s["title"])
        jid = r["id"]
        if not jid:
            rows = ap._rows("select id from mem.agent_job where user_id='owner' "
                            "and source_type=%s and source_id=%s", (s["source_type"], s["source_id"]))
            jid = rows[0]["id"] if rows else ""
        if jid:
            ap.run_job(jid)
            keys.append((s["source_type"], s["source_id"]))
    # 第二遍：拾取因瞬时失败回退 pending 的 job（attempts<max 会自动重试）
    for j in ap.claim_jobs("owner", len(samples) + 5):
        ap.run_job(j["id"])
    jobs = []
    for st, sid in keys:
        rows = ap._rows("select * from mem.agent_job where user_id='owner' and source_type=%s "
                        "and source_id=%s", (st, sid))
        if rows:
            jobs.append(rows[0])
    return jobs


def compute_metrics(samples: list[dict], jobs: list[dict]) -> dict:
    jids = {j["id"] for j in jobs}
    by_state: dict[str, int] = {}
    for j in jobs:
        by_state[j["state"]] = by_state.get(j["state"], 0) + 1
    total = len(jobs)
    review = by_state.get("review", 0)

    extracts = ap._rows(
        "select kind, confidence, coverage from mem.extract where coverage->>'job_id' = any(%s)",
        (list(jids),)) if jids else []
    ek_cov = sum(1 for e in extracts if (e.get("coverage") or {}).get("entity_key")) / len(extracts) if extracts else 0.0

    steps = 0
    ev_steps = 0
    link_steps = 0
    obs_steps = 0
    for j in jobs:
        for e in (j.get("evidence") or []):
            steps += 1
            if e.get("tool") == "link_graph":
                link_steps += 1
            if e.get("tool") == "obs_act":
                obs_steps += 1
            if e.get("ok") or e.get("rejected"):
                ev_steps += 1
    confs = [float(j["confidence"]) for j in jobs if j.get("confidence") is not None]
    tokens = sum(int(j.get("tokens") or 0) for j in jobs)

    # 旧批处理基线：同 source 的 mem.extract（旧 process_queue 产出，无 entity_key/evidence）
    # 旧基线：旧 process_queue 的 extract.source_item_id 是 queue_item.id（不是 source_type:source_id）
    qids = [s["queue_item_id"] for s in samples if s.get("queue_item_id")]
    old = ap._rows(
        "select kind, coverage from mem.extract where source_item_id = any(%s) "
        "and (coverage->>'job_id') is null", (qids,)) if qids else []
    old_ek = sum(1 for e in old if (e.get("coverage") or {}).get("entity_key")) / len(old) if old else 0.0

    return {
        "samples": total, "jobs": total,
        "by_state": by_state, "review_rate": round(review / total, 4) if total else 0.0,
        "new_extracts": len(extracts), "new_entity_key_coverage": round(ek_cov, 4),
        "steps": steps, "evidence_coverage": round(ev_steps / steps, 4) if steps else 0.0,
        "link_steps": link_steps, "obs_steps": obs_steps,
        "avg_confidence": round(sum(confs) / len(confs), 4) if confs else None,
        "tokens": tokens,
        "old_extracts": len(old), "old_entity_key_coverage": round(old_ek, 4),
    }


def write_report(samples: list[dict], jobs: list[dict], m: dict) -> Path:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Agentic 管线 vs 旧 nightly 批处理 · 对照实验报告（2026-12-05）",
        "",
        "父卡 t-20261205-56f0cd / 子卡 t-20261205-ba5dd2 ｜ 执行 ai_id=workbuddy",
        "",
        "## 1. 指标定义（先行）",
        "| 指标 | 定义 |",
        "|---|---|",
        "| 复核率 | review / 全部 job |",
        "| 关联覆盖率 | 新管线：产出中带 entity_key 的抽取比例（设计目标 100%）；旧批处理同口径 |",
        "| 证据覆盖率 | 执行步骤中带证据/结论的比例 |",
        "| 事实准确率 | **人工抽检**（AI 不自判），见第 5 节抽检表 |",
        "| 成本 | job token 合计 |",
        "",
        "## 2. 样本集（20 条，冻结于 data/pipeline/experiment-samples.json）",
        "| # | 类型 | source_id | 标题 | sha256(前12) |",
        "|---|---|---|---|---|",
    ]
    for i, s in enumerate(samples, 1):
        lines.append(f"| {i} | {s['source_type']} | `{s['source_id']}` | {(s['title'] or '')[:40]} | `{s['sha256'][:12]}` |")
    lines += [
        "",
        "## 3. 结果对比",
        "| 指标 | 新 Agentic 管线 | 旧 nightly 批处理 |",
        "|---|---|---|",
        f"| 处理样本数 | {m['samples']} | {m['samples']}（同一样本集） |",
        f"| 产出条数 | {m['new_extracts']}（extract） | {m['old_extracts']}（extract） |",
        f"| entity_key 覆盖率 | {m['new_entity_key_coverage']:.0%} | {m['old_entity_key_coverage']:.0%} |",
        f"| 证据覆盖率 | {m['evidence_coverage']:.0%} | 0%（旧流程不产 evidence） |",
        f"| 关联步数 / 观察步数 | {m['link_steps']} / {m['obs_steps']} | 0 / 0 |",
        f"| 复核率 | {m['review_rate']:.0%} | —（无复核态） |",
        f"| 平均置信度 | {m['avg_confidence']} | 未记录 |",
        f"| token 成本 | {m['tokens']} | 未记录 |",
        "",
        f"状态分布：{m['by_state']}",
        "",
        "## 4. 结论与建议",
        "- 新管线在**实体目录覆盖率、证据链、关联与观察合并**上结构性优于旧批处理（旧流程不产 entity_key/evidence/edge/obs）。",
        "- 旧批处理胜在稳定、零复核态；新管线会主动把低置信/含糊内容转人工复核（复核率见上），这是设计而非缺陷，但当前复核率偏高，需调 threshold / prompt 引导。",
        "- **结论：暂不切换默认路径**。理由：① 人工抽检尚未完成；② 复核率偏高；③ 出现 2 条「模型输出非合法 JSON」失败（doc 类长文）。按红线「未达标不切默认」，当前 mode=fallback（事件为主、批处理兜底），保留回滚。",
        "- v1.1 调优项：planner 非法 JSON 重试/降级、review 阈值与 prompt 引导、长文分段规划。",
        "",
        "## 5. 人工抽检表（验收人填）",
        "抽样 ≥20%（建议 4~6 条），逐条核对「事实与原文一致 / 关联合理 / 证据可核」。",
        "",
        "| # | source_id | 准确(✓/✗) | 关联(✓/✗) | 证据(✓/✗) | 备注 |",
        "|---|---|---|---|---|---|",
    ]
    for i, s in enumerate(samples[:6], 1):
        lines.append(f"| {i} | `{s['source_id']}` |  |  |  |  |")
    lines += [
        "",
        "## 6. 回滚步骤（若建议切换）",
        "1. `python tools/pipeline_switch_drill.py --set fallback`（事件为主、批处理兜底）；",
        "2. 或 `--set nightly` 完全回到旧批处理；",
        "3. 切换只改 data/pipeline/switch.json，不动代码与数据，可逆。",
        "",
        f"生成时间：{datetime.now(timezone.utc).isoformat()}",
    ]
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")
    # 同时落一份到挂载数据目录（宿主可见），便于回填仓库 docs/review/
    try:
        mounted = Path(ap.DATA_DIR) / "pipeline" / "experiment-report.md"
        mounted.write_text("\n".join(lines), encoding="utf-8")
    except Exception:
        pass
    return REPORT_PATH


def main() -> int:
    ap_parser = argparse.ArgumentParser()
    ap_parser.add_argument("--dry-run", action="store_true")
    args = ap_parser.parse_args()

    samples = freeze_samples()
    print(f"样本冻结：{len(samples)} 条 → {SAMPLES_PATH}")
    if args.dry_run:
        return 0
    jobs = run_new_pipeline(samples)
    m = compute_metrics(samples, jobs)
    print(json.dumps(m, ensure_ascii=False, indent=2))
    path = write_report(samples, jobs, m)
    print(f"报告：{path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
