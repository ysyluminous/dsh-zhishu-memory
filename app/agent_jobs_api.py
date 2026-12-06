"""智能体工作队列 API（A3，父卡 t-20261205-56f0cd / 子卡 t-20261205-ba5dd2）。

给面板「智能体工作队列」页提供：四态列表 + 统计 + 重试/跳过/接管三项运营动作。
所有动作写 mem.collab_event(type='note', task_id='agent-jobs') 审计，可查可追。

路由：/console/api/agent/jobs|stats|retry|skip|takeover（ConsoleAuthMiddleware 统一鉴权）。
"""
from __future__ import annotations

import json
from typing import Any

from starlette.requests import Request

from .json_out import SafeJSONResponse as JSONResponse
from .config import DEFAULT_USER
from .console import _rows
from .task_board import _exec

VALID_STATES = ("pending", "running", "review", "done", "failed", "")


def _audit(action: str, job_id: str, user_id: str, extra: dict | None = None) -> None:
    try:
        _exec(
            """insert into mem.collab_event (user_id,type,from_ai,task_id,payload)
               values (%s,'note','agent-jobs','agent-jobs',%s)""",
            (user_id, json.dumps({"action": action, "job_id": job_id, **(extra or {})},
                                ensure_ascii=False)),
        )
    except Exception:
        pass


def list_jobs(user_id: str = "", state: str = "", limit: int = 100) -> dict:
    uid = user_id or DEFAULT_USER
    sql = ("select id,user_id,source_type,source_id,kind,state,priority,confidence,"
           "tokens,cost,attempts,fail_code,fail_msg,plan,evidence,created_at,updated_at "
           "from mem.agent_job where user_id=%s")
    params: list[Any] = [uid]
    if state in VALID_STATES and state:
        sql += " and state=%s"
        params.append(state)
    sql += " order by created_at desc limit %s"
    params.append(max(1, min(int(limit), 300)))
    rows = _rows(sql, tuple(params))
    for r in rows:
        plan = r.get("plan") or {}
        ev = r.get("evidence") or []
        r["plan_steps"] = len(plan.get("steps") or []) if isinstance(plan, dict) else 0
        r["evidence_count"] = len(ev) if isinstance(ev, list) else 0
        r["plan"] = None      # 列表不带全文，减带宽
        r["evidence"] = None
    return {"ok": True, "jobs": rows}


def job_detail(job_id: str, user_id: str = "") -> dict:
    uid = user_id or DEFAULT_USER
    rows = _rows("select * from mem.agent_job where id=%s and user_id=%s", (job_id, uid))
    if not rows:
        return {"ok": False, "error": "job 不存在"}
    return {"ok": True, "job": rows[0]}


def stats(user_id: str = "") -> dict:
    uid = user_id or DEFAULT_USER
    by_state = {r["state"]: int(r["c"]) for r in _rows(
        "select state,count(*) as c from mem.agent_job where user_id=%s group by 1", (uid,))}
    today = "now()::date"
    fact = _rows(f"select count(*) as c from mem.extract where user_id=%s and kind='fact' "
                 f"and created_at::date = {today}", (uid,))[0]["c"]
    link = _rows(f"select count(*) as c from mem.edge where user_id=%s and updated_at::date = {today}",
                 (uid,))[0]["c"]
    obs = _rows(f"select count(*) as c from mem.agent_job where user_id=%s and updated_at::date = {today} "
                f"and state in ('done','review')", (uid,))[0]["c"]
    tokens = _rows(f"select coalesce(sum(tokens),0) as t from mem.agent_job where user_id=%s "
                   f"and created_at::date = {today}", (uid,))[0]["t"]
    total = sum(by_state.values())
    reviewed = by_state.get("review", 0)
    return {
        "ok": True,
        "by_state": by_state,
        "total": total,
        "review_rate": round(reviewed / total, 4) if total else 0.0,
        "today": {"fact": int(fact or 0), "link": int(link or 0), "obs_job": int(obs or 0),
                  "tokens": int(tokens or 0)},
        "defs": {
            "fact": "当日新增 mem.extract(kind=fact)",
            "link": "当日新增/更新 mem.edge",
            "obs_job": "当日完成/复核的 job 数（观察写在 job.evidence 与 observations.jsonl）",
            "review_rate": "review / 全部 job",
            "tokens": "当日 job token 合计",
        },
    }


def _act(job_id: str, user_id: str, action: str, **sets) -> dict:
    uid = user_id or DEFAULT_USER
    rows = _rows("select id,state from mem.agent_job where id=%s and user_id=%s", (job_id, uid))
    if not rows:
        return {"ok": False, "error": "job 不存在"}
    if rows[0]["state"] in ("done",):
        return {"ok": False, "error": "已 done 的 job 不可操作"}
    set_sql = ", ".join(f"{k}=%s" for k in sets) + ", updated_at=now()"
    vals = list(sets.values()) + [job_id, uid]
    _exec(f"update mem.agent_job set {set_sql} where id=%s and user_id=%s", tuple(vals))
    _audit(action, job_id, uid, {"from_state": rows[0]["state"]})
    return {"ok": True, "id": job_id, "action": action}


