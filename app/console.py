"""只读控制台：会话 / 上下文 / 门控日志 / 记忆与题库。

设计约束（2026-11-17 用户定）：
- 控制台是**服务自带的独立 HTML 页面**，不嵌 DSH；同源挂在服务端口（41016）。
- 第一版**只读**：本模块只有 SELECT，没有任何写库语句。改的能力要连带审核流，放第二轮。
- 页头 env 直接取 config.SERVICE_ENV，与 /health 同一个来源，不另存一份配置。

「上下文」视图的数据现实（必须先说清楚，否则页面会撒谎）：
- 能读到：每次注入命中了哪几条、注入字符数、检索耗时（mem.gate_log，2394 行）。
- 读不到：上下文 token 占用、占比、压缩前后大小——这些在 mem.ctx_trace，而它在线上
  至今 **0 行**，采集端（DSH 插件的余量/压缩观测）还没实现。
- 所以页面里 token 只有「注入量估算（字符 ÷ 1.7）」，占比的分母由人工填一个上下文上限，
  压缩一律显示「未采集」。不拿估算值冒充实测值。
"""
from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

from starlette.requests import Request
from starlette.responses import HTMLResponse

# 统一序列化出口：Decimal / datetime 等数据库原样值不再让响应 500（app/json_out.py）。
from .json_out import SafeJSONResponse as JSONResponse

from .config import DB_LABEL, DEFAULT_USER, MEM_DSN, REQUIRE_KEY, SERVICE_ENV
from .mcp_audit import audit_info, load_events
from .service import _conn
from . import compat
from . import compat_rules
from . import compat_coverage as coverage_mod
from . import doc_version as _doc_version

_HERE = Path(__file__).parent
_HTML_CACHE: str | None = None

# 同一份本地时间口径，所有查询共用；跨库比对时也按这个时区，别用默认 UTC 渲染。
_TZ = "Asia/Shanghai"
_TS = "to_char({col} at time zone 'Asia/Shanghai','MM-DD HH24:MI:SS')"


def _html() -> str:
    global _HTML_CACHE
    if _HTML_CACHE is None:
        _HTML_CACHE = (_HERE / "console.html").read_text(encoding="utf-8")
    return _HTML_CACHE


