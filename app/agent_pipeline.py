"""Agentic 自维护记忆管线核心（A2，父卡 t-20261205-56f0cd / 子卡 t-20261205-9876c6）。

事件驱动：queue_item / doc / conv 进来 → `enqueue` 生成 mem.agent_job（pending，带 source
快照 hash）→ planner（LLM 自主规划 JSON plan）→ executor（白名单工具）→ guard
（置信度 / 去重 / 预算 / attempts）→ 写回 mem.extract / graph_node / edge / observation。

复用优先（不另起炉灶）：
- 端点与解析：`llm_config.get_endpoint` / `parse_json_loose`（A1 起含面板默认端点）。
- 观察层：`observation.decide / backfill / relocate`（四语义 + 证据链）。
- 预算/阈值：`pipeline_config`（日预算、单 job 上限、复核阈值、attempts、工具白名单）。
- 实体词典：`mem.entity_registry`（planner 候选 entity_key、关系白名单、真源标记）。
- 写回：`mem.extract / graph_node / edge`。

纪律：plan 之外的动作一律拒绝；未登记 entity_key 拒绝写入；关系词必须在
registry.relations ∩ mem.edge 词表内；低置信进人工复核，不阻塞后续 job。
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import sqlite3
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any

import psycopg

from .config import DATA_DIR, DEFAULT_USER, MEM_DSN
from . import llm_config, observation, pipeline_config

TOOL_VERSION = "a2-v1"

# 工具白名单（plan 里出现别的工具名一律拒绝）
TOOL_WHITELIST = [
    "read_source",
    "write_extract",
    "link_graph",
    "obs_act",
    "verify_citation",
    "request_review",
]

TOOL_SPECS = [
    {"name": "read_source", "desc": "读取源内容（只读）", "params": {}},
    {"name": "write_extract", "desc": "写一条提炼（fact/decision/summary）",
     "params": {"kind": "fact|decision|summary", "title": "字符串", "body": "字符串",
                "confidence": "0-1", "entity_key": "必须来自候选实体目录"}},
    {"name": "link_graph", "desc": "建一条关联边（关系词受白名单约束）",
     "params": {"src": "节点id", "dst": "节点id", "relation": "白名单关系词",
                "entity_key": "必须来自候选实体目录"}},
    {"name": "obs_act", "desc": "合并/更新观察（复用 observation 四语义）",
     "params": {"action": "create|evidence|update|noop", "statement": "一句话事实",
                "kind": "事件类型", "entity_key": "必须来自候选实体目录",
                "evidence": [{"source": "", "anchor": "", "note": ""}]}},
    {"name": "verify_citation", "desc": "核对引用片段（sha256 + 原文包含）",
     "params": {"quote": "原文片段", "sha256": "可选，校验用"}},
    {"name": "request_review", "desc": "转人工复核（不阻塞其他 job）",
     "params": {"reason": "原因"}},
]

_PLANNER_SYSTEM = (
    "你是「智枢记忆」的 Agentic 记忆管线规划器。任务：对给定的一条新内容，自主规划一组动作，"
    "把有价值的信息沉淀进记忆（提炼事实/决策/摘要、建立实体关联、合并观察、核对引用）。\n"
    "要求：\n"
    "1. 只从【候选实体目录】里选 entity_key，禁止自由发明实体类型；\n"
    "2. link_graph 的 relation 只能用【允许的关系词】；\n"
    "3. 只用【可用工具】里的工具，plan 之外的动作一律不放进来；\n"
    "4. 每条结论尽量带 evidence（原文位置/片段），拿不准就降低 confidence 或调 request_review；\n"
    "5. 输出严格 JSON：{\"steps\": [{\"tool\": ..., \"params\": {...}}, ...], \"reasoning\": \"简要\"}，"
    "不要 Markdown 围栏、不要解释文字。"
)


# ─────────────────────────── 基础工具
def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _rows(sql: str, params: tuple = ()) -> list[dict]:
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute(sql, params)
            cols = [d.name for d in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]


def _exec(sql: str, params: tuple = ()) -> int:
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute(sql, params)
            n = cur.rowcount
        c.commit()
        return n


def _new_id() -> str:
    return "aj-" + hashlib.sha1((os.urandom(16) + str(time.time()).encode())).hexdigest()[:20]


def load_source_content(source_type: str, source_id: str, summary: str = "") -> str:
    """取源内容（复用 process_queue 的口径：会话读 omnihist，其余用 summary）。"""
    if source_type == "conversation":
        db = pathlib.Path(os.path.expanduser("~")) / ".omnihist" / "omnihist.db"
        if db.exists():
            try:
                con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
                try:
                    cur = con.cursor()
                    cur.execute("select role, text from message where conversation_id=? "
                                "order by seq limit 400", (source_id,))
                    parts = [f"{r}: {t}" for r, t in cur.fetchall() if t]
                    if parts:
                        return "\n\n".join(parts)[:60000]
                finally:
                    con.close()
            except Exception:
                pass
    return summary or ""


# ─────────────────────────── 实体目录
def registry_candidates(source_type: str = "", limit: int = 20) -> list[dict]:
    """按 source 分类取候选 entity_key（≤limit 条注入 prompt）。"""
    l1 = {"conversation": "内容", "conv": "内容", "doc": "内容", "cms": "内容"}.get(source_type, "")
    sql = ("select entity_key, name_cn, l1_category, l2_category, relations "
           "from mem.entity_registry where status='active'")
    params: list[Any] = []
    if l1:
        sql += " and l1_category=%s"
        params.append(l1)
    sql += " order by sort_order, entity_key limit %s"
    params.append(max(1, min(int(limit), 30)))
    rows = _rows(sql, tuple(params))
    # 补上提炼类实体（无论 l1）
    extra = _rows(
        "select entity_key, name_cn, l1_category, l2_category, relations "
        "from mem.entity_registry where status='active' and l1_category='知识资产' "
        "order by sort_order limit %s", (max(1, min(int(limit), 30)),))
    seen = {r["entity_key"] for r in rows}
    for e in extra:
        if e["entity_key"] not in seen:
            rows.append(e)
            seen.add(e["entity_key"])
    return rows[:max(1, min(int(limit), 30))]


def entity_key_exists(entity_key: str) -> bool:
    if not entity_key:
        return False
    rows = _rows("select 1 from mem.entity_registry where entity_key=%s and status='active' limit 1",
                 (entity_key,))
    return bool(rows)


def suggest_entity(user_id: str, proposed_key: str, reason: str = "", job_id: str = "") -> dict:
    """未登记实体类型 → 产出「登记建议」人工条目（不擅自扩类型，不阻塞主流程）。"""
    key = (proposed_key or "").strip()
    if not key:
        return {"created": False}
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute(
                """insert into mem.entity_register_suggestion
                     (id,user_id,proposed_key,reason,sample_job_id,state)
                   values (%s,%s,%s,%s,%s,'pending')
                   on conflict (user_id, proposed_key) do nothing
                   returning id""",
                ("ers-" + _sha(key)[:20], user_id, key[:120], (reason or "")[:300], job_id),
            )
            row = cur.fetchone()
        c.commit()
    return {"created": bool(row), "proposed_key": key, "id": row[0] if row else ""}


def allowed_relations() -> set[str]:
    """registry.relations ∩ mem.edge 词表（关系词白名单）。"""
    reg = set()
    for r in _rows("select relations from mem.entity_registry where relations is not null"):
        for item in (r.get("relations") or []):
            # "derives->extract.*" 取箭头前的主关系词
            reg.add(str(item).split("->")[0].strip())
    used = {row["relation"] for row in _rows("select distinct relation from mem.edge")}
    return reg & used


# ─────────────────────────── 入队 / 去重
def plan_hash_for(source_type: str, source_id: str, content: str) -> str:
    return _sha(f"{source_type}|{source_id}|{_sha(content)}|{TOOL_VERSION}")


def enqueue(user_id: str, source_type: str, source_id: str, kind: str,
            content: str, priority: int = 2, title: str = "") -> dict:
    """生成 job；同 (user, source_type, source_id, plan_hash) 去重。返回 {created, id}。"""
    ph = plan_hash_for(source_type, source_id, content)
    sh = _sha(content)
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute(
                """insert into mem.agent_job
                     (id,user_id,source_type,source_id,kind,state,priority,plan_hash,source_hash,source_text)
                   values (%s,%s,%s,%s,%s,'pending',%s,%s,%s,%s)
                   on conflict (user_id,source_type,source_id,plan_hash) do nothing
                   returning id""",
                (_new_id(), user_id, source_type, source_id, kind,
                 max(1, min(int(priority), 5)), ph, sh, (content or "")[:20000]),
            )
            row = cur.fetchone()
        c.commit()
    return {"created": bool(row), "id": row[0] if row else "", "plan_hash": ph}


def enqueue_from_queue_item(item: dict, user_id: str = "") -> dict:
    """queue_item → job。content 取 title+summary（事件驱动入口）。"""
    uid = user_id or item.get("user_id") or DEFAULT_USER
    content = f"{item.get('title') or ''}\n{item.get('summary') or ''}"
    return enqueue(uid, item.get("source_type") or "queue_item",
                   str(item.get("source_id") or item.get("id") or ""), "queue_item",
                   content, priority=int(item.get("priority") or 2),
                   title=item.get("title") or "")


def enqueue_from_doc(user_id: str, doc_id: str, title: str, body: str) -> dict:
    return enqueue(user_id, "doc", doc_id, "doc", f"{title}\n{body}", title=title)


# ─────────────────────────── Planner
def _endpoint():
    return llm_config.get_endpoint() or llm_config.local_strata_endpoint()


def _call_llm_json(system: str, user: str, max_tokens: int, session: str = "") -> tuple[dict, dict]:
    """调模型并解析 JSON；不带 response_format（实测小模型会 502），靠 parse_json_loose。

    返回 (obj, meta)：meta 带 prompt/response/tokens/latency，供业务日志落库。
    供应商级附加体（如 Strata 的 chat_template_kwargs.enable_thinking=false）从
    endpoint.extra['body'] 合并。
    """
    ep = _endpoint()
    if not ep:
        raise RuntimeError("无可用 LLM 端点")
    body = {
        "model": ep.model,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
        "temperature": 0.2,
        "max_tokens": max_tokens,
    }
    extra_body = (ep.extra or {}).get("body")
    if isinstance(extra_body, dict) and extra_body:
        body.update(extra_body)
    headers = {"Content-Type": "application/json"}
    if ep.key:
        headers["Authorization"] = f"Bearer {ep.key}"
    # 便于上游（如 zhishu-local-ai 控制台）按 session 归属并自行计时
    t0 = time.time()
    if session:
        headers["x-session"] = session[:80]
        headers["x-started-at"] = str(t0)
    req = urllib.request.Request(ep.chat_url(), data=json.dumps(body).encode(),
                                 headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            raw = r.read().decode()
        latency = round((time.time() - t0) * 1000, 1)
        payload = json.loads(raw)
    except Exception as e:  # noqa: BLE001
        _log_call({"id": "", "user_id": DEFAULT_USER},
                  {"model": ep.model, "base_url": ep.base, "prompt": user, "system": system,
                   "response": "", "latency_ms": round((time.time() - t0) * 1000, 1),
                   "ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"})
        raise
    text = ((payload.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    obj = llm_config.parse_json_loose(text)
    u = payload.get("usage") or {}
    pd = u.get("prompt_tokens_details") or {}
    cd = u.get("completion_tokens_details") or {}
    meta = {
        "model": ep.model, "base_url": ep.base, "prompt": user, "system": system,
        "response": text, "prompt_tokens": u.get("prompt_tokens"),
        "completion_tokens": u.get("completion_tokens"),
        "cached_tokens": pd.get("cached_tokens"),
        "reasoning_tokens": cd.get("reasoning_tokens"),
        "latency_ms": latency, "ok": bool(obj),
        "error": "" if obj else "模型输出非合法 JSON",
    }
    if not obj:
        raise RuntimeError("模型输出非合法 JSON")
    return obj, meta


def _log_call(job: dict, meta: dict, phase: str = "planner") -> None:
    """业务日志落库（mem.agent_llm_call）；失败不阻塞管线。"""
    try:
        _exec(
            """insert into mem.agent_llm_call
                 (id,job_id,user_id,phase,model,base_url,prompt,response,
                  prompt_tokens,completion_tokens,cached_tokens,reasoning_tokens,
                  latency_ms,ok,error)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            ("alc-" + _sha(f"{job.get('id')}|{time.time()}|{meta.get('prompt','')[:80]}")[:20],
             job.get("id") or "", job.get("user_id") or DEFAULT_USER, phase,
             str(meta.get("model") or "")[:200], str(meta.get("base_url") or "")[:300],
             str(meta.get("prompt") or "")[:20000], str(meta.get("response") or "")[:20000],
             meta.get("prompt_tokens"), meta.get("completion_tokens"),
             meta.get("cached_tokens"), meta.get("reasoning_tokens"),
             meta.get("latency_ms"), bool(meta.get("ok")), str(meta.get("error") or "")[:300]),
        )
    except Exception:
        pass