def retry(job_id: str, user_id: str = "") -> dict:
    return _act(job_id, user_id, "retry", state="pending", attempts=0,
                fail_code="", fail_msg="", finished_at=None)


def skip(job_id: str, user_id: str = "") -> dict:
    return _act(job_id, user_id, "skip", state="failed", fail_code="skipped",
                fail_msg="人工跳过")


def takeover(job_id: str, user_id: str = "") -> dict:
    return _act(job_id, user_id, "takeover", state="review", fail_code="takeover",
                fail_msg="转人工接管")


def list_calls(user_id: str = "", job_id: str = "", limit: int = 100) -> dict:
    uid = user_id or DEFAULT_USER
    sql = ("select id,job_id,phase,at,model,base_url,left(prompt,300) as prompt_head,"
           "left(response,300) as response_head,prompt_tokens,completion_tokens,cached_tokens,"
           "reasoning_tokens,latency_ms,ok,error from mem.agent_llm_call where user_id=%s")
    params: list[Any] = [uid]
    if job_id:
        sql += " and job_id=%s"
        params.append(job_id)
    sql += " order by at desc limit %s"
    params.append(max(1, min(int(limit), 300)))
    return {"ok": True, "calls": _rows(sql, tuple(params))}


def call_detail(call_id: str, user_id: str = "") -> dict:
    uid = user_id or DEFAULT_USER
    rows = _rows("select * from mem.agent_llm_call where id=%s and user_id=%s", (call_id, uid))
    if not rows:
        return {"ok": False, "error": "记录不存在"}
    return {"ok": True, "call": rows[0]}


def call_stats(user_id: str = "") -> dict:
    uid = user_id or DEFAULT_USER
    row = _rows(
        "select count(*) as n, coalesce(avg(latency_ms),0) as avg_ms, "
        "coalesce(sum(prompt_tokens),0) as tin, coalesce(sum(completion_tokens),0) as tout, "
        "coalesce(sum(cached_tokens),0) as cached, "
        "coalesce(count(*) filter (where ok),0) as okn "
        "from mem.agent_llm_call where user_id=%s", (uid,))[0]
    n = int(row["n"] or 0)
    by_model = _rows(
        "select model, count(*) as n, round(avg(latency_ms)::numeric,1) as avg_ms "
        "from mem.agent_llm_call where user_id=%s group by 1 order by 2 desc", (uid,))
    return {
        "ok": True, "total": n, "ok_rate": round(int(row["okn"]) / n, 4) if n else 0.0,
        "avg_latency_ms": round(float(row["avg_ms"] or 0), 1),
        "tokens_in": int(row["tin"] or 0), "tokens_out": int(row["tout"] or 0),
        "cached_tokens": int(row["cached"] or 0), "by_model": by_model,
        "defs": {
            "ok_rate": "ok / 全部调用",
            "avg_latency_ms": "平均响应耗时（含首 token 前）",
            "cached_tokens": "命中缓存的 token 合计（省 input 成本）",
        },
    }


def register_agent_jobs(mcp) -> None:  # noqa: ANN001
    def _uid(request: Request) -> str:
        return str(getattr(request.state, "user", None) or request.query_params.get("user") or DEFAULT_USER)

    async def jobs(request: Request) -> JSONResponse:
        st = (request.query_params.get("state") or "").strip()
        try:
            lim = int(request.query_params.get("limit", "100"))
        except ValueError:
            lim = 100
        return JSONResponse(list_jobs(_uid(request), st, lim))

    async def detail(request: Request) -> JSONResponse:
        return JSONResponse(job_detail(request.query_params.get("id") or "", _uid(request)))

    async def stats_view(request: Request) -> JSONResponse:
        return JSONResponse(stats(_uid(request)))

    async def _post(action_fn):
        async def _h(request: Request) -> JSONResponse:
            body = await request.json()
            return JSONResponse(action_fn(str(body.get("id") or ""), _uid(request)))
        return _h

    mcp.custom_route("/console/api/agent/jobs", methods=["GET"])(jobs)
    mcp.custom_route("/console/api/agent/job", methods=["GET"])(detail)
    mcp.custom_route("/console/api/agent/stats", methods=["GET"])(stats_view)
    mcp.custom_route("/console/api/agent/job/retry", methods=["POST"])(_post(retry))
    mcp.custom_route("/console/api/agent/job/skip", methods=["POST"])(_post(skip))
    mcp.custom_route("/console/api/agent/job/takeover", methods=["POST"])(_post(takeover))

    async def calls(request: Request) -> JSONResponse:
        jid = (request.query_params.get("job_id") or "").strip()
        try:
            lim = int(request.query_params.get("limit", "100"))
        except ValueError:
            lim = 100
        return JSONResponse(list_calls(_uid(request), jid, lim))

    async def call(request: Request) -> JSONResponse:
        return JSONResponse(call_detail(request.query_params.get("id") or "", _uid(request)))

    async def callstats(request: Request) -> JSONResponse:
        return JSONResponse(call_stats(_uid(request)))

    mcp.custom_route("/console/api/agent/calls", methods=["GET"])(calls)
    mcp.custom_route("/console/api/agent/call", methods=["GET"])(call)
    mcp.custom_route("/console/api/agent/callstats", methods=["GET"])(callstats)
