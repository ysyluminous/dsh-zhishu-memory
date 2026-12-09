"""会话维护三件套：妙手会话采集、逐会话 AI 摘要、欠账查询（2026-12-09）。

由来（用户 2026-12-09 拍板）：
- 审计发现妙手（CatPaw）全部会话都没进智枢记忆：mem.conv 里 source='catpaw'
  的行是 0，摘要也是 0，只有 task_run_log 里有间接痕迹。
- 口径：**摘要必须逐个会话单独用 AI 生成，不允许批处理**（批量流水线
  会一次性喂一堆会话，标题/摘要质量差且无法逐条验收）。所以这里只提供
  单条能力（conv_summarize_once / conv_summarize_next），批量的活由面板/
  对话里的 AI 反复调用单条工具完成——调用次数多，但每条都是独立一次
  模型调用，可审计、可重试、可逐条验收。

边界（红线）：
- 只写 mem.conv 的 title/snippet/meta 与 mem.task_run_log；不动消息正文。
- 采集复用 tools/sync_sessions.py 的口径（user+assistant 文本、omni_id 幂等），
  采集器只读妙手本地 SQLite（compose 只读挂载），绝不写它。
- 模型端点走 llm_config.get_endpoint() 统一收口；没有可用端点时**不覆盖**
  已有标题/摘要，返回 ai=false 说明原因（宁可留白，不可用规则档冒充 AI）。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import DEFAULT_USER

REPO = Path(__file__).resolve().parents[1]
SYNC_SCRIPT = REPO / "tools" / "sync_sessions.py"

TITLE_LEN = 60
SNIPPET_LEN = 300
MSG_CLIP = 600          # 喂给模型前单条消息截断
FEED_CAP = 12000        # 一次摘要喂进去的正文上限（字符）


def dsn_of() -> str:
    """容器内沿用服务自己的 MEM_DSN（pg16:5432/mem），避免回落可能指向远程的 .env。"""
    dsn = os.environ.get("MEM_DSN") or ""
    if not dsn:
        raise RuntimeError("MEM_DSN 未设置：本服务应跑在 compose 里（容器内自带 DSN）")
    return dsn


# ── 欠账 ────────────────────────────────────────────────────────────────────
def backlog(cur, user_id: str = "") -> dict[str, Any]:
    """三本账的会话侧欠账：没采集的本地会话、没 AI 摘要的会话。

    这两个数字就是 gate 提示和面板按钮要看的「该做多少」。
    """
    where = "where user_id=%s" if user_id else "where 1=1"
    params: tuple = (user_id,) if user_id else ()
    cur.execute(
        f"""select count(*) from mem.conv
             {where} and source='catpaw'
               and coalesce(meta->>'summary_ai','') <> 'true'""",
        params)
    need_summary = int(cur.fetchone()[0])
    cur.execute(f"select count(*) from mem.conv {where} and source='catpaw'", params)
    total = int(cur.fetchone()[0])
    # 「已导入」以执行日志为准（event=import 的会话数），不再给 conv.meta 加标记：
    # 采集脚本不归本模块管，避免两处口径漂移。
    cur.execute(
        """select count(distinct task_id) from mem.task_run_log
            where ai_id='catpaw' and event='import'""")
    imported = int(cur.fetchone()[0])

    # 本地还有多少会话没进来（真源侧计数，不与库内 id 逐一比对：口径轻、够用）
    local_total = None
    try:
        from .session_sources import catpaw_db, catpaw_root, _open_snapshot
        db_file = catpaw_db(catpaw_root())
        if db_file:
            # 妙手在写、WAL 模式：走一致性快照，避免读到 malformed。
            snap, cleanup = _open_snapshot(db_file)
            try:
                row = snap.execute(
                    "select count(distinct conversation_id) from ui_sdk_messages "
                    "where role in ('user','assistant')").fetchone()
                local_total = int(row[0])
            finally:
                cleanup()
    except Exception:
        local_total = None

    return {"catpaw_convs": total, "imported": imported,
            "need_summary": need_summary, "local_convs": local_total,
            "not_imported": (max(local_total - total, 0)
                             if local_total is not None else None)}


# ── 采集 ────────────────────────────────────────────────────────────────────
def run_sync(source: str = "catpaw", full: bool = False, limit: int = 0,
             dry_run: bool = False, timeout: int = 900) -> dict[str, Any]:
    """跑 tools/sync_sessions.py 采集会话（幂等：omni_id 冲突不产生副本）。

    完成后给本轮涉及的每条会话补一条 mem.task_run_log（event='import'）：
    执行任务日志要能回答「哪次把哪个会话搬进了记忆、搬了多少条」。
    """
    args = [sys.executable, str(SYNC_SCRIPT), "--source", source]
    if full:
        args.append("--full")
    if limit:
        args += ["--limit", str(int(limit))]
    if dry_run:
        args.append("--dry-run")
    env = dict(os.environ)
    env.setdefault("MEM_DSN", dsn_of())
    try:
        p = subprocess.run(args, cwd=str(REPO), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"采集超时（>{timeout}s）"}

    out = {"ok": p.returncode == 0, "exit": p.returncode,
           "stdout": (p.stdout or "").strip()[-4000:],
           "stderr": (p.stderr or "").strip()[-1000:]}
    if not out["ok"] or dry_run:
        return out

    try:
        out["logged"] = _write_import_log(source, full=full)
    except Exception as e:  # 日志写失败不回滚采集结果
        out["log_error"] = f"{type(e).__name__}: {e}"
    return out


INSERT_RUN_LOG = """
insert into mem.task_run_log
  (user_id, task_id, run_id, seq, ai_id, model, vendor, tool, via,
   event, state_before, state_after, done_items, undone_items,
   acceptance_result, anchor, note, started_at, ended_at)