def _rows(sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(sql, params)
            cols = [d.name for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]


def _one(sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    got = _rows(sql, params)
    return got[0] if got else None


# 管理面（面向人）的参数辅助函数：非法值静默取默认，**不**回 400。
# 2026-11-30 定：页面弹 400 只是让用户看一行英文错误，收益为零；
# 但保留默认也要留痕——非法值被忽略时记一行 warn（参数名 + 收到值）。
_log = logging.getLogger("dsh-zhishu-memory.console")


def _limit(request: Request, default: int = 50, cap: int = 200) -> int:
    raw = request.query_params.get("limit")
    if raw is None or raw == "":
        return max(1, min(default, cap))
    try:
        return max(1, min(int(raw), cap))
    except (TypeError, ValueError):
        _log.warning("console 参数非法已忽略：limit=%r，用默认 %d", raw, default)
        return default


def _offset(request: Request) -> int:
    raw = request.query_params.get("offset")
    if raw is None or raw == "":
        return 0
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        _log.warning("console 参数非法已忽略：offset=%r，用默认 0", raw)
        return 0


def _like(request: Request) -> str:
    return f"%{(request.query_params.get('q') or '').strip()}%"


def _count(sql: str, params: tuple[Any, ...] = ()) -> int:
    row = _one(sql, params)
    return int(next(iter(row.values()))) if row else 0


# ── 概览 ────────────────────────────────────────────────────────────────────
def overview(_: Request) -> JSONResponse:
    row = _one(
        f"""
        select
          (select count(*) from mem.conv) as convs,
          (select count(*) from mem.conv where id like %s) as dsh_convs,
          (select count(*) from mem.conv_message_all) as messages,
          (select count(*) from mem.gate_log) as gates,
          (select count(*) from mem.ctx_trace) as ctx_traces,
          (select count(*) from mem.doc) as docs,
          (select count(*) from mem.quiz_bank) as quiz,
          (select {_TS.format(col='max(created_at)')} from mem.conv_message_all) as last_msg,
          (select {_TS.format(col='max(created_at)')} from mem.gate_log) as last_gate,
          (select count(*) from mem.idea) as ideas,
          (select count(*) from mem.todo) as todos
        """,
        ("dsh:%",),
    ) or {}

    # 架构大盘（t-20261202-a399d2）：七层架构节点，计数直查真实表
    arch_row = _one(
        """
        select
          (select count(*) from mem.conv) as ingest_convs,
          (select count(*) from mem.conv_message_all) as ingest_msgs,
          (select count(*) from mem.extract) as extract_rows,
          (select count(*) from mem.doc) as store_docs,
          (select count(*) from mem.doc_version) as store_versions,
          (select count(*) from mem.edge) as store_edges,
          (select count(*) from mem.quiz_bank) as quiz_bank,
          (select count(*) from mem.quiz_daily) as quiz_daily,
          (select count(*) from mem.ask) as ask_rows,
          (select count(*) from mem.collab_task) as collab_tasks,
          (select count(*) from mem.gate_log) as gate_rows,
          (select count(*) from mem.task_run_log) as run_logs,
          (select count(*) from mem.test_report) as test_reports,
          (select count(*) from mem.lifecycle) as lifecycle_rows,
          (select count(*) from mem.tombstone) as tombstone_rows,
          (select count(*) from mem.conv_message) as hot_msgs,
          (select count(*) from back.conv_message) as cold_msgs
        """
    ) or {}

    architecture = [
        {"key": "ingest", "name": "摄入·聊天采集", "layer": 1,
         "count": arch_row.get("ingest_msgs", 0),
         "status": "on", "route": "/convs",
         "hint": "conv 3543 / conv_message_all 234432（sync_sessions 采集）"},
        {"key": "extract", "name": "提炼·reflect", "layer": 2,
         "count": arch_row.get("extract_rows", 0),
         "status": "partial", "route": "/docs",
         "hint": "extract 表 1 行；30min 定时提炼未落地（无 reflect 定时任务）"},
        {"key": "store", "name": "记忆存储", "layer": 3,
         "count": arch_row.get("store_docs", 0),
         "status": "on", "route": "/docs",
         "hint": "doc 5139 / doc_version 327 / edge 4329"},
        {"key": "vector", "name": "向量化·bge-small", "layer": 4,
         "count": 0,
         "status": "off", "route": "",
         "hint": "无 vector 表/代码（方案 pending，t-20261202-602c16）"},
        {"key": "recall", "name": "检索·recall", "layer": 5,
         "count": arch_row.get("store_edges", 0),
         "status": "on", "route": "/search",
         "hint": "search/related/conv_search 已实现（trgm+二元组+重要度+新鲜度）"},
        {"key": "quiz", "name": "考卷·闭环", "layer": 6,
         "count": arch_row.get("quiz_bank", 0),
         "status": "partial", "route": "/quiz",
         "hint": "quiz_bank 20 / quiz_daily 0（考卷日跑未落地）"},
        {"key": "archive", "name": "归档·14天冷存", "layer": 7,
         "count": arch_row.get("cold_msgs", 0),
         "status": "on", "route": "/archive",
         "hint": "hot %s / cold %s（archive_conv_message 原子搬迁）"
                 % (arch_row.get("hot_msgs", 0), arch_row.get("cold_msgs", 0))},
    ]

    return JSONResponse({"ok": True, "env": SERVICE_ENV, "db": DB_LABEL,
                         "data": row, "architecture": architecture})


# ── 视图一：会话 ─────────────────────────────────────────────────────────────
def convs(request: Request) -> JSONResponse:
    # group=1：按 source 聚合（t-20261202-2b36ec AI 台会话总览用）。
    # 只读 mem.conv 既有数据做聚合，不新造采集链路；last_at 同时给展示串与 epoch（前端算状态/停摆）。
    if (request.query_params.get("group") or "").strip() in ("1", "true"):
        rows = _rows(
            f"""
            select source, count(*) as count,
                   {_TS.format(col='max(updated_at)')} as last_at,
                   extract(epoch from max(updated_at)) as last_epoch,
                   (array_remove(array_agg(model order by updated_at desc nulls last), null))[1] as model
            from mem.conv
            group by source
            order by max(updated_at) desc nulls last
            """,
        )
        return JSONResponse({"ok": True, "total": len(rows), "rows": rows})
    like = _like(request)
    # source 过滤（t-20261202-2b36ec 会话明细按工具筛）。
    src = (request.query_params.get("source") or "").strip()
    conds = ["(id like %s or coalesce(title,'') like %s)"]
    params: list = [like, like]
    if src:
        conds.append("source = %s")
        params.append(src)
    where = " and ".join(conds)
    total = _count(f"select count(*) as n from mem.conv where {where}", tuple(params))
    rows = _rows(
        f"""
        select id, source, title, message_count, model,
               {_TS.format(col='updated_at')} as updated_at,
               extract(epoch from updated_at) as updated_epoch
        from mem.conv
        where {where}
        order by updated_at desc
        limit %s offset %s
        """,
        (*params, _limit(request), _offset(request)),
    )
    return JSONResponse({"ok": True, "total": total, "rows": rows})


def conv_detail(request: Request) -> JSONResponse:
    cid = (request.query_params.get("id") or "").strip()
    if not cid:
        return JSONResponse({"ok": False, "error": "id required"}, status_code=400)
    conv = _one(
        f"""
        select id, source, external_id, title, project, cwd, model,
               message_count, {_TS.format(col='created_at')} as created_at,
               {_TS.format(col='updated_at')} as updated_at
        from mem.conv where id = %s
        """,
        (cid,),
    )
    if not conv:
        return JSONResponse({"ok": False, "error": "not found"}, status_code=404)
    # 最近 60 条，正文截断到 4000 字：控制台是看结构，不是看全文。
    msgs = _rows(
        f"""
        select seq, role, kind, {_TS.format(col='created_at')} as created_at,
               left(text, 4000) as text, (length(text) > 4000) as truncated
        from mem.conv_message_all
        where conversation_id = %s
        order by seq desc
        limit 60
        """,
        (cid,),
    )
    # 这个会话被门控检索过几次：直接串到「上下文」视图，少点一次。
    gates = _rows(
        f"""
        select id, {_TS.format(col='created_at')} as created_at, source, bot,
               count, injected_chars, latency_ms, ok, left(query, 120) as q
        from mem.gate_log
        where conversation_id = %s
        order by id desc limit 100
        """,
        (cid,),
    )
    return JSONResponse({"ok": True, "conv": conv, "messages": msgs, "gates": gates})


# ── 视图二：上下文（核心） ────────────────────────────────────────────────────
def ctx_list(request: Request) -> JSONResponse:
    cid = (request.query_params.get("conversation_id") or "").strip()
    like = f"%{cid}%" if cid else "%"
    params = (like,)
    total = _count("select count(*) as n from mem.gate_log where conversation_id like %s", params)
    rows = _rows(
        f"""
        select g.id, {_TS.format(col='g.created_at')} as created_at,
               g.conversation_id, g.source, g.bot, g.count,
               g.injected_chars, g.latency_ms, g.ok,
               left(g.query, 140) as q
        from mem.gate_log g
        where g.conversation_id like %s
        order by g.id desc
        limit %s offset %s
        """,
        (*params, _limit(request), _offset(request)),
    )
    return JSONResponse({"ok": True, "total": total, "rows": rows})


def _resolve_hits(hit_ids: list[str], scores: list[float]) -> list[dict[str, Any]]:
    """把 hit_ids 翻成人能读的标题：doc / conv / entity 三张表各查一次，批量 IN。"""
    if not hit_ids:
        return []
    meta: dict[str, dict[str, Any]] = {}
    docs = _rows(
        "select path, kind, title from mem.doc where path = any(%s)",
        (hit_ids,),
    )
    for r in docs:
        meta[r["path"]] = {"type": "doc", "kind": r["kind"], "title": r["title"] or r["path"]}
    convs_ = _rows(
        "select id, title, message_count from mem.conv where id = any(%s)",
        (hit_ids,),
    )
    for r in convs_:
        meta[r["id"]] = {"type": "conv", "kind": "conversation",
                         "title": r["title"] or r["id"], "message_count": r["message_count"]}
    ents = _rows("select id, kind, name from mem.entity where id = any(%s)", (hit_ids,))
    for r in ents:
        meta[r["id"]] = {"type": "entity", "kind": r["kind"], "title": r["name"] or r["id"]}
    out = []
    for i, hid in enumerate(hit_ids):
        m = meta.get(hid) or {"type": "unknown", "kind": "", "title": "（表中未命中：可能已删或来自公共库）"}
        out.append({
            "n": i + 1,
            "id": hid,
            "score": scores[i] if i < len(scores) else None,
            **m,
        })
    return out


def ctx_detail(request: Request) -> JSONResponse:
    try:
        gid = int(request.query_params.get("id") or 0)
    except ValueError:
        return JSONResponse({"ok": False, "error": "bad id"}, status_code=400)
    gate = _one(
        f"""
        select id, {_TS.format(col='created_at')} as created_at, user_id, source, bot,
               conversation_id, turn, query, hit_ids, hit_scores, count,
               injected_chars, latency_ms, ok, error
        from mem.gate_log where id = %s
        """,
        (gid,),
    )
    if not gate:
        return JSONResponse({"ok": False, "error": "not found"}, status_code=404)
    hits = _resolve_hits(list(gate.get("hit_ids") or []), list(gate.get("hit_scores") or []))
    # ctx_trace 目前 0 行；有数据时这里会返回，页面自动从「未采集」变成实测值。
    traces = _rows(
        f"""
        select id, {_TS.format(col='created_at')} as created_at, session_id, turn, step,
               model, kind, injected_tokens, history_tokens, system_tokens,
               ctx_tokens, ctx_limit, ctx_pct, prompt_tokens, completion_tokens,
               cache_read_tokens, cache_pct, compaction, latency_ms, ok, error
        from mem.ctx_trace
        where session_id = %s
        order by id desc limit 5
        """,
        (gate.get("conversation_id") or "",),
    ) if gate.get("conversation_id") else []
    # 这一轮前后的对话：按注入时刻在 conv_message 里取最近的 3 条。
    around: list[dict[str, Any]] = []
    if gate.get("conversation_id"):
        around = _rows(
            f"""
            select seq, role, kind, {_TS.format(col='created_at')} as created_at,
                   left(text, 600) as text
            from mem.conv_message_all
            where conversation_id = %s
              and created_at <= (select created_at from mem.gate_log where id = %s) + interval '2 minutes'
            order by seq desc limit 6
            """,
            (gate["conversation_id"], gid),
        )
        around.reverse()
    chars = int(gate.get("injected_chars") or 0)
    return JSONResponse({
        "ok": True,
        "gate": gate,
        "hits": hits,
        # 估算口径写在字段名里，别让人误当实测
        "injected_tokens_est": round(chars / 1.7) if chars else 0,
        "tokens_est_rule": "round(injected_chars / 1.7)，中文约 1.7 字符/token；仅估算，非实测",
        "ctx_traces": traces,
        "ctx_trace_rows_in_db": _count("select count(*) as n from mem.ctx_trace"),
        "around": around,
    })


# ── 视图三：门控日志 ─────────────────────────────────────────────────────────
def gate_log(request: Request) -> JSONResponse:
    source = (request.query_params.get("source") or "").strip()
    ok = (request.query_params.get("ok") or "").strip()
    params: list[Any] = []
    where = ["true"]
    if source:
        where.append("source = %s")
        params.append(source)
    if ok in ("t", "f", "true", "false"):
        where.append("ok = %s")
        params.append(ok in ("t", "true"))
    clause = " and ".join(where)
    total = _count(f"select count(*) as n from mem.gate_log where {clause}", tuple(params))
    rows = _rows(
        f"""
        select id, {_TS.format(col='created_at')} as created_at, conversation_id,
               source, bot, turn, count, injected_chars, latency_ms, ok, error,
               left(query, 300) as q, hit_ids
        from mem.gate_log
        where {clause}
        order by id desc
        limit %s offset %s
        """,
        (*params, _limit(request), _offset(request)),
    )
    sources = _rows("select source, count(*) as n from mem.gate_log group by 1 order by 2 desc")
    return JSONResponse({"ok": True, "total": total, "rows": rows, "sources": sources})


# ── 视图四：记忆与题库 ───────────────────────────────────────────────────────
def docs(request: Request) -> JSONResponse:
    like = _like(request)
    kind = (request.query_params.get("kind") or "").strip()
    # 版本管理 B 档（2026-11-29 用户定）：默认只出最新一版，被接替的旧条藏起来；
    # 页面勾「包含历史版本」（include_history=1）才放回旧条，并给出每条的版本标记。
    include_history = (request.query_params.get("include_history") or "").strip() in ("1", "true", "yes")
    # 按 doc_key 聚合（t-20261202-ca3471）：显式开关，每键只出最新一版并带组内版本数；
    # 默认口径维持 2026-11-29 B 档不变（只藏被显式接替的旧条）。
    aggregate = (request.query_params.get("aggregate") or "").strip() in ("1", "true", "yes")
    where = "(path like %s or coalesce(title,'') like %s)"
    params: list[Any] = [like, like]
    if kind:
        where += " and kind = %s"
        params.append(kind)
    flags = _doc_version.user_flags(DEFAULT_USER)
    # 只藏「被显式接替」的旧条（is_current=False）；同标题的旧条不自动藏，只标出来。
    flagged = sorted(p for p, f in flags.items() if not f.get("is_current"))
    if flagged and not include_history:
        where += " and not (path = any(%s))"
        params.append(flagged)
    if aggregate:
        where = f"doc_key <> '' and ({where})"
        where += " and version = (select max(d2.version) from mem.doc d2 where d2.user_id = mem.doc.user_id and d2.doc_key = mem.doc.doc_key)"
    total = _count(f"select count(*) as n from mem.doc where {where}", tuple(params))
    rows = _rows(
        f"""
        select path, kind, title, length(body) as body_len,
               {_TS.format(col='updated_at')} as updated_at
               {", (select count(*) from mem.doc d3 where d3.user_id = mem.doc.user_id and d3.doc_key = mem.doc.doc_key) as ver_n" if aggregate else ""}
        from mem.doc
        where {where}
        order by updated_at desc
        limit %s offset %s
        """,
        (*params, _limit(request), _offset(request)),
    )
    _doc_version.annotate_paths(DEFAULT_USER, rows)
    kinds = _rows("select kind, count(*) as n from mem.doc group by 1 order by 2 desc")
    return JSONResponse({
        "ok": True, "total": total, "rows": rows, "kinds": kinds,
        "include_history": include_history,
        "aggregate": aggregate,
        "superseded_total": len(flagged),
        "hint": ("按 doc_key 聚合：每键只出最新一版（组内版本数见 ver_n）" if aggregate
                 else ("已含被接替的旧条" if include_history
                       else f"默认只出最新一版（隐藏 {len(flagged)} 条被接替的旧条）；要看历史勾「包含历史版本」")),
    })


def doc_detail(request: Request) -> JSONResponse:
    path = (request.query_params.get("path") or "").strip()
    if not path:
        return JSONResponse({"ok": False, "error": "path required"}, status_code=400)
    row = _one(
        f"""
        select path, kind, title, body, hash, doc_key, version, prev_id,
               {_TS.format(col='updated_at')} as updated_at
        from mem.doc where path = %s
        """,
        (path,),
    )
    if not row:
        return JSONResponse({"ok": False, "error": "not found"}, status_code=404)
    # 单篇也要看得到版本状态（旧版/当前版/同题还有更新的/复审到期），与列表同一套标记。
    _doc_version.annotate_paths(DEFAULT_USER, [row])
    body = row.get("body") or ""
    return JSONResponse({"ok": True, "doc": row, "body_len": len(body),
                         "body": body[:20000], "truncated": len(body) > 20000})


def doc_versions(request: Request) -> JSONResponse:
    """版本链（t-20261202-ca3471）：给定 path → 其 doc_key 组内全部版本，旧→新。

    数据源是 mem.doc 三个物化列（doc_key/version/prev_id，迁移 2026-12-02-ca3471），
    与 doc_current 视图同一口径（归一标题）；只读 SELECT，无写库。
    """
    path = (request.query_params.get("path") or "").strip()
    if not path:
        return JSONResponse({"ok": False, "error": "path required"}, status_code=400)
    row = _one("select doc_key, version, prev_id from mem.doc where path = %s", (path,))
    if not row:
        return JSONResponse({"ok": False, "error": "not found"}, status_code=404)
    key = row.get("doc_key") or ""
    if not key:
        # 阶段一兜底：空键（无标题）不成链，只返回自己。
        rows = _one(
            f"""select path, kind, title, version, prev_id, length(body) as body_len,
                       {_TS.format(col='updated_at')} as updated_at, true as is_current_version
                from mem.doc where path = %s""",
            (path,),
        )
        return JSONResponse({"ok": True, "doc_key": "", "total": 1, "rows": [rows],
                             "current_path": path, "hint": "该文档无标题（doc_key 为空），未成链"})
    rows = _rows(
        f"""
        select path, kind, title, version, prev_id, length(body) as body_len,
               {_TS.format(col='updated_at')} as updated_at
        from mem.doc
        where doc_key = %s
        order by version asc
        """,
        (key,),
    )
    # 血缘标注（supersede/doc_version 事件链，与检索 annotate 同一套）：
    # 版本号列是按 updated_at 推导的物化快照，血缘事件是显式登记的因果——两层都亮出来。
    for r in rows:
        _doc_version.annotate_paths(DEFAULT_USER, [r])
    current = max(rows, key=lambda r: (r.get("updated_at") or "", r.get("version") or 0))
    return JSONResponse({"ok": True, "doc_key": key, "total": len(rows),
                         "rows": rows, "current_path": current.get("path")})


def doc_diff(request: Request) -> JSONResponse:
    """两版正文 diff（t-20261202-ca3471）：?a=<旧path>&b=<新path>，默认 b 的 prev_id。

    纯 Python difflib unified diff，只读两行 body，无写库。返回 diff 文本与增删行数统计。
    """
    a = (request.query_params.get("a") or "").strip()
    b = (request.query_params.get("b") or "").strip()
    if not b:
        return JSONResponse({"ok": False, "error": "b (newer path) required"}, status_code=400)
    if not a:
        brow = _one("select prev_id from mem.doc where path = %s", (b,))
        a = (brow or {}).get("prev_id") or ""
        if not a:
            return JSONResponse({"ok": False, "error": "b 无 prev_id，需显式传 a"}, status_code=400)
    rows = _rows("select path, title, body from mem.doc where path = any(%s)", ([a, b],))
    by_path = {r["path"]: r for r in rows}
    if a not in by_path or b not in by_path:
        missing = [p for p in (a, b) if p not in by_path]
        return JSONResponse({"ok": False, "error": f"not found: {','.join(missing)}"}, status_code=404)
    a_lines = (by_path[a].get("body") or "").splitlines(keepends=True)
    b_lines = (by_path[b].get("body") or "").splitlines(keepends=True)
    import difflib
    diff_text = "".join(difflib.unified_diff(
        a_lines, b_lines, fromfile=a, tofile=b, n=3))
    added = sum(1 for ln in diff_text.splitlines() if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in diff_text.splitlines() if ln.startswith("-") and not ln.startswith("---"))
    return JSONResponse({
        "ok": True, "a": a, "b": b,
        "a_title": by_path[a].get("title"), "b_title": by_path[b].get("title"),
        "added": added, "removed": removed,
        "identical": a_lines == b_lines,
        "diff": diff_text[:20000], "truncated": len(diff_text) > 20000,
    })


def quiz(request: Request) -> JSONResponse:
    total = _count("select count(*) as n from mem.quiz_bank")
    rows = _rows(
        """
        select qid, scope, pool, qtype, question, answer, difficulty, active, fact_as_of,
               evidence
        from mem.quiz_bank
        order by qid
        limit %s offset %s
        """,
        (_limit(request), _offset(request)),
    )
    return JSONResponse({"ok": True, "total": total, "rows": rows})


# ── 视图五：MCP 服务（谁连上来、调了什么） ─────────────────────────────────
# 数据源是 app/mcp_audit.py 写的本地 JSONL，不碰库：库挂的时候，这一页仍然能用。
_SERVER: Any = None


def _client_rows(events: list[dict[str, Any]], now_ms: int) -> list[dict[str, Any]]:
    """按「客户端 + 用户 + 密钥 + IP」聚合；同一台机器重连多次只算一行。"""
    groups: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for event in events:
        key = (
            str(event.get("c") or "（未知客户端）"),
            str(event.get("cv") or ""),
            str(event.get("u") or "") + "|" + str(event.get("kf") or ""),
            str(event.get("ip") or ""),
        )
        row = groups.get(key)
        if row is None:
            row = {
                "client": key[0],
                "version": key[1],
                "user": str(event.get("u") or ""),
                "user_name": str(event.get("un") or ""),
                "key_fp": str(event.get("kf") or ""),
                "auth": str(event.get("auth") or ""),
                "ip": key[3],
                "ua": str(event.get("ua") or ""),
                "sessions": 0,
                "calls": 0,
                "errors": 0,
                "lists": 0,
                "calls_24h": 0,
                "errors_24h": 0,
                "last_tool": "",
                "first_ms": 0,
                "last_ms": 0,
                "first": "",
                "last": "",
            }
            groups[key] = row
        ms = int(event.get("ms") or 0)
        if ms and (row["first_ms"] == 0 or ms < row["first_ms"]):
            row["first_ms"] = ms
            row["first"] = str(event.get("t") or "")
        if ms > row["last_ms"]:
            row["last_ms"] = ms
            row["last"] = str(event.get("t") or "")
        kind = str(event.get("k") or "")
        if kind == "session":
            row["sessions"] += 1
        elif kind == "tool":
            row["calls"] += 1
            row["last_tool"] = str(event.get("tool") or row["last_tool"])
            if ms >= now_ms - 86_400_000:
                row["calls_24h"] += 1
        elif kind == "list":
            row["lists"] += 1
        if event.get("ok") is False:
            row["errors"] += 1
            if ms >= now_ms - 86_400_000:
                row["errors_24h"] += 1
        if not row["ua"] and event.get("ua"):
            row["ua"] = str(event.get("ua"))
    rows = list(groups.values())
    for row in rows:
        row["active"] = bool(row["last_ms"] >= now_ms - 5 * 60_000)
    rows.sort(key=lambda item: item["last_ms"], reverse=True)
    return rows


async def mcp_service(request: Request) -> JSONResponse:
    now_ms = int(time.time() * 1000)
    events, scan = load_events()
    clients = _client_rows(events, now_ms)
    calls_24h = sum(1 for e in events if e.get("k") == "tool" and int(e.get("ms") or 0) >= now_ms - 86_400_000)
    errors_24h = sum(
        1
        for e in events
        if e.get("ok") is False and int(e.get("ms") or 0) >= now_ms - 86_400_000
    )
    sessions_24h = sum(
        1 for e in events if e.get("k") == "session" and int(e.get("ms") or 0) >= now_ms - 86_400_000
    )
    tools = 0
    if _SERVER is not None:
        try:
            tools = len(await _SERVER.list_tools(run_middleware=False))
        except Exception:
            tools = 0
    limit = _limit(request, default=200, cap=500)
    newest = list(reversed(events))[:limit]
    return JSONResponse({
        "ok": True,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "server": {
            "endpoint": str(request.base_url).rstrip("/") + "/mcp",
            "transport": "streamable HTTP",
            "auth": "x-api-key",
            "require_key": REQUIRE_KEY,
            "tools": tools,
            "env": SERVICE_ENV,
            "db": DB_LABEL,
        },
        "summary": {
            "calls_24h": calls_24h,
            "errors_24h": errors_24h,
            "sessions_24h": sessions_24h,
            "clients": len(clients),
            "active": sum(1 for row in clients if row["active"]),
            "events": scan["kept"],
        },
        "clients": clients,
        "events": newest,
        "scan": scan,
        "audit": audit_info(),
    })


# ── 注册 ────────────────────────────────────────────────────────────────────
def _page(_: Request) -> HTMLResponse:
    return HTMLResponse(_html())


# ── 兼容工具（2026-11-25）：跨工具指令扫描 / 预览 / 追加 ──
def compat_tools(_: Request) -> JSONResponse:
    return JSONResponse(compat.scan())


# ── 会话维护（2026-12-09）：采集 / 逐条摘要 / 欠账 ──────────────────────────
# 面板按钮直接打这里；逻辑全在 app/conv_tools.py，与 MCP 工具同一份实现。
def conv_backlog_view(_: Request) -> JSONResponse:
    try:
        import psycopg

        from .conv_tools import backlog, dsn_of
        with psycopg.connect(dsn_of(), connect_timeout=8) as conn:
            with conn.cursor() as cur:
                return JSONResponse({"ok": True, **backlog(cur)})
    except Exception as e:
        return JSONResponse({"ok": False, "error": f"{type(e).__name__}: {e}"})


async def conv_sync(request: Request) -> JSONResponse:
    body = await request.json()
    try:
        from . import conv_tools
        res = conv_tools.run_sync("catpaw", full=bool(body.get("full")),
                                  limit=int(body.get("limit") or 0),
                                  dry_run=bool(body.get("dry_run")))
        return JSONResponse(res)
    except Exception as e:
        return JSONResponse({"ok": False, "error": f"{type(e).__name__}: {e}"})


async def conv_summarize(request: Request) -> JSONResponse:
    body = await request.json()
    cid = str(body.get("conversation_id") or "").strip()
    model_row_id = str(body.get("model_row_id") or "").strip()
    timeout = body.get("timeout")
    max_tokens = body.get("max_tokens")
    try:
        import psycopg

        from .conv_tools import dsn_of, summarize_one, summarize_next
        with psycopg.connect(dsn_of(), connect_timeout=8) as conn:
            with conn.cursor() as cur:
                if cid:
                    res = summarize_one(cur, cid, model_row_id=model_row_id,
                                        timeout=(float(timeout) if timeout not in (None, "") else None),
                                        max_tokens=(int(max_tokens) if max_tokens not in (None, "") else None))
                else:
                    # 不指定 id 就补「下一条」：仍然一次一条，不是批处理。
                    res = summarize_next(cur, str(body.get("source") or "catpaw"),
                                         model_row_id=model_row_id,
                                         timeout=(float(timeout) if timeout not in (None, "") else None),
                                         max_tokens=(int(max_tokens) if max_tokens not in (None, "") else None))
                conn.commit()
        return JSONResponse(res)
    except Exception as e:
        return JSONResponse({"ok": False, "error": f"{type(e).__name__}: {e}"})


def compat_preview(request: Request) -> JSONResponse:
    # 少了 ?id= 是调用方参数错，回 400（原来落到 compat.preview 里抛异常 → 500）。
    # 2026-11-27 批：并入下次必需重建，不许为它单独 recreate。
    target = (request.query_params.get("id") or "").strip()
    if not target:
        return JSONResponse({"ok": False, "error": "缺少 id 参数"}, status_code=400)
    return JSONResponse(compat.preview(target))


async def compat_apply(request: Request) -> JSONResponse:
    body = await request.json()
    return JSONResponse(compat.apply(str(body.get("id", ""))))


def compat_prompt(_: Request) -> JSONResponse:
    return JSONResponse(compat.prompt())


async def compat_save(request: Request) -> JSONResponse:
    body = await request.json()
    return JSONResponse(compat.save_prompt(str(body.get("text", ""))))


# ── 通道端规则库（2026-11-30）：多规则增量管理 + 复盘 ──
def compat_rules_list(_: Request) -> JSONResponse:
    return JSONResponse(compat_rules.list_rules())


async def compat_rule_create(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "body 必须是 JSON"}, status_code=400)
    try:
        return JSONResponse(compat_rules.create_rule(
            str(body.get("title", "")), str(body.get("text", "")),
            order=body.get("order"), enabled=bool(body.get("enabled", True)),
            rule_id=str(body.get("id", ""))))
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)


