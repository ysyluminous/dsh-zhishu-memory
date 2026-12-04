"""回收站（每日复盘）：待删候选汇总 / 还原 / 彻底删除（软删可回滚，物理删需二次确认 + 审计）。

口径（2026-12-03，t-20261202-a8ddbf）：
- 只复用既有基础设施，不另起平行机制：
  - 软删/还原：沿用 supersede.py（append-only JSONL，检索面隐藏、按 id 原文仍可取）
    + mem.item_state（通用状态台账，doc/conv/prompt 三类的 state）；
  - 彻底删除：写 mem.tombstone 留痕（外部系统已删的凭证）+ 审计走 task_board.audit
    → mem.task_event（操作人/时间/对象全留痕）。
- 候选扫描只读、可重复跑；返回候选不代表已删。
- 硬删红线：必须先软删成功、且调用方 reason 含「确认彻底删除」，否则拒绝。
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from .config import DEFAULT_USER
from .supersede import add as _sup_add, revive as _sup_revive, by as _sup_by
from . import task_board as _tb

# 噪声前缀：自建自测会话（selftest / hooktest / ping-pong 之类），不算真实工作会话。
NOISE_PREFIX = re.compile(r"(?i)(selftest|hooktest|\bping\b|\bpong\b|^test[-_])")
KEEP_DAYS_DEFAULT = 7


def _conn():
    from .console import _conn as _c_conn
    from .config import MEM_DSN
    return _c_conn(MEM_DSN)


def _rows(sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute(sql, params)
            cols = [d.name for d in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]


def _one(sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    got = _rows(sql, params)
    return got[0] if got else None


def _exec(sql: str, params: tuple[Any, ...] = ()) -> None:
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute(sql, params)
        c.commit()


def scan(kind: str = "all", keep_days: int = KEEP_DAYS_DEFAULT,
         limit: int = 500, user_id: str | None = None) -> dict[str, Any]:
    """只读扫描待删候选。kind: all|conv_empty|conv_stale|doc_blank|log_expired。"""
    uid = user_id or DEFAULT_USER
    lim = max(1, min(int(limit), 2000))
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max(1, int(keep_days))))
    items: list[dict[str, Any]] = []

    def want(k: str) -> bool:
        return kind in ("all", k)

    if want("conv_empty") or want("conv_stale"):
        rows = _rows(
            "select id, source, title, message_count, snippet, updated_at "
            "from mem.conv where user_id=%s order by message_count asc, updated_at asc limit %s",
            (uid, lim * 2),
        )
        for r in rows:
            cnt = int(r.get("message_count") or 0)
            text = f"{r.get('title') or ''} {r.get('snippet') or ''}".strip()
            upd = r.get("updated_at")
            stale = False
            if upd is not None:
                try:
                    stale = upd < cutoff
                except Exception:  # noqa: BLE001
                    stale = False
            noisy = bool(NOISE_PREFIX.search(r.get("id") or "")) or bool(
                NOISE_PREFIX.search(text[:64]))
            if cnt == 0 and noisy:
                items.append({"kind": "conv_empty", "subject_type": "conv",
                              "subject_id": r["id"], "reason": "空会话（0 条消息）/自测噪声",
                              "meta": {"source": r.get("source"), "message_count": cnt,
                                       "updated_at": str(upd)}})
            elif want("conv_stale") and stale and cnt <= 2:
                items.append({"kind": "conv_stale", "subject_type": "conv",
                              "subject_id": r["id"],
                              "reason": f"过期无效会话（{cnt} 条 / {keep_days} 天未更新）",
                              "meta": {"source": r.get("source"), "message_count": cnt,
                                       "updated_at": str(upd)}})

    if want("doc_blank"):
        rows = _rows(
            "select path, kind, length(btrim(coalesce(body,''))) n, updated_at "
            "from mem.doc where user_id=%s order by n asc limit %s",
            (uid, lim),
        )
        for r in rows:
            n = int(r.get("n") or 0)
            if n < 20:
                items.append({"kind": "doc_blank", "subject_type": "doc",
                              "subject_id": r["path"],
                              "reason": f"空白/占位文档（正文 {n} 字）",
                              "meta": {"doc_kind": r.get("kind"),
                                       "updated_at": str(r.get("updated_at"))}})

    if want("log_expired"):
        row = _one("select count(*) c from mem.task_run_log where started_at < %s",
                   (cutoff,))
        items.append({"kind": "log_expired", "subject_type": "task_run_log",
                      "subject_id": "*",
                      "reason": f"过期执行日志（> {keep_days} 天，只读统计）",
                      "meta": {"count": int((row or {}).get("c") or 0),
                               "destructive_ready": False}})
        row = _one("select count(*) c from mem.gate_log where created_at < %s", (cutoff,))
        items.append({"kind": "log_expired", "subject_type": "gate_log",
                      "subject_id": "*",
                      "reason": f"过期门控日志（> {keep_days} 天，只读统计）",
                      "meta": {"count": int((row or {}).get("c") or 0),
                               "destructive_ready": False}})

    counts: dict[str, int] = {}
    for it in items:
        counts[it["kind"]] = counts.get(it["kind"], 0) + 1
    return {"ok": True, "total": len(items), "counts": counts,
            "keep_days": keep_days, "items": items[:lim],
            "scanned": {"conv": want("conv_empty") or want("conv_stale"),
                        "doc": want("doc_blank"), "log": want("log_expired")}}


def _set_conv_state(subject_id: str, state: str, reason: str, by: str) -> None:
    """直接写 mem.item_state（回收站口径）。

    注意：sessions.set_state 的状态机是 unclassified→classified→reviewed→merged，
    没有 stale/new，且带跳级校验；回收站是「隐藏/恢复」语义，不能复用那套状态机
    （否则会被拒或写错状态）。这里直接落 item_state.conv（DB 权威源），
    同时不破坏 sessions 文件层回退。
    """
    _exec(
        "insert into mem.item_state(subject_type, subject_id, state, reason, changed_by) "
        "values ('conv', %s, %s, %s, %s) "
        "on conflict (subject_type, subject_id) do update "
        "set state=excluded.state, reason=excluded.reason, "
        "changed_by=excluded.changed_by, changed_at=now()",
        (subject_id, state, (reason or "")[:200], by or "auto"))


def soft_delete(subject_type: str, subject_id: str, reason: str,
                actor: str = "", user_id: str | None = None) -> dict[str, Any]:
    """软删（可回滚）：doc → supersede 登记（检索面隐藏）；conv → item_state=stale。"""
    uid = user_id or DEFAULT_USER
    who = actor or uid
    reason = (reason or "").strip()
    if not reason:
        return {"ok": False, "error": "reason 必填（删除理由要留痕）"}
    if subject_type == "doc":
        rec = _sup_add(subject_id, "trash:" + datetime.now(timezone.utc).strftime("%Y%m%d"),
                       reason, who)
        _tb.audit(user_id=uid, card_key="", action="trash_soft", actor=who,
                  note=f"{subject_id} :: {reason}"[:400],
                  payload={"subject_type": subject_type, "subject_id": subject_id})
        return {"ok": True, "restorable": True, "action": "supersede", "void": rec}
    if subject_type == "conv":
        _set_conv_state(subject_id, "stale", reason, who)
        _tb.audit(user_id=uid, card_key="", action="trash_soft", actor=who,
                  note=f"{subject_id} :: {reason}"[:400],
                  payload={"subject_type": subject_type, "subject_id": subject_id})
        return {"ok": True, "restorable": True, "action": "item_state:stale"}
    return {"ok": False, "error": f"不支持的软删类型：{subject_type}"}


def restore(subject_type: str, subject_id: str,
            actor: str = "", user_id: str | None = None) -> dict[str, Any]:
    """还原软删项。"""
    uid = user_id or DEFAULT_USER
    who = actor or uid
    if subject_type == "doc":
        rec = _sup_revive(subject_id, who)
        _tb.audit(user_id=uid, card_key="", action="trash_restore", actor=who,
                  note=subject_id[:400], payload={"subject_type": subject_type,
                                                  "subject_id": subject_id})
        return {"ok": True, "action": "supersede:revive", "void": rec}
    if subject_type == "conv":
        _set_conv_state(subject_id, "new", "回收站还原", who)
        _tb.audit(user_id=uid, card_key="", action="trash_restore", actor=who,
                  note=subject_id[:400], payload={"subject_type": subject_type,
                                                  "subject_id": subject_id})
        return {"ok": True, "action": "item_state:new"}
    return {"ok": False, "error": f"不支持的还原类型：{subject_type}"}


def _is_traced(subject_type: str, subject_id: str) -> bool:
    """软删痕迹检查：doc 看 supersede；conv 看 item_state。"""
    if subject_type == "doc":
        return _sup_by(subject_id) is not None
    if subject_type == "conv":
        r = _one("select state from mem.item_state where subject_type='conv' "
                 "and subject_id=%s", (subject_id,))
        return bool(r)
    return False


def hard_delete(subject_type: str, subject_id: str, reason: str,
                actor: str = "", confirm: bool = False,
                user_id: str | None = None) -> dict[str, Any]:
    """彻底删除（不可逆）：必须 confirm=True 且 reason 含「确认彻底删除」。
    先校验软删痕迹，再物理删；同时写 mem.tombstone 与 mem.task_event 审计。"""
    uid = user_id or DEFAULT_USER
    who = actor or uid
    reason = (reason or "").strip()
    if not confirm:
        return {"ok": False, "error": "缺少二次确认：confirm=true 才允许彻底删除"}
    if "确认彻底删除" not in reason:
        return {"ok": False, "error": "reason 必须含「确认彻底删除」字样（防误删）"}
    if not _is_traced(subject_type, subject_id):
        return {"ok": False, "error": "未找到软删痕迹：请先软删再彻底删除（禁止裸删）"}

    if subject_type == "doc":
        _exec("delete from mem.doc where path=%s and user_id=%s", (subject_id, uid))
        note = f"{subject_id} :: {reason}"[:400]
    elif subject_type == "conv":
        _exec("delete from mem.conv_message where conversation_id=%s", (subject_id,))
        _exec("delete from mem.conv where id=%s and user_id=%s", (subject_id, uid))
        note = f"{subject_id} :: {reason}"[:400]
    else:
        return {"ok": False, "error": f"不支持的彻底删除类型：{subject_type}"}

    fingerprint = f"{subject_type}:{subject_id}"
    _exec(
        "insert into mem.tombstone(content_hash, source, external_id, purged_at, note) "
        "values (%s,%s,%s,now(),%s) on conflict (content_hash) do update "
        "set purged_at=now(), note=excluded.note",
        (fingerprint, subject_type, subject_id, note))
    _tb.audit(user_id=uid, card_key="", action="trash_hard", actor=who,
              note=note, payload={"subject_type": subject_type, "subject_id": subject_id,
                                  "hard": True, "tombstone": fingerprint})
    return {"ok": True, "hard": True, "subject_id": subject_id,
            "note": "已彻底删除并写 mem.tombstone + 审计（不可恢复）"}
