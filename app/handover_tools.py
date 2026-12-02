# -*- coding: utf-8 -*-
"""Handover pack generator (t-20261202-250fe4).

Aggregates per-post handover: post profile / open tasks / pending asks+docs /
key decisions / recent timeline / next-step suggestions. Every section carries
source references (task ids / event ids / doc paths). Writes mem.doc
path=handover/<YYYYMMDD>-<post>.md (kind='handover').
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from .collab import _rows, _exec, _one
from .config import DEFAULT_USER

OPEN_STATES = ("pending", "dispatched", "claimed", "running")
# Post-relevant conv sources (laoban scope: dsh/pi/mausbot); opencode etc excluded.
POST_CONV_SOURCES = ("dsh", "pi", "mausbot")


def _aggregate(uid: str, post_id: str) -> dict[str, Any]:
    post = _one(
        """select id, name, role, post_title, duties, rules_refs, context_pack_path,
                  handover_doc_path, exclusive, model, vendor, enabled,
                  health_status, health_note, current_task_id
             from mem.ai_roster where user_id=%s and id=%s""",
        (uid, post_id))
    if not post:
        return {"ok": False, "error": "post not found: " + str(post_id)}

    open_tasks = _rows(
        """select id, title, state, ai_id, attempt, deadline
           from mem.collab_task
          where user_id=%s and state = any(%s)
          order by (state='claimed' or state='running') desc, updated_at desc
          limit 20""",
        (uid, list(OPEN_STATES)))
    pending_asks = _rows(
        """select id, ask_key, title, priority, status, due_at
           from mem.ask where user_id=%s and status='pending'
           order by priority desc limit 20""",
        (uid,))
    pending_docs = _rows(
        """select path, title, updated_at from mem.doc
          where user_id=%s and path like '%%/pending/%%'
          order by updated_at desc limit 20""",
        (uid,))
    decisions = _rows(
        """select path, title, updated_at from mem.doc
          where user_id=%s and kind='decision'
          order by updated_at desc limit 15""",
        (uid,))
    recent_events = _rows(
        """select id, type, from_ai, to_ai, ts, payload
           from mem.collab_event
          where user_id=%s and (task_id in (
              select id from mem.collab_task where user_id=%s)
            or from_ai=%s or to_ai=%s)
          order by ts desc limit 30""",
        (uid, uid, post_id, post_id))
    recent_runs = _rows(
        """select task_id, event, ai_id, model, note, started_at
           from mem.task_run_log
          where user_id=%s and ai_id=%s
          order by id desc limit 20""",
        (uid, post_id))
    conv_counts = _rows(
        """select source, count(*) as n, min(created_at) as first_ts,
                  max(created_at) as last_ts
           from mem.conv
          where user_id=%s and source = any(%s)
          group by source order by n desc""",
        (uid, list(POST_CONV_SOURCES)))
    conv_total = _one(
        "select count(*) as n from mem.conv where user_id=%s", (uid,))["n"]

    return {"ok": True, "post": post, "open_tasks": open_tasks,
            "pending_asks": pending_asks, "pending_docs": pending_docs,
            "decisions": decisions, "recent_events": recent_events,
            "recent_runs": recent_runs, "conv_counts": conv_counts,
            "conv_total": conv_total}


def _render(a: dict[str, Any], post_id: str) -> str:
    p = a["post"]
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    lines: list[str] = []
    lines.append(f"# 交接包：{p['name']}")
    lines.append("")
    lines.append(f"> 生成时间：{datetime.now(timezone.utc).isoformat(timespec='seconds')}  ")
    lines.append("> 用法：继任者读本文件即可接手；每条结论附出处（task/event/doc）。")
    lines.append("")
    lines.append("## 1. 岗位档案")
    lines.append(f"- 岗位名：{p['post_title'] or p['role']}（id={p['id']}，role={p['role']}）")
    lines.append(f"- 职责：{p['duties'] or '（待补）'}")
    refs = p["rules_refs"] or []
    if refs:
        lines.append("- 规则引用：" + "；".join(
            f"[{r.get('path','?')}]({r.get('path','')})" for r in refs))
    else:
        lines.append("- 规则引用：（待补）")
    lines.append(f"- 上下文摘要文档：{p['context_pack_path'] or '（待补）'}")
    lines.append(f"- 互斥：{'是（一岗一主）' if p['exclusive'] else '否'}")
    lines.append("")
    lines.append("## 2. 当前负责")
    lines.append(f"- 健康：{p['health_status']}（{p['health_note'] or '无备注'}）")
    lines.append(f"- 当前任务：{p['current_task_id'] or '无'}")
    lines.append("- 岗位画像：model={} vendor={}".format(p["model"] or "-", p["vendor"] or "-"))
    lines.append("")
    lines.append("## 3. 未结任务（{} 条）".format(len(a["open_tasks"])))
    for t in a["open_tasks"]:
        dl = str(t["deadline"])[:16] if t["deadline"] else "不限"
        lines.append(f"- [{t['id']}] {t['title']}（state={t['state']}，"
                     f"ai={t['ai_id'] or '未派'}，尝试 {t['attempt']}，deadline={dl}）")
    if not a["open_tasks"]:
        lines.append("- （无）")
    lines.append("")
    lines.append("## 4. 待审事项")
    lines.append(f"- 请示 pending：{len(a['pending_asks'])} 条")
    for q in a["pending_asks"]:
        lines.append(f"  - [{q['ask_key']}] {q['title']}（priority={q['priority']}）")
    lines.append(f"- 文档待审（pending/）：{len(a['pending_docs'])} 条")
    for d in a["pending_docs"]:
        lines.append(f"  - [{d['path']}] {d['title']}")
    lines.append("")
    lines.append("## 5. 关键决策（近期 15 条）")
    for d in a["decisions"]:
        lines.append(f"- [{d['path']}] {d['title']}（{str(d['updated_at'])[:10]}）")
    if not a["decisions"]:
        lines.append("- （无）")
    lines.append("")
    lines.append("## 6. 近期时间线")
    lines.append("- 事件流（相关任务/本 AI，30 条）：")
    for e in a["recent_events"]:
        who = e["to_ai"] or e["from_ai"] or "-"
        lines.append(f"  - {str(e['ts'])[:16]} {e['type']} {e['from_ai'] or '-'}->{who}"
                     f"（event#{e['id']}）")
    lines.append("- 执行日志（本 AI 最近 20 条）：")
    for r in a["recent_runs"]:
        lines.append(f"  - {str(r['started_at'])[:16]} {r['event']} "
                     f"task={r['task_id']} model={r['model'] or '-'} {r['note'] or ''}")
    lines.append("")
    lines.append("## 7. 会话来源分布（岗位圈定口径）")
    lines.append(f"- 圈定来源：{'+'.join(POST_CONV_SOURCES)}（不含 opencode/vscode-tasks 等）")
    lines.append(f"- 全库会话总数：{a['conv_total']}")
    for c in a["conv_counts"]:
        lines.append(f"  - {c['source']}：{c['n']} 条（{str(c['first_ts'])[:10]} ~ "
                     f"{str(c['last_ts'])[:10]}）")
    lines.append("")
    lines.append("## 8. 下一步建议")
    sugg = []
    if a["open_tasks"]:
        running = [t for t in a["open_tasks"] if t["state"] in ("claimed", "running")]
        sugg.append(f"接手 {len(running)} 个进行中任务（先看 [{running[0]['id']}]）"
                    if running else "派单未认领任务")
    if a["pending_asks"]:
        sugg.append(f"向用户复提 {len(a['pending_asks'])} 条请示（按时段，不越催）")
    if a["pending_docs"]:
        sugg.append(f"处理 {len(a['pending_docs'])} 条待审文档")
    sugg.append("按岗位档案补全 duties/rules_refs/context_pack_path")
    sugg.append("读 docs/ops/handoff-pi-20261129.md 与 dispatch-to-pi-20261201.md 对齐口径")
    for s in sugg:
        lines.append(f"- {s}")
    lines.append("")
    lines.append("## 出处")
    lines.append("- 任务：mem.collab_task（未结状态）")
    lines.append("- 事件：mem.collab_event（task_id 或 from_ai/to_ai 圈定）")
    lines.append("- 执行：mem.task_run_log（ai_id 圈定）")
    lines.append("- 请示：mem.ask（pending）；文档：mem.doc（pending/ 与 decision）")
    lines.append("- 会话：mem.conv（source in dsh/pi/mausbot）")
    return "\n".join(lines)


def _write_doc(uid: str, post_id: str, body: str) -> str:
    import hashlib

    path = "handover/" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + post_id + ".md"
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    _exec(
        """insert into mem.doc (path, kind, title, body, hash, updated_at, user_id)
           values (%s,'handover',%s,%s,%s,now(),%s)
           on conflict (path) do update set
             body=excluded.body, hash=excluded.hash, updated_at=now(),
             kind=excluded.kind, title=excluded.title""",
        (path, "交接包：" + post_id, body, digest, uid))
    _exec("update mem.ai_roster set handover_doc_path=%s, updated_at=now() "
          "where user_id=%s and id=%s", (path, uid, post_id))
    return path


def register_handover_tools(mcp) -> None:  # noqa: ANN001

    @mcp.tool
    def handover_get(post: str = "") -> dict[str, Any]:
        """Read latest handover pack (read-only): mem.doc handover/<date>-<post>.md."""
        uid = DEFAULT_USER
        pid = (post or "").strip().lower()
        if not pid:
            return {"ok": False, "error": "post required"}
        row = _one("select path, title, body, updated_at from mem.doc "
                   "where user_id=%s and path like 'handover/%%' and path like %s "
                   "order by updated_at desc limit 1",
                   (uid, "%handover/%" + pid + ".md"))
        if not row:
            a = _aggregate(uid, pid)
            if not a.get("ok"):
                return a
            return {"ok": True, "generated": False, "note": "尚无交接包，可调 handover_refresh 生成"}
        return {"ok": True, "generated": True, "path": row["path"],
                "title": row["title"], "body": row["body"],
                "updated_at": str(row["updated_at"])}

    @mcp.tool
    def handover_refresh(post: str = "") -> dict[str, Any]:
        """Generate/replace handover pack for a post (write): aggregates and writes
        mem.doc handover/<YYYYMMDD>-<post>.md, updates ai_roster.handover_doc_path."""
        uid = DEFAULT_USER
        pid = (post or "").strip().lower()
        if not pid:
            return {"ok": False, "error": "post required"}
        a = _aggregate(uid, pid)
        if not a.get("ok"):
            return a
        path = _write_doc(uid, pid, _render(a, pid))
        return {"ok": True, "path": path, "generated": True,
                "sections": ["岗位档案", "当前负责", "未结任务", "待审事项", "关键决策",
                             "近期时间线", "会话来源分布", "下一步建议"],
                "open_tasks": len(a["open_tasks"]),
                "pending_asks": len(a["pending_asks"]),
                "pending_docs": len(a["pending_docs"]),
                "conv_scoped": {c["source"]: c["n"] for c in a["conv_counts"]}}