def build_planner_prompt(item: dict, content: str, candidates: list[dict]) -> str:
    cand_lines = "\n".join(
        f"- {c['entity_key']}（{c.get('name_cn') or ''}，{c.get('l1_category')}/{c.get('l2_category')}，"
        f"关系={','.join(c.get('relations') or []) or '-'}）" for c in candidates
    )
    tool_lines = "\n".join(
        f"- {t['name']}：{t['desc']}；参数 {json.dumps(t['params'], ensure_ascii=False)}"
        for t in TOOL_SPECS
    )
    sample = (content or "")[:4000]
    return (
        f"## 源\n类型={item.get('source_type')} id={item.get('source_id')} "
        f"标题={(item.get('title') or '')[:120]}\n\n"
        f"## 内容样例（截断 4000 字）\n{sample}\n\n"
        f"## 候选实体目录（只能从这里选 entity_key）\n{cand_lines}\n\n"
        f"## 允许的关系词\n{','.join(sorted(allowed_relations()))}\n\n"
        f"## 可用工具\n{tool_lines}\n\n"
        f"## 输出\n严格 JSON：{{\"steps\": [{{\"tool\": ..., \"params\": {{...}}}}], \"reasoning\": \"\"}}"
    )


def clean_steps(obj: dict) -> list[dict]:
    """校验 plan：只留白名单工具 + 参数形状，丢弃其余（plan 之外的动作一律拒绝）。"""
    steps = obj.get("steps") if isinstance(obj, dict) and isinstance(obj.get("steps"), list) else []
    clean = []
    for s in steps:
        if not isinstance(s, dict):
            continue
        tool = str(s.get("tool") or "")
        if tool not in TOOL_WHITELIST:
            continue
        params = s.get("params") if isinstance(s.get("params"), dict) else {}
        clean.append({"tool": tool, "params": params})
    return clean