values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now(),now())
"""


def _log_run(cur, *, task_id: str, run_id: str, seq: int, ai_id: str, model: str,
            vendor: str, tool: str, via: str, event: str, state_before: dict,
            state_after: dict, done_items: list, undone_items: list,
            acceptance: dict, anchor: str, note: str) -> int:
    """写一条执行日志；同一 run_id+seq 已存在就跳过（表无唯一约束，幂等靠这一查）。"""
    cur.execute("select 1 from mem.task_run_log where run_id=%s and seq=%s limit 1",
                (run_id, seq))
    if cur.fetchone():
        return 0
    cur.execute(INSERT_RUN_LOG, (
        DEFAULT_USER, task_id, run_id, int(seq), ai_id, model, vendor, tool, via, event,
        json.dumps(state_before, ensure_ascii=False),
        json.dumps(state_after, ensure_ascii=False),
        json.dumps(done_items, ensure_ascii=False),
        json.dumps(undone_items, ensure_ascii=False),
        json.dumps(acceptance, ensure_ascii=False),
        anchor, note,
    ))
    return 1


def _write_import_log(source: str, full: bool = False) -> dict[str, int]:
    """给本轮来源的会话各写一条 import 执行日志（幂等：同 run_id+seq 不重复）。"""
    import psycopg

    from .session_sources import CATPAW_BAND, PI_BAND, PASEO_BAND, catpaw_db, catpaw_root

    band = {"catpaw": CATPAW_BAND, "pi": PI_BAND, "paseo": PASEO_BAND}.get(source)
    convs = []
    if source == "catpaw":
        db_file = catpaw_db(catpaw_root())
        if db_file:
            from .session_sources import scan_catpaw
            convs = scan_catpaw(db_file)
    if not convs:
        return {"rows": 0}

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    written = 0
    with psycopg.connect(dsn_of()) as conn:
        with conn.cursor() as cur:
            for seq, conv in enumerate(convs, start=1):
                written += _log_run(
                    cur, task_id=conv["external_id"], run_id=run_id, seq=seq,
                    ai_id="catpaw", model=conv.get("model") or "",
                    vendor="catpaw-moon", tool="sync_sessions", via="script",
                    event="import",
                    state_before={"in_memory": False},
                    state_after={"in_memory": True, "messages": conv["message_count"]},
                    done_items=[{"kind": "messages", "count": conv["message_count"]}],
                    undone_items=[],
                    acceptance={"ok": True, "source": source, "band": band},
                    anchor=conv["id"],
                    note=f"{source} 会话回补：user+assistant 文本 {conv['message_count']} 条",
                )
        conn.commit()
    return {"rows": written, "run_id": run_id}


# ── 逐会话 AI 摘要 ──────────────────────────────────────────────────────────
SYSTEM = (
    "你在给一个 AI 助手的历史会话归档。只根据给定正文判断，不要臆测。\n"
    "输出 JSON：{title: 不超过60字的中文标题（点出主题与对象，不要写「对话/聊天」这类空词）,"
    " snippet: 不超过300字的中文摘要（写清目标、做了什么、结果或卡点）}。"
    "JSON 之外不要输出任何内容。"
)


def _feed(cur, conv_id: str, limit_msgs: int = 200) -> tuple[str, int, int]:
    """取一个会话的正文喂模型：按 seq 顺序，超预算就截断并如实回报。"""
    cur.execute(
        """select role, kind, coalesce(text,'') from mem.conv_message_all
            where conversation_id=%s order by seq limit %s""",
        (conv_id, max(1, int(limit_msgs))))
    rows = cur.fetchall()
    total_chars = sum(len(r[2]) for r in rows)
    parts: list[str] = []
    used = 0
    for role, _kind, text in rows:
        piece = (text or "")[:MSG_CLIP]
        if used + len(piece) > FEED_CAP:
            break
        parts.append(f"[{role}] {piece}")
        used += len(piece)
    return "\n".join(parts), len(rows), total_chars


def _call_with_retry(ep, feed: str, max_tokens: int, attempts: int = 3):
    """本地模型偶发 502/超时（共享推理服务），退避重试；都失败才抛。"""
    import time

    from . import llm_config
    last = None
    for i in range(1, max(1, attempts) + 1):
        try:
            return llm_config.call_json(ep, SYSTEM, feed, max_tokens=max_tokens)
        except Exception as e:  # noqa: BLE001 - 任何调用异常都按可重试处理
            last = e
            if i < attempts:
                time.sleep(10 * i)
    raise last


def summarize_one(cur, conversation_id: str, model_row_id: str = "",
                  timeout: float | None = None,
                  max_tokens: int | None = None) -> dict[str, Any]:
    """单会话摘要：一次模型调用只处理这一个会话（用户明确要求，禁止批量）。

    timeout / max_tokens 可覆盖端点默认值：长会话一次喂得多，本地模型偶尔
    120s 内回不完，重试时放宽即可（实测 211 条正文的会话会 TimeoutError）。
    """
    cur.execute(
        """select id, source, title, snippet, message_count, model, meta
             from mem.conv where id=%s""", (conversation_id,))
    row = cur.fetchone()
    if not row:
        return {"ok": False, "error": f"找不到会话：{conversation_id}"}
    conv_id, source, old_title, old_snippet, msg_count, conv_model, meta = row

    feed, n_rows, total_chars = _feed(cur, conversation_id)
    if not feed.strip():
        return {"ok": False, "error": "这个会话没有可摘要的正文（user/assistant 文本为空）"}

    from . import llm_config, llm_panel_source
    # model_row_id 可指定换模型（本地端点卡死时切七牛/星辰等），空则用面板默认。
    ep = (llm_panel_source.panel_endpoint_for_model(model_row_id)
          if model_row_id else llm_config.get_endpoint())
    if ep is None:
        return {"ok": False, "ai": False,
                "error": "没有可用的模型端点（LLM_BASE_URL/LLM_MODEL、面板默认端点都没配，"
                         f"或指定的 {model_row_id!r} 不存在）；"
                         "按口径不拿规则档覆盖现有标题/摘要"}
    if timeout is not None or max_tokens is not None:
        import dataclasses
        ep = dataclasses.replace(ep, timeout=float(timeout or ep.timeout),
                                 max_tokens=int(max_tokens or ep.max_tokens))
    payload, call_meta = _call_with_retry(ep, feed, int(max_tokens or 900))
    title = str(payload.get("title") or "").strip()[:TITLE_LEN]
    snippet = str(payload.get("snippet") or "").strip()[:SNIPPET_LEN]
    if not title and not snippet:
        return {"ok": False, "ai": True, "error": "模型没给出可用的 title/snippet",
                "raw": payload}

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    new_meta = dict(meta or {})
    new_meta.update({"summary_ai": "true", "summary_at": now,
                     "summary_model": ep.model, "summary_source": "single"})
    cur.execute(
        """update mem.conv
              set title = coalesce(nullif(%s,''), title),
                  snippet = coalesce(nullif(%s,''), snippet),
                  meta = %s::jsonb
            where id=%s""",
        (title, snippet, json.dumps(new_meta, ensure_ascii=False), conversation_id))

    # run_id 带会话 id：同秒并发摘要不会撞 run_id+seq 被幂等查吃掉
    _log_run(
        cur, task_id=conv_id, run_id=f"summary-{conv_id}-{now}", seq=1,
        ai_id="catpaw", model=ep.model, vendor=ep.source,
        tool="conv_summarize_once", via="mcp", event="finish",
        state_before={"title": old_title, "snippet_len": len(old_snippet or "")},
        state_after={"title": title or old_title, "snippet_len": len(snippet)},
        done_items=[{"kind": "title", "value": (title or "")[:60]},
                    {"kind": "snippet", "len": len(snippet)}],
        undone_items=[],
        acceptance={"ai": True, "model": ep.model, "attempt": call_meta.get("attempt"),
                    "elapsed": call_meta.get("elapsed")},
        anchor=conv_id,
        note=f"单会话摘要：喂了 {n_rows} 条正文（{total_chars} 字，截断上限 {FEED_CAP}）",
    )
    return {"ok": True, "ai": True, "id": conv_id,
            "title": title or old_title, "snippet": snippet,
            "model": ep.model, "fed_messages": n_rows, "fed_chars": total_chars,
            "call": call_meta}


def summarize_next(cur, source: str = "catpaw", model_row_id: str = "",
                   timeout: float | None = None,
                   max_tokens: int | None = None) -> dict[str, Any]:
    """取下一条「还没 AI 摘要」的会话，只处理这一条（面板连点/AI 循环调用用）。"""
    cur.execute(
        """select id from mem.conv
            where source=%s and coalesce(meta->>'summary_ai','') <> 'true'
              and message_count > 0
            order by updated_at desc limit 1""",
        (source,))
    row = cur.fetchone()
    if not row:
        return {"ok": True, "done": True, "note": "没有待补摘要的会话了"}
    res = summarize_one(cur, row[0], model_row_id=model_row_id,
                        timeout=timeout, max_tokens=max_tokens)
    res["remaining"] = _remaining(cur, source)
    return res


def _remaining(cur, source: str) -> int:
    cur.execute(
        """select count(*) from mem.conv
            where source=%s and coalesce(meta->>'summary_ai','') <> 'true'
              and message_count > 0""",
        (source,))
    return int(cur.fetchone()[0])


def register_conv_tools(mcp) -> None:  # noqa: ANN001
    """会话维护工具（mcp_server.py 调用）。"""

    @mcp.tool
    def conv_sync_catpaw(full: bool = False, limit: int = 0,
                         dry_run: bool = False) -> dict[str, Any]:
        """把妙手（CatPaw）本地会话采集进记忆库（增量、幂等）。

        只入 user + assistant 文本；omni_id 幂等，重跑不产生副本。
        默认走增量（游标），full=True 全量重扫。完成后给本会话涉及条目补
        task_run_log（event=import）。dry_run=True 只报数字不写库。
        """
        import psycopg
        try:
            with psycopg.connect(dsn_of()) as conn:
                with conn.cursor() as cur:
                    before = backlog(cur)
            res = run_sync("catpaw", full=bool(full), limit=int(limit or 0),
                           dry_run=bool(dry_run))
            with psycopg.connect(dsn_of()) as conn:
                with conn.cursor() as cur:
                    after = backlog(cur)
            res["before"] = before
            res["after"] = after
            return res
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    @mcp.tool
    def conv_summarize_once(conversation_id: str, model_row_id: str = "",
                           timeout: float | None = None,
                           max_tokens: int | None = None) -> dict[str, Any]:
        """给**单个**会话用 AI 生成标题/摘要并写回（禁止批量，一次一条）。

        conversation_id 给 mem.conv 的 id（形如 catpaw:<uuid>）。
        model_row_id 可指定换面板模型行（本地端点卡死时切七牛/星辰等）。
        没有可用模型端点时不会拿规则档冒充 AI，直接返回原因。
        """
        import psycopg
        try:
            with psycopg.connect(dsn_of()) as conn:
                with conn.cursor() as cur:
                    res = summarize_one(cur, conversation_id,
                                        model_row_id=model_row_id,
                                        timeout=timeout, max_tokens=max_tokens)
                conn.commit()
            return res
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    @mcp.tool
    def conv_summarize_next(source: str = "catpaw", model_row_id: str = "",
                            timeout: float | None = None,
                            max_tokens: int | None = None) -> dict[str, Any]:
        """补下一条缺 AI 摘要的会话（仍然是一次一条，不是批处理）。

        model_row_id / timeout / max_tokens 可覆盖模型与超时（长会话或本地
        端点卡死时用）。
        """
        import psycopg
        try:
            with psycopg.connect(dsn_of()) as conn:
                with conn.cursor() as cur:
                    res = summarize_next(cur, source, model_row_id=model_row_id,
                                         timeout=timeout, max_tokens=max_tokens)
                conn.commit()
            return res
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    @mcp.tool
    def conv_backlog() -> dict[str, Any]:
        """会话侧欠账：库里多少条、已导入多少、还差多少 AI 摘要、本地还有多少没采集。"""
        import psycopg
        try:
            with psycopg.connect(dsn_of()) as conn:
                with conn.cursor() as cur:
                    return {"ok": True, **backlog(cur)}
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