async def compat_rule_update(request: Request) -> JSONResponse:
    body = await request.json()
    rid = str(body.get("id", "")).strip()
    if not rid:
        return JSONResponse({"ok": False, "error": "缺少 id"}, status_code=400)
    try:
        return JSONResponse(compat_rules.update_rule(
            rid, title=body.get("title"), text=body.get("text"),
            order=body.get("order"), enabled=body.get("enabled")))
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)


async def compat_rule_delete(request: Request) -> JSONResponse:
    body = await request.json()
    rid = str(body.get("id", "")).strip()
    if not rid:
        return JSONResponse({"ok": False, "error": "缺少 id"}, status_code=400)
    try:
        return JSONResponse(compat_rules.delete_rule(rid))
    except ValueError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)


async def compat_apply_all(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        body = {}
    return JSONResponse(compat.apply_all(only_stale=bool(body.get("only_stale", True))))


# ── 智能体规则覆盖（2026-11-30 拍板 B 方案）：逐条规则核对每家覆盖了多少 ──
def compat_coverage(request: Request) -> JSONResponse:
    """GET：覆盖矩阵（含缺哪几条）。只读，不写任何工具文件。"""
    return JSONResponse(coverage_mod.coverage())


def compat_coverage_summary(request: Request) -> JSONResponse:
    """GET：精简摘要 + 报警配置与上次检测结果（供命令行巡检与面板列表）。"""
    return JSONResponse(coverage_mod.summary_for_console())


async def compat_coverage_sync(request: Request) -> JSONResponse:
    """POST 一键增量：对未覆盖全的智能体按规则库重写块，写完复查。"""
    try:
        body = await request.json()
    except Exception:
        body = {}
    ids = body.get("ids")
    if ids is not None and not isinstance(ids, list):
        return JSONResponse({"ok": False, "error": "ids 只允许数组"}, status_code=400)
    return JSONResponse(coverage_mod.sync([str(i) for i in (ids or [])] or None))


def compat_coverage_watch(request: Request) -> JSONResponse:
    """GET：定时检测与自动覆盖的配置。"""
    return JSONResponse(coverage_mod.watch_get())


async def compat_coverage_watch_set(request: Request) -> JSONResponse:
    """POST：设定时检测间隔 / 自动覆盖 / 连发几次报警。"""
    try:
        body = await request.json()
    except Exception:
        body = {}
    return JSONResponse(coverage_mod.watch_set(
        body.get("enabled"), body.get("interval_minutes"),
        body.get("auto_apply"), body.get("alert_threshold")))


async def compat_coverage_check(request: Request) -> JSONResponse:
    """POST：跑一次检测（给外部计划任务调用），按配置自动覆盖并按连发次数报警。"""
    return JSONResponse(coverage_mod.check())


def compat_effect(request: Request) -> JSONResponse:
    """复盘：规则落地状态（各工具块版本）+ 门控日志按来源的命中/成功统计。

    回答两个问题：① 规则写到各工具了吗、是不是最新；② 这些工具来源的 gate
    调用最近有没有真的发生、成功率和注入量如何。全部读现有数据，零 DDL。
    """
    scan = compat.scan()
    days = max(1, min(90, int(request.query_params.get("days") or 7)))
    try:
        by_source = _rows(
            f"""select source, count(*) as calls,
                       sum(case when ok then 1 else 0 end) as ok_calls,
                       round(avg(injected_chars)) as avg_chars,
                       max({_TS.format(col='created_at')}) as last_at
                from mem.gate_log
                where created_at > now() - %s * interval '1 day'
                group by source order by calls desc""", (days,))
        totals = _one(
            """select count(*) as calls,
                      sum(case when ok then 1 else 0 end) as ok_calls,
                      round(avg(injected_chars)) as avg_chars
               from mem.gate_log where created_at > now() - %s * interval '1 day'""", (days,))
    except Exception as exc:
        by_source, totals = [], {"calls": 0, "ok_calls": 0, "avg_chars": 0}
        db_error = str(exc)[:300]
    else:
        db_error = ""
    return JSONResponse({"ok": True, "days": days,
                         "tools": [{"id": r["id"], "name": r["name"], "status": r["status"],
                                    "block_version": r.get("block_version"),
                                    "auto": r.get("auto", False)} for r in scan["tools"]],
                         "prompt_version": scan["version"],
                         "by_source": by_source, "totals": totals or {},
                         "db_error": db_error})


def register_console(mcp) -> None:
    """把控制台挂到服务本体的同源路径上（不走 DSH、不另起端口）。"""
    global _SERVER
    _SERVER = mcp
    mcp.custom_route("/console", methods=["GET"])(_page)
    mcp.custom_route("/console/api/overview", methods=["GET"])(overview)
    mcp.custom_route("/console/api/convs", methods=["GET"])(convs)
    mcp.custom_route("/console/api/conv", methods=["GET"])(conv_detail)
    mcp.custom_route("/console/api/ctx", methods=["GET"])(ctx_list)
    mcp.custom_route("/console/api/ctx/detail", methods=["GET"])(ctx_detail)
    mcp.custom_route("/console/api/gate", methods=["GET"])(gate_log)
    mcp.custom_route("/console/api/docs", methods=["GET"])(docs)
    mcp.custom_route("/console/api/doc", methods=["GET"])(doc_detail)
    mcp.custom_route("/console/api/doc/versions", methods=["GET"])(doc_versions)
    mcp.custom_route("/console/api/doc/diff", methods=["GET"])(doc_diff)
    mcp.custom_route("/console/api/quiz", methods=["GET"])(quiz)
    mcp.custom_route("/console/api/mcp", methods=["GET"])(mcp_service)
    mcp.custom_route("/console/api/conv/backlog", methods=["GET"])(conv_backlog_view)
    mcp.custom_route("/console/api/conv/sync", methods=["POST"])(conv_sync)
    mcp.custom_route("/console/api/conv/summarize", methods=["POST"])(conv_summarize)
    mcp.custom_route("/console/api/compat", methods=["GET"])(compat_tools)
    mcp.custom_route("/console/api/compat/preview", methods=["GET"])(compat_preview)
    mcp.custom_route("/console/api/compat/apply", methods=["POST"])(compat_apply)
    mcp.custom_route("/console/api/compat/prompt", methods=["GET"])(compat_prompt)
    mcp.custom_route("/console/api/compat/prompt", methods=["POST"])(compat_save)
    mcp.custom_route("/console/api/compat/rules", methods=["GET"])(compat_rules_list)
    mcp.custom_route("/console/api/compat/rules", methods=["POST"])(compat_rule_create)
    mcp.custom_route("/console/api/compat/rules/update", methods=["POST"])(compat_rule_update)
    mcp.custom_route("/console/api/compat/rules/delete", methods=["POST"])(compat_rule_delete)
    mcp.custom_route("/console/api/compat/apply-all", methods=["POST"])(compat_apply_all)
    mcp.custom_route("/console/api/compat/effect", methods=["GET"])(compat_effect)
    mcp.custom_route("/console/api/compat/coverage", methods=["GET"])(compat_coverage)
    mcp.custom_route("/console/api/compat/coverage/summary", methods=["GET"])(compat_coverage_summary)
    mcp.custom_route("/console/api/compat/coverage/sync", methods=["POST"])(compat_coverage_sync)
    mcp.custom_route("/console/api/compat/coverage/watch", methods=["GET"])(compat_coverage_watch)
    mcp.custom_route("/console/api/compat/coverage/watch", methods=["POST"])(compat_coverage_watch_set)
    mcp.custom_route("/console/api/compat/coverage/check", methods=["POST"])(compat_coverage_check)