def plan(item: dict, content: str) -> dict:
    """LLM 自主规划；返回 {steps, reasoning, tokens}，并把这次调用写进业务日志。"""
    candidates = registry_candidates(item.get("source_type") or "")
    prompt = build_planner_prompt(item, content, candidates)
    max_tokens = int(pipeline_config.get("per_job_token_limit") or 8000)
    obj, meta = _call_llm_json(_PLANNER_SYSTEM, prompt, max_tokens,
                               session=f"mem:{item.get('id') or ''}")
    _log_call(item, meta, phase="planner")
    return {"steps": clean_steps(obj), "reasoning": str(obj.get("reasoning") or "")[:500],
            "tokens": (len(prompt) + len(json.dumps(obj, ensure_ascii=False))) // 4}


# ─────────────────────────── Executor
class StepRejected(Exception):
    pass


def _tool_write_extract(job: dict, content: str, p: dict) -> dict:
    ek = str(p.get("entity_key") or "").strip()
    if not entity_key_exists(ek):
        sug = suggest_entity(job["user_id"], ek, f"planner 提议未登记实体类型（job={job['id']}）", job["id"])
        raise StepRejected(f"未登记 entity_key: {ek}（已产生登记建议 created={sug.get('created')}）")
    kind = str(p.get("kind") or "fact")
    if kind not in ("fact", "decision", "summary"):
        kind = "fact"
    eid = "ex-" + _sha(f"{job['id']}|{kind}|{p.get('body')}|{time.time()}")[:20]
    conf = p.get("confidence")
    try:
        conf = float(conf)
    except (TypeError, ValueError):
        conf = None
    coverage = json.dumps({"entity_key": ek, "job_id": job["id"]}, ensure_ascii=False)
    _exec(
        """insert into mem.extract
             (id,user_id,source_item_id,kind,title,body,confidence,coverage,state)
           values (%s,%s,%s,%s,%s,%s,%s,%s,'extracted')""",
        (eid, job["user_id"], f"{job['source_type']}:{job['source_id']}", kind,
         str(p.get("title") or "")[:300], str(p.get("body") or "")[:4000], conf, coverage),
    )
    return {"entity_key": ek, "extract_id": eid, "confidence": conf}


def _tool_link_graph(job: dict, content: str, p: dict) -> dict:
    ek = str(p.get("entity_key") or "").strip()
    if not entity_key_exists(ek):
        sug = suggest_entity(job["user_id"], ek, f"planner 提议未登记实体类型（job={job['id']}）", job["id"])
        raise StepRejected(f"未登记 entity_key: {ek}（已产生登记建议 created={sug.get('created')}）")
    rel = str(p.get("relation") or "").strip()
    if rel not in allowed_relations():
        raise StepRejected(f"关系词不在白名单: {rel}")
    src, dst = str(p.get("src") or "").strip(), str(p.get("dst") or "").strip()
    if not src or not dst:
        raise StepRejected("link_graph 缺 src/dst")
    for nid, ref in ((src, dst), (dst, src)):
        _exec(
            """insert into mem.graph_node (id,kind,title,ref_type,ref_id,scope,visibility,owner_user_id)
               values (%s,%s,%s,%s,%s,'public','public',%s)
               on conflict (id) do update set title=excluded.title, updated_at=now()""",
            (nid, ek, nid[:200], "extract", nid, job["user_id"]),
        )
    _exec(
        """insert into mem.edge (src,dst,relation,weight,user_id)
           values (%s,%s,%s,1,%s)
           on conflict (src,dst,relation) do update set updated_at=now()""",
        (src, dst, rel, job["user_id"]),
    )
    return {"entity_key": ek, "src": src, "dst": dst, "relation": rel}


def _tool_obs_act(job: dict, content: str, p: dict) -> dict:
    ek = str(p.get("entity_key") or "").strip()
    if not entity_key_exists(ek):
        sug = suggest_entity(job["user_id"], ek, f"planner 提议未登记实体类型（job={job['id']}）", job["id"])
        raise StepRejected(f"未登记 entity_key: {ek}（已产生登记建议 created={sug.get('created')}）")
    action = str(p.get("action") or "create")
    statement = str(p.get("statement") or "")[:200]
    if not statement:
        raise StepRejected("obs_act 缺 statement")
    obs_id = f"{job['source_type']}:{job['source_id']}"
    evidence = [
        {"source": str(e.get("source") or job["source_type"])[:200],
         "anchor": str(e.get("anchor") or "")[:200],
         "note": str(e.get("note") or "")[:300],
         "ts": _now(), "entity_key": ek}
        for e in (p.get("evidence") or []) if isinstance(e, dict)
    ]
    if action == "relocate":
        res = {"ok": observation.relocate(str(p.get("from") or obs_id), str(p.get("to") or obs_id),
                                          job["user_id"], str(p.get("status") or "active"),
                                          str(p.get("reason") or ""))}
    else:
        res = observation.decide(statement, str(p.get("kind") or "event"), job["user_id"],
                                 obs_id, evidence=evidence or None,
                                 supersedes=str(p.get("supersedes") or ""),
                                 force_new=bool(p.get("force_new")),
                                 note=f"agent_job {job['id']} entity_key={ek}")
    return {"entity_key": ek, "obs_action": res.get("action"), "obs_id": obs_id}


def _tool_verify_citation(job: dict, content: str, p: dict) -> dict:
    quote = str(p.get("quote") or "")
    if not quote:
        raise StepRejected("verify_citation 缺 quote")
    digest = _sha(quote)
    expect = str(p.get("sha256") or "").lower()
    in_source = quote in (content or "")
    ok = in_source and (not expect or expect == digest)
    return {"ok": ok, "sha256": digest, "in_source": in_source}


def execute_plan(job: dict, content: str, plan: dict) -> dict:
    """执行 plan 里的白名单工具，返回 {evidence[], min_confidence, review, tokens}。"""
    evidence: list[dict] = []
    confs: list[float] = []
    review_reasons: list[str] = []
    handlers = {
        "read_source": lambda j, c, p: {"read": len(c)},
        "write_extract": _tool_write_extract,
        "link_graph": _tool_link_graph,
        "obs_act": _tool_obs_act,
        "verify_citation": _tool_verify_citation,
        "request_review": lambda j, c, p: (review_reasons.append(str(p.get("reason") or "request_review")),
                                           {"review": str(p.get("reason") or "")})[1],
    }
    for step in plan.get("steps") or []:
        tool = step.get("tool")
        params = step.get("params") or {}
        if tool not in TOOL_WHITELIST:
            evidence.append({"tool": tool, "rejected": "not_in_whitelist", "ts": _now()})
            continue
        try:
            out = handlers[tool](job, content, params)
            evidence.append({"tool": tool, "ok": True, "detail": out, "ts": _now()})
            if tool == "write_extract":
                c = out.get("confidence")
                if isinstance(c, (int, float)):
                    confs.append(float(c))
            if tool == "verify_citation" and not out.get("ok"):
                review_reasons.append("引用核验失败")
        except StepRejected as e:
            evidence.append({"tool": tool, "rejected": str(e), "ts": _now()})
            review_reasons.append(str(e))
        except Exception as e:  # noqa: BLE001
            evidence.append({"tool": tool, "error": f"{type(e).__name__}: {str(e)[:150]}", "ts": _now()})
            review_reasons.append(f"{tool} 执行异常")
    tokens = plan.get("tokens") or 0
    min_conf = min(confs) if confs else None
    return {"evidence": evidence, "min_confidence": min_conf,
            "review": bool(review_reasons), "review_reasons": review_reasons,
            "tokens": tokens}


# ─────────────────────────── Guard + 状态机
def daily_tokens(user_id: str) -> int:
    rows = _rows(
        "select coalesce(sum(tokens),0) as t from mem.agent_job "
        "where user_id=%s and created_at::date = now()::date", (user_id,))
    return int(rows[0]["t"] or 0) if rows else 0


def set_state(job_id: str, state: str, **kw) -> None:
    sets = ["state=%s", "updated_at=now()"]
    vals: list[Any] = [state]
    for k, v in kw.items():
        sets.append(f"{k}=%s")
        vals.append(v)
    vals.append(job_id)
    _exec(f"update mem.agent_job set {','.join(sets)} where id=%s", tuple(vals))


def claim_jobs(user_id: str = "", limit: int = 5) -> list[dict]:
    """两阶段认领：先查 pending，再条件 update 独占。"""
    uid = user_id or DEFAULT_USER
    budget = int(pipeline_config.get("daily_token_budget") or 0)
    ids = [r["id"] for r in _rows(
        "select id from mem.agent_job where user_id=%s and state='pending' "
        "order by priority asc, created_at asc limit %s", (uid, max(1, min(limit, 50))))]
    out = []
    for jid in ids:
        if budget and daily_tokens(uid) >= budget:
            _exec("update mem.agent_job set fail_code='budget_exceeded', updated_at=now() "
                  "where id=%s and state='pending'", (jid,))
            continue
        n = _exec("update mem.agent_job set state='running', claimed_at=now(), started_at=now(), "
                  "attempts=attempts+1, updated_at=now() where id=%s and state='pending'", (jid,))
        if n:
            out.append(jid)
    if out:
        return _rows("select * from mem.agent_job where id = any(%s)", (out,))
    return []


def run_job(job_id: str, dry_run: bool = False, plan_obj: dict | None = None) -> dict:
    """跑一个 job：planner → executor → guard。plan_obj 传入时跳过 planner（测试用）。"""
    rows = _rows("select * from mem.agent_job where id=%s", (job_id,))
    if not rows:
        return {"ok": False, "error": "job 不存在"}
    job = rows[0]
    if job["state"] not in ("pending", "running"):
        return {"ok": False, "error": f"state={job['state']} 不可运行"}
    # 优先用入队时的源快照；缺失（旧 job）再回读源系统。
    content = (job.get("source_text") or "") or load_source_content(
        job["source_type"], job["source_id"], "")
    max_attempts = int(pipeline_config.get("max_attempts") or 2)
    try:
        if dry_run:
            plan_obj = {"steps": [], "reasoning": "dry-run", "tokens": 0}
            exe = {"evidence": [], "min_confidence": None, "review": False,
                   "review_reasons": [], "tokens": 0}
        else:
            if plan_obj is None:
                plan_obj = plan(job, content)
            exe = execute_plan(job, content, plan_obj)
        # guard：置信度
        thr = float(pipeline_config.get("review_threshold") or 0.6)
        mc = exe.get("min_confidence")
        review = exe.get("review") or (mc is not None and mc < thr)
        tokens = int(job.get("tokens") or 0) + int(exe.get("tokens") or 0)
        # plan_hash 保持入队时的内容哈希（去重键），不随 plan 变化，否则会破坏幂等。
        evidence = list(job.get("evidence") or []) + list(exe.get("evidence") or [])
        if review:
            set_state(job_id, "review", plan=json.dumps(plan_obj, ensure_ascii=False),
                      confidence=mc, tokens=tokens,
                      evidence=json.dumps(evidence, ensure_ascii=False),
                      fail_code="low_confidence" if (mc is not None and mc < thr) else "manual_review",
                      fail_msg="; ".join(exe.get("review_reasons") or [])[:300])
            return {"ok": True, "state": "review", "reason": "低置信/需复核"}
        set_state(job_id, "done", plan=json.dumps(plan_obj, ensure_ascii=False),
                  confidence=mc, tokens=tokens,
                  evidence=json.dumps(evidence, ensure_ascii=False),
                  finished_at=datetime.now(timezone.utc))
        return {"ok": True, "state": "done"}
    except Exception as e:  # noqa: BLE001
        attempts = int(job.get("attempts") or 0) + 1
        if attempts >= max_attempts:
            set_state(job_id, "failed", fail_code="attempts_exceeded",
                      fail_msg=f"{type(e).__name__}: {str(e)[:200]}")
            return {"ok": False, "state": "failed", "error": str(e)[:200]}
        set_state(job_id, "pending", fail_code="retry_pending",
                  fail_msg=f"{type(e).__name__}: {str(e)[:200]}")
        return {"ok": False, "state": "pending", "error": str(e)[:200]}


def stats(user_id: str = "") -> dict:
    uid = user_id or DEFAULT_USER
    rows = _rows("select state,count(*) as c from mem.agent_job where user_id=%s group by 1", (uid,))
    return {r["state"]: int(r["c"]) for r in rows}
