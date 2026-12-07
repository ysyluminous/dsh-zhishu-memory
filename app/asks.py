"""决策请示台账：五段式请示进看板「等你处理」，用户选 A/B/C/D 或写批注，点确认即入库。

规则口径：
- 五段式（cloud/owner/20261128-68345f4e.md）：决策标题 / 决策描述 / 决策选项 / 选项优缺点 /
  客观推荐选项，缺一段不算交付；一次只发一条，按 priority 大的先发。
- 超时（默认 60 分钟）没人回 → 只挂起（deferred，卡移「需要关注」），AI 转做不需决策的事；
  挂起到期由复提闸门放回「等你处理」（restore_due_asks，随 defer 一并跑，时段外不放行）；
  删数据 / 花钱 / 改行为这类高风险项永不自动执行（挂起不会替你拍板）。
- 拍板双路：面板「等你处理」卡片（只认登录会话）；MCP 工具（用户对任何 AI 说一句也行）。
  答复落 mem.ask，AI 侧用 ask_pending / ask_answer 接盘，确认后进记忆条目。

端点：
    GET  /console/api/asks            列表（状态过滤 + 计数）
    GET  /console/api/asks/detail     单条全文（?id= 或 ?ask_key=）
    GET  /console/api/asks/answers    AI 接盘：已答复、AI 未读的请示
    GET  /console/api/asks/window     时段与优先级口径（该不该催）
    POST /console/api/asks/create     建请示 + 同时开一张看板卡（token）
    POST /console/api/asks/reply      用户拍板（面板，只认登录会话）
    POST /console/api/asks/answer     用户拍板（MCP/脚本，token）
    POST /console/api/asks/ack        AI 标记已接到答复
    POST /console/api/asks/defer      到期挂起 / 延期再提（token）

优先级与时段（用户 2026-11-29 口径，见 app/work_window.py）：
    紧急 30 / 高 20 / 中 15 / 卡点 11 / 阻塞 11 / 低 10，缺省「中」；
    时段 上午9:00-11:30 / 下午14:30-17:30 / 晚上19:00-22:00，倒计时与复提都落在时段内。
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from starlette.requests import Request

from .json_out import SafeJSONResponse as JSONResponse

from .console import _rows
from .config import DEFAULT_USER
from .console_auth import session_from_request
from . import work_window as ww
from .task_board import _exec, _one, audit, create_card, move_card, write_auth

log = logging.getLogger("dsh-zhishu-memory.asks")

_TS = "to_char({col} at time zone 'Asia/Shanghai','YYYY-MM-DD HH24:MI')"
STATUS = ("pending", "answered", "deferred", "cancelled", "expired")
_OPTION_KEYS = ("A", "B", "C", "D", "E", "F")
_TITLE_MAX = 200
_BODY_MAX = 4000
_NOTE_MAX = 2000
_DEFAULT_DUE_MINUTES = 60  # 2026-11-29 改（卡 81 / ask-9 批注「60 分钟不回自动挂起」）：
# 台账实测 10 分钟内 10 条请示全部超时、零答复，10 分钟用户根本来不及回。


def _qs(request: Request, key: str, default: str = "") -> str:
    return (request.query_params.get(key) or default).strip()


def _priority_of(raw: Any) -> int | str:
    """优先级按看板口径收：档位名（紧急/高/中/低/卡点/阻塞）或 0~1000 的数字。

    档位表来自用户 2026-11-29 原话（app/work_window.py）：
    卡点 11 / 阻塞 11 / 紧急 30 / 高 20 / 中 15 / 低 10。缺省按「中」= 15。
    """
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return ww.DEFAULT_PRIORITY
    if isinstance(raw, str) and raw.strip() in ww.PRIORITY_BANDS:
        return ww.PRIORITY_BANDS[raw.strip()]
    try:
        return int(raw)
    except (TypeError, ValueError):
        return "priority 只允许档位名 " + "/".join(ww.PRIORITY_BANDS) + " 或 0~1000 的数字"


def _jtext(value: Any) -> str:
    return json.dumps(value if value is not None else [], ensure_ascii=False)


def _opts_of(row: dict[str, Any]) -> list[Any]:
    opts = row.get("options")
    if isinstance(opts, str):
        try:
            opts = json.loads(opts)
        except json.JSONDecodeError:
            return []
    return opts if isinstance(opts, list) else []


# options 允许两种形态（t-20261202-404336）：
#   ① 对象数组 [{key,label,pros,cons,desc}] —— 面板渲染用，key 取单字母；
#   ② 字符串数组 ["甲","乙"] —— 早期/AI 建的请示，按 A/B/C… 映射成单字母。
# 空/异常形态保底 ["A","B"]，避免文案出现「必填（）」这种空口径。
def _keys_of(row: dict[str, Any]) -> list[str]:
    keys: list[str] = []
    for i, o in enumerate(_opts_of(row)):
        if isinstance(o, dict):
            k = str(o.get("key") or "").strip()[:1]
            if k:
                keys.append(k.upper())
        elif o is not None and str(o).strip():
            keys.append(chr(ord("A") + i))
    return keys or ["A", "B"]


def _opts_view(row: dict[str, Any]) -> list[dict[str, Any]]:
    """给前端的选项视图：字符串数组补 key/label，对象数组原样（保 key 单字母）。"""
    out: list[dict[str, Any]] = []
    for i, o in enumerate(_opts_of(row)):
        if isinstance(o, dict):
            d = dict(o)
            d["key"] = str(d.get("key") or chr(ord("A") + i)).strip()[:1] or chr(ord("A") + i)
            out.append(d)
        elif o is not None and str(o).strip():
            out.append({"key": chr(ord("A") + i), "label": str(o).strip(),
                        "pros": "", "cons": "", "desc": ""})
    return out


# ── 入参清洗：五段式必须齐全（缺段直接拒，不给你补一条空代价的卡）──────────
def clean_ask(body: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    b = body if isinstance(body, dict) else {}
    title = str(b.get("title") or "").strip()
    if not title:
        return None, "title 必填（决策标题）"
    if len(title) > _TITLE_MAX:
        return None, f"title 超过 {_TITLE_MAX} 字"
    desc = str(b.get("body") or b.get("desc") or "").strip()
    if not desc:
        return None, "body 必填（决策描述：来龙去脉 + 影响范围）"
    if len(desc) > _BODY_MAX:
        return None, f"body 超过 {_BODY_MAX} 字"

    raw = b.get("options")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return None, "options 不是合法 JSON 数组"
    if not isinstance(raw, list) or len(raw) < 2:
        return None, "options 至少 2 个选项"
    opts: list[dict[str, Any]] = []
    for i, o in enumerate(raw[: len(_OPTION_KEYS)]):
        o = o if isinstance(o, dict) else {"label": str(o)}
        key = str(o.get("key") or _OPTION_KEYS[i]).strip().upper()[:1]
        if key not in _OPTION_KEYS:
            return None, f"options[{i}].key 只允许 {'/'.join(_OPTION_KEYS)}"
        label = str(o.get("label") or o.get("title") or "").strip()
        if not label:
            return None, f"options[{i}].label 必填（写清改成什么样，不要「方案一」）"
        pros = str(o.get("pros") or o.get("pro") or "").strip()
        cons = str(o.get("cons") or o.get("con") or o.get("cost") or "").strip()
        if not cons:
            return None, f"options[{i}].cons 必填（每个选项都要写代价）"
        opts.append({
            "key": key,
            "label": label[:200],
            "desc": str(o.get("desc") or "").strip()[:1000],
            "pros": pros[:1000],
            "cons": cons[:1000],
        })
    keys = [o["key"] for o in opts]
    if len(set(keys)) != len(keys):
        return None, "options 的 key 不能重复"

    recommend = str(b.get("recommend") or "").strip()
    if not recommend:
        return None, "recommend 必填（末尾给一条明确推荐，不要「都可以，看你」）"
    if len(recommend) > 1000:
        return None, "recommend 超过 1000 字"

    priority = _priority_of(b.get("priority"))
    if isinstance(priority, str):
        return None, priority
    try:
        due_minutes = int(b.get("due_minutes") or _DEFAULT_DUE_MINUTES)
    except (TypeError, ValueError):
        return None, "due_minutes 必须是整数"

    return {
        "title": title,
        "body": desc,
        "options": opts,
        "recommend": recommend,
        "priority": max(0, min(priority, 1000)),
        "due_minutes": max(1, min(due_minutes, 1440)),
        "source": str(b.get("source") or "").strip()[:300],
        "anchor": str(b.get("anchor") or "").strip()[:300],
        "with_card": bool(b.get("with_card", True)),
    }, ""


def ask_key_of(title: str) -> str:
    """稳定业务键：同一条请示重复发不产生两条台账。"""
    return "ask-" + hashlib.md5(title.encode("utf-8")).hexdigest()[:10]


def _due_at(minutes: int) -> tuple[Any, bool, str]:
    """到期时刻：从库里的 now 起算；落在时段外就顺延到下一个时段起点。

    时段外催没有意义（凌晨三点推「需要关注」等于在他不看的屏幕上刷屏），
    所以 60 分钟倒计时只在 上午9:00-11:30 / 下午14:30-17:30 / 晚上19:00-22:00 内跑。
    """
    now_row = _one("select now() as n")
    base = now_row["n"] if now_row else datetime.now(timezone.utc)
    target = ww.to_local(base) + timedelta(minutes=max(1, minutes))
    snapped, moved, band = ww.snap_into_window(target)
    label = snapped.strftime("%m-%d %H:%M")
    return (snapped - ww.TZ_OFFSET).replace(tzinfo=timezone.utc), moved, (
        f"{label}（顺延到{band}）" if moved else label)


# ── 纯逻辑写（HTTP 与 MCP 工具共用）────────────────────────────────────────
def card_detail_of(fields: dict[str, Any]) -> str:
    """五段式整段进卡片正文：用户在看板一屏看全，不用回聊天翻。"""
    return "\n".join(
        [
            f"【决策描述】\n{fields['body']}",
            "【决策选项 · 优缺点】",
            *[
                f"{o['key']}｜{o['label']}\n   收益：{o['pros'] or '—'}\n   代价：{o['cons']}"
                for o in fields["options"]
            ],
            f"【客观推荐】\n{fields['recommend']}",
            "拍板：在详情里选 A/B/C/D，可写批注，点「确认入库」。",
            f"拍板：{fields['due_minutes']} 分钟不回自动挂起，AI 转做不需决策的事。",
        ]
    )


def create_ask(user: str, body: dict[str, Any], actor: str) -> dict[str, Any]:
    fields, err = clean_ask(body)
    if err:
        return {"ok": False, "error": err}
    key = str(body.get("ask_key") or "").strip() or ask_key_of(fields["title"])
    if _one("select id from mem.ask where ask_key = %s", (key,)):
        return {"ok": False, "error": f"ask_key 已存在：{key}（同一条请示不要重复发）"}

    due, moved, due_note = _due_at(fields["due_minutes"])
    row = _one(
        """insert into mem.ask
             (ask_key, title, body, options, recommend, priority, source, anchor,
              status, due_at, created_at, updated_at)
           values (%s,%s,%s,%s::jsonb,%s,%s,%s,%s,'pending',
                   %s::timestamptz, now(), now())
           returning id, ask_key, title, priority, status, due_at""",
        (
            key, fields["title"], fields["body"], _jtext(fields["options"]), fields["recommend"],
            fields["priority"], fields["source"], fields["anchor"], due,
        ),
    )

    card: dict[str, Any] = {"ok": False, "skipped": True}
    if fields["with_card"]:
        card = create_card(
            user,
            {
                "card_key": f"ask-{row['id']}", "kind": "ask", "title": fields["title"],
                "detail": card_detail_of(fields), "col": "waiting", "owner": "owner",
                "source": fields["source"] or "ask", "anchor": fields["anchor"],
            },
            actor,
        )
        if card.get("ok"):
            _exec("update mem.ask set card_id = %s, updated_at = now() where id = %s",
                  (card["row"]["id"], row["id"]))
        else:
            log.warning("请示 %s 建卡失败：%s", key, card.get("error"))

    log.info("请示入库 %s id=%s actor=%s card=%s", key, row["id"], actor,
             card.get("row", {}).get("id"))
    res = {"ok": True, "row": row, "ask_key": key, "card": card}
    if moved:
        res["due_note"] = f"到期时刻顺延到时段起点：{due_note}（时段外不催）"
    # 工作模式分支（t-20261207-63bca4，规则 cloud/owner/20261207-66a66295.md）：
    # free 下登记即走、blocking=false + notify=pending（不阻塞调用方，外发交 M3）；
    # decision 下维持原阻塞语义。只加字段，既有字段名/值一律不动。
    from .work_mode import annotate_ask
    return annotate_ask(res)


def answer_ask(user: str, ident: str, answer_key: str, note: str, actor: str) -> dict[str, Any]:
    ident = (ident or "").strip()
    if not ident:
        return {"ok": False, "error": "ask_key 或 id 必填"}
    ask = _one(
        "select id, ask_key, title, options, status, card_id, answer_key, answer_note "
        "from mem.ask where user_id = %s and (ask_key = %s or id::text = %s)",
        (user, ident, ident),
    )
    if not ask:
        return {"ok": False, "error": f"请示不存在：{ident}"}
    answer_key = (answer_key or "").strip().upper()[:1]
    note = (note or "").strip()
    if len(note) > _NOTE_MAX:
        return {"ok": False, "error": f"批注超过 {_NOTE_MAX} 字"}
    if ask["status"] not in ("pending", "deferred", "expired"):
        # 改选（t-20261202-404336 回归路径③）：已拍过但选项/批注变了 → 允许改票并留痕；
        # 完全相同的重复提交才拒（防抖）。
        prev_key = str(ask.get("answer_key") or "")
        prev_note = str(ask.get("answer_note") or "")
        changed = (prev_key != answer_key) or (prev_note != note)
        if ask["status"] == "answered" and prev_key and changed:
            return _reanswer(user, ask, answer_key, note, actor)
        return {"ok": False, "error": f"这条已是 {ask['status']}，不重复拍板"}
    keys = _keys_of(ask)
    if not answer_key:
        # 只交批注（2026-12-01 用户报「只交批注提示 answer_key 必填」的死按钮）：
        # 不拍板、不改状态，批注追加进 result.notes，请示保持 pending，卡片留在原栏。
        # AI 拉详情（asks_detail 返回 result）和 mem.ask 直读都看得到。
        if not note:
            return {"ok": False, "error": f"answer_key 必填（{'/'.join(keys)}），或写一句批注"}
        _exec(
            """update mem.ask set
                 result = jsonb_set(result, '{notes}',
                   coalesce(result->'notes', '[]'::jsonb) || jsonb_build_array(
                     jsonb_build_object('note', %s::text, 'actor', %s::text,
                       'at', to_char(now() at time zone 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS')))),
                 updated_at = now()
               where id = %s and user_id = %s""",
            (note, actor, ask["id"], user),
        )
        audit(user_id=user, card_id=ask.get("card_id"), card_key=ask["ask_key"], action="note",
              from_col="waiting", to_col="waiting", actor=actor, note=note[:400],
              payload={"ask_key": ask["ask_key"], "ask_id": ask["id"], "note_only": True,
                       "title": (ask.get("title") or "")[:200]})
        row = _one(
            f"""select id, ask_key, title, recommend, status, answer_key, answer_note, answered_by,
                       {_TS.format(col='answered_at')} as answered_at, result, card_id
                from mem.ask where id = %s""",
            (ask["id"],),
        )
        log.info("请示只交批注 %s by %s（未拍板）", ask["ask_key"], actor)
        return {"ok": True, "note_only": True, "row": row}
    if answer_key not in keys:
        return {"ok": False, "error": f"answer_key 只允许 {'/'.join(keys)}"}

    _exec(
        """update mem.ask set
             status = 'answered', answer_key = %s::text, answer_note = %s::text, answered_by = %s::text,
             answered_at = now(), updated_at = now(),
             result = jsonb_set(result, '{answer}',
               jsonb_build_object('key', %s::text, 'note', %s::text, 'actor', %s::text, 'at', now()::text))
           where id = %s and user_id = %s""",
        (answer_key, note, actor, answer_key, note, actor, ask["id"], user),
    )
    row = _one(
        f"""select id, ask_key, title, recommend, status, answer_key, answer_note, answered_by,
                  {_TS.format(col='answered_at')} as answered_at, card_id
           from mem.ask where id = %s""",
        (ask["id"],),
    )
    card = None
    # 拍板本身也要留痕（移卡那条 move 事件只说明卡动了，不说明谁选了什么）
    audit(user_id=user, card_id=ask.get("card_id"), card_key=ask["ask_key"], action="answer",
          from_col="waiting", to_col="done", actor=actor, note=note[:400],
          payload={"ask_key": ask["ask_key"], "ask_id": ask["id"], "answer_key": answer_key,
                   "answer_note": note, "title": (ask.get("title") or "")[:200]})
    if ask.get("card_id"):
        card = move_card(user, {"id": ask["card_id"], "col": "done"}, actor)
    log.info("请示拍板 %s -> %s by %s", ask["ask_key"], answer_key, actor)
    return {"ok": True, "row": row, "card": card}


def _reanswer(user: str, ask: dict[str, Any], answer_key: str, note: str,
              actor: str) -> dict[str, Any]:
    """改选（t-20261202-404336 路径③）：已 answered 的请示换 option/改批注。

    不重复拍板仍受防抖保护（选项与批注都没变才拒）；改选覆盖 answer 并留痕，
    卡片保持在「完成」列。
    """
    keys = _keys_of(ask)
    if answer_key not in keys:
        return {"ok": False, "error": f"answer_key 只允许 {'/'.join(keys)}"}
    prev = {"key": str(ask.get("answer_key") or ""), "note": str(ask.get("answer_note") or "")}
    _exec(
        """update mem.ask set
             answer_key = %s::text, answer_note = %s::text, answered_by = %s::text,
             answered_at = now(), updated_at = now(),
             result = jsonb_set(result, '{answer}',
               jsonb_build_object('key', %s::text, 'note', %s::text, 'actor', %s::text,
                 'at', now()::text, 'changed_from',
                 jsonb_build_object('key', %s::text, 'note', %s::text)))
           where id = %s and user_id = %s""",
        (answer_key, note, actor, answer_key, note, actor,
         prev["key"], prev["note"], ask["id"], user),
    )
    row = _one(
        f"""select id, ask_key, title, recommend, status, answer_key, answer_note, answered_by,
                  {_TS.format(col='answered_at')} as answered_at, card_id
           from mem.ask where id = %s""",
        (ask["id"],),
    )
    audit(user_id=user, card_id=ask.get("card_id"), card_key=ask["ask_key"], action="answer_changed",
          from_col="done", to_col="done", actor=actor, note=note[:400],
          payload={"ask_key": ask["ask_key"], "ask_id": ask["id"], "answer_key": answer_key,
                   "answer_note": note, "changed_from": prev,
                   "title": (ask.get("title") or "")[:200]})
    log.info("请示改选 %s：%s -> %s by %s", ask["ask_key"], prev["key"], answer_key, actor)
    return {"ok": True, "reanswer": True, "changed_from": prev, "row": row}


def ack_ask(user: str, ident: str, note: str) -> dict[str, Any]:
    ident = (ident or "").strip()
    if not ident:
        return {"ok": False, "error": "ask_key 或 id 必填"}
    _exec(
        """update mem.ask set ai_read_at = now(), updated_at = now(),
             result = jsonb_set(result, '{ai}',
               jsonb_build_object('ack_at', now()::text, 'note', %s::text))
           where user_id = %s and (ask_key = %s or id::text = %s)""",
        ((note or "").strip()[:500], user, ident, ident),
    )
    row = _one(
        f"""select id, ask_key, title, status, answer_key, answer_note, card_id,
                  {_TS.format(col='ai_read_at')} as ai_read_at
           from mem.ask where user_id = %s and (ask_key = %s or id::text = %s)""",
        (user, ident, ident),
    )
    if not row:
        return {"ok": False, "error": f"请示不存在：{ident}"}
    # AI 接盘也留痕：看板里能看到这条答复已被 AI 取走
    audit(user_id=user, card_id=row.get("card_id"), card_key=row["ask_key"], action="ack",
          from_col="done", to_col="done", actor="ai", note=(note or "").strip()[:400],
          payload={"ask_key": row["ask_key"], "ask_id": row["id"], "answer_key": row.get("answer_key"),
                   "title": (row.get("title") or "")[:200]})
    return {"ok": True, "row": row}


def restore_gate(local_dt: datetime) -> bool:
    """复提闸门：只有用户在线的时段才把挂起项放回「等你处理」。

    挂起时 deferred_until 已经顺延到时段起点，所以时段外一律不放行——
    凌晨三点到期的请示等到早上 09:00 一起回来，不在他不在的屏幕上刷屏。
    """
    return ww.in_window(local_dt)


def restore_due_asks(user: str, actor: str, at: datetime | None = None) -> tuple[list[int], str]:
    """挂起到期的请示复提（2026-11-29 卡 84 实测 bug：defer 有去无回）。

    deferred 且 deferred_until 已到期 → 恢复 pending、卡回「等你处理」、写一条 restore 事件。
    历史那两次复提（卡 77 / 事件 86、99）是 OpenCode 手工补的，库里从来没有自动路径。
    时段外直接返回空，不恢复也不催。

    at 为注入时钟（自测用，传 UTC）：缺省取库里的 now()，生产调用不传。
    """
    if at is None:
        now_row = _one("select now() as n")
        base = now_row["n"] if now_row else datetime.now(timezone.utc)
    else:
        base = at if at.tzinfo else at.replace(tzinfo=ww.TZ_OFFSET)
    local = ww.to_local(base)
    if not restore_gate(local):
        return [], local.strftime("%m-%d %H:%M")
    rows = _rows(
        f"""select id, ask_key, card_id, priority, title,
                  {_TS.format(col='deferred_until')} as deferred_until
             from mem.ask
            where user_id = %s and status = 'deferred' and deferred_until <= %s::timestamptz
            order by priority desc, deferred_until""",
        (user, base.astimezone(timezone.utc) if base.tzinfo else base),
    )
    if not rows:
        return [], local.strftime("%m-%d %H:%M")

    ids: list[int] = []
    for r in rows:
        row = _one(
            """update mem.ask set
                 status = 'pending', deferred_until = null, updated_at = now()
               where id = %s and status = 'deferred'
               returning id, ask_key""",
            (r["id"],),
        )
        if not row:
            continue
        ids.append(int(r["id"]))
        if r.get("card_id"):
            move_card(user, {"id": r["card_id"], "col": "waiting",
                             "blocked_reason": f"挂起至 {r.get('deferred_until') or '—'} 已到期，复提"},
                      actor)
        audit(user_id=user, card_id=r.get("card_id"), card_key=r["ask_key"], action="restore",
              from_col="attention", to_col="waiting", actor=actor,
              note=f"挂起到期复提（挂起至 {r.get('deferred_until') or '—'}）",
              payload={"ask_key": r["ask_key"], "ask_id": r["id"],
                       "deferred_until": r.get("deferred_until"),
                       "title": (r.get("title") or "")[:200]})
    log.info("请示复提 %s 条 actor=%s", len(ids), actor)
    return ids, local.strftime("%m-%d %H:%M")


def defer_asks(user: str, ident: str, minutes: int, actor: str) -> dict[str, Any]:
    """到期没人回：只挂起，卡移「需要关注」并写卡点，绝不代替用户做动作。

    顺带把上一轮到期的挂起项复提回来（restore_due_asks），挂起这才算真正闭合。
    """
    restored, _stamp = restore_due_asks(user, actor)
    ident = (ident or "").strip()
    if ident:
        rows = _rows(
            "select id, ask_key, card_id from mem.ask where user_id = %s and status = 'pending' "
            "and (ask_key = %s or id::text = %s)",
            (user, ident, ident),
        )
    else:
        rows = _rows(
            "select id, ask_key, card_id from mem.ask "
            "where user_id = %s and status = 'pending' and due_at < now()",
            (user,),
        )
    if not rows:
        return {"ok": True, "deferred": 0, "ids": [], "restored": restored}

    ids = [r["id"] for r in rows]
    due, _moved, _note = _due_at(minutes)
    _exec(
        """update mem.ask set
             status = 'deferred', deferred_until = %s::timestamptz,
             due_at = %s::timestamptz, updated_at = now()
           where id = any(%s::bigint[])""",
        (due, due, ids),
    )
    for r in rows:
        if r.get("card_id"):
            move_card(user, {"id": r["card_id"], "col": "attention",
                             "blocked_reason": f"请示超时没人拍板，挂起到 {_note} 复提"}, actor)
    log.info("请示挂起 %s 条 复提 %s 条 actor=%s", len(ids), len(restored), actor)
    return {"ok": True, "deferred": len(ids), "ids": ids, "restored": restored, "minutes": minutes}


def pending_asks(user: str, limit: int = 10) -> list[dict[str, Any]]:
    """AI 侧：现在有哪些请示等人拍板（按 ROI 排序，只发第一条）。"""
    return _rows(
        f"""
        select id, ask_key, title, priority, status, recommend,
               jsonb_array_length(options) as option_n,
               {_TS.format(col='due_at')} as due_at,
               case when due_at < now() then true else false end as overdue,
               {_TS.format(col='created_at')} as created_at, card_id
        from mem.ask
        where user_id = %s and status in ('pending','deferred')
        order by priority desc, created_at
        limit %s
        """,
        (user, max(1, min(limit, 50))),
    )


def answered_asks(user: str, limit: int = 20) -> list[dict[str, Any]]:
    """AI 侧：用户已拍板、AI 还没接盘的答复（含五段原文，直接照此执行并写回记忆）。"""
    rows = _rows(
        f"""
        select id, ask_key, title, body, options, recommend, answer_key, answer_note,
               answered_by, {_TS.format(col='answered_at')} as answered_at, card_id, result
        from mem.ask
        where user_id = %s and status = 'answered'
          and (ai_read_at is null or ai_read_at < answered_at)
        order by answered_at desc
        limit %s
        """,
        (user, max(1, min(limit, 100))),
    )
    for r in rows:
        r["options"] = _opts_view(r)
    return rows


# ── HTTP 端点 ───────────────────────────────────────────────────────────────
def asks_list(request: Request) -> JSONResponse:
    status = _qs(request, "status")
    if status and status not in STATUS:
        return JSONResponse({"ok": False, "error": f"status 只允许 {'/'.join(STATUS)}"}, status_code=400)
    limit = min(int(_qs(request, "limit", "50") or 50), 200)
    offset = max(int(_qs(request, "offset", "0") or 0), 0)

    where = ["user_id = %s"]
    params: list[Any] = [DEFAULT_USER]
    if status:
        where.append("status = %s")
        params.append(status)
    wsql = " and ".join(where)

    total = _one(f"select count(*) as n from mem.ask where {wsql}", tuple(params)) or {"n": 0}
    rows = _rows(
        f"""
        select id, ask_key, title, priority, status, recommend,
               jsonb_array_length(options) as option_n,
               answer_key, left(answer_note, 120) as answer_note, answered_by,
               {_TS.format(col='answered_at')} as answered_at,
               {_TS.format(col='due_at')} as due_at,
               case when due_at < now() and status = 'pending' then true else false end as overdue,
               {_TS.format(col='created_at')} as created_at, card_id
        from mem.ask
        where {wsql}
        order by (status = 'pending') desc, priority desc, created_at desc
        limit %s offset %s
        """,
        (*params, limit, offset),
    )
    counts = _rows(
        "select status, count(*) as n from mem.ask where user_id = %s group by 1 order by 1",
        (DEFAULT_USER,),
    )
    return JSONResponse({"ok": True, "total": total["n"], "rows": rows, "counts": counts})


def asks_detail(request: Request) -> JSONResponse:
    # 看板卡详情抽屉按 card_id 取（卡片只有 id，没有 ask_key）
    ident = _qs(request, "ask_key") or _qs(request, "id")
    card_id = _qs(request, "card_id")
    if not ident and not card_id:
        return JSONResponse({"ok": False, "error": "ask_key / id / card_id 必填其一"}, status_code=400)
    row = _one(
        f"""
        select id, ask_key, title, body, options, recommend, priority, source, anchor,
               status, answer_key, answer_note, answered_by,
               {_TS.format(col='answered_at')} as answered_at,
               {_TS.format(col='due_at')} as due_at, {_TS.format(col='deferred_until')} as deferred_until,
               case when due_at < now() and status = 'pending' then true else false end as overdue,
               ai_read_at, result, card_id,
               {_TS.format(col='created_at')} as created_at,
               {_TS.format(col='updated_at')} as updated_at
        from mem.ask
        where user_id = %s
          and (ask_key = %s or id::text = %s or card_id::text = %s)
        order by updated_at desc limit 1
        """,
        (DEFAULT_USER, ident, ident, card_id),
    )
    if not row:
        return JSONResponse({"ok": False, "error": f"请示不存在：{ident or f'card {card_id}'}"}, status_code=404)
    row["options"] = _opts_view(row)
    return JSONResponse({"ok": True, "row": row})


def asks_answers(request: Request) -> JSONResponse:
    limit = min(int(_qs(request, "limit", "20") or 20), 100)
    rows = answered_asks(DEFAULT_USER, limit)
    return JSONResponse({"ok": True, "total": len(rows), "rows": rows})


def token_hint(request: Request) -> str:
    """只留令牌指纹，绝不落明文（口径同 task_board.py 顶注）。"""
    raw = (request.headers.get("x-review-token") or "").strip()
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:8] if raw else "token"


async def _body(request: Request) -> tuple[dict[str, Any] | None, JSONResponse | None]:
    try:
        data = await request.json()
    except (json.JSONDecodeError, ValueError):
        return None, JSONResponse({"ok": False, "error": "请求体不是合法 JSON"}, status_code=400)
    if not isinstance(data, dict):
        return None, JSONResponse({"ok": False, "error": "请求体不是 JSON 对象"}, status_code=400)
    return data, None


async def asks_create(request: Request) -> JSONResponse:
    ok, err = write_auth(request)
    if not ok:
        return JSONResponse({"ok": False, "error": f"需要登录会话或 x-review-token（{err}）"}, status_code=401)
    body, bad = await _body(request)
    if bad:
        return bad
    res = create_ask(DEFAULT_USER, body, "api")
    if not res.get("ok"):
        return JSONResponse({"ok": False, "error": res["error"]}, status_code=400)
    return JSONResponse(res, status_code=201)


async def asks_reply(request: Request) -> JSONResponse:
    """面板拍板：只认登录会话（页面不带令牌）。"""
    session = session_from_request(request)
    if not session:
        return JSONResponse({"ok": False, "error": "拍板只认登录会话，请重新登录"}, status_code=401)
    body, bad = await _body(request)
    if bad:
        return bad
    res = answer_ask(
        DEFAULT_USER,
        str(body.get("ask_key") or body.get("id") or ""),
        str(body.get("answer_key") or body.get("key") or ""),
        str(body.get("answer_note") or body.get("note") or ""),
        f"page:{session.get('user') or 'owner'}",
    )
    if not res.get("ok"):
        code = 409 if "不重复拍板" in res["error"] else 400
        if "不存在" in res["error"]:
            code = 404
        return JSONResponse({"ok": False, "error": res["error"]}, status_code=code)
    return JSONResponse(res)


async def asks_answer(request: Request) -> JSONResponse:
    """用户从 MCP / 脚本侧拍板。"""
    ok, err = write_auth(request)
    if not ok:
        return JSONResponse({"ok": False, "error": f"需要登录会话或 x-review-token（{err}）"}, status_code=401)
    body, bad = await _body(request)
    if bad:
        return bad
    res = answer_ask(
        DEFAULT_USER,
        str(body.get("ask_key") or body.get("id") or ""),
        str(body.get("answer_key") or body.get("key") or ""),
        str(body.get("answer_note") or body.get("note") or ""),
        f"token:{token_hint(request)}",
    )
    if not res.get("ok"):
        code = 409 if "不重复拍板" in res["error"] else 400
        if "不存在" in res["error"]:
            code = 404
        return JSONResponse({"ok": False, "error": res["error"]}, status_code=code)
    return JSONResponse(res)


async def asks_ack(request: Request) -> JSONResponse:
    ok, err = write_auth(request)
    if not ok:
        return JSONResponse({"ok": False, "error": f"需要登录会话或 x-review-token（{err}）"}, status_code=401)
    body, bad = await _body(request)
    if bad:
        return bad
    res = ack_ask(DEFAULT_USER, str(body.get("ask_key") or body.get("id") or ""),
                  str(body.get("note") or ""))
    if not res.get("ok"):
        code = 404 if "不存在" in res["error"] else 400
        return JSONResponse({"ok": False, "error": res["error"]}, status_code=code)
    return JSONResponse(res)


async def asks_defer(request: Request) -> JSONResponse:
    ok, err = write_auth(request)
    if not ok:
        return JSONResponse({"ok": False, "error": f"需要登录会话或 x-review-token（{err}）"}, status_code=401)
    body, bad = await _body(request)
    if bad:
        return bad
    try:
        minutes = int(body.get("minutes") or 60)
    except (TypeError, ValueError):
        return JSONResponse({"ok": False, "error": "minutes 必须是整数"}, status_code=400)
    res = defer_asks(DEFAULT_USER, str(body.get("ask_key") or body.get("id") or ""),
                     max(1, min(minutes, 1440)), "api")
    return JSONResponse(res)


def asks_window(request: Request) -> JSONResponse:  # noqa: ARG001
    """看板时段与优先级口径（AI 催事前先问这句：现在该不该催）。"""
    return JSONResponse({"ok": True, **ww.window_status(datetime.now(timezone.utc)),
                         "priority_bands": ww.PRIORITY_BANDS})


def register_asks(mcp) -> None:  # noqa: ANN001
    mcp.custom_route("/console/api/asks", methods=["GET"])(asks_list)
    mcp.custom_route("/console/api/asks/detail", methods=["GET"])(asks_detail)
    mcp.custom_route("/console/api/asks/answers", methods=["GET"])(asks_answers)
    mcp.custom_route("/console/api/asks/window", methods=["GET"])(asks_window)
    mcp.custom_route("/console/api/asks/create", methods=["POST"])(asks_create)
    mcp.custom_route("/console/api/asks/reply", methods=["POST"])(asks_reply)
    mcp.custom_route("/console/api/asks/answer", methods=["POST"])(asks_answer)
    mcp.custom_route("/console/api/asks/ack", methods=["POST"])(asks_ack)
    mcp.custom_route("/console/api/asks/defer", methods=["POST"])(asks_defer)


def register_asks_tools(mcp, need_user) -> None:  # noqa: ANN001
    """MCP 侧的请示工具：AI 发请示、用户口头拍板、AI 接盘答复。

    need_user 由 app/mcp_server.py 传入（`_need_user`），沿用 API key 认人的口径。
    """

    @mcp.tool
    def ask(title: str, body: str, options: str, recommend: str, priority: str = "中",
            due_minutes: int = _DEFAULT_DUE_MINUTES, source: str = "", anchor: str = "") -> dict[str, Any]:
        """向上请示（五段式，强制）：建一条待拍板请示，同时在看板「等你处理」开卡。

        格式硬要求（cloud/owner/20261128-68345f4e.md）：title=决策标题（通俗一句话）、
        body=决策描述（来龙去脉 + 影响范围：只影响这一处，还是定下以后同类的默认做法）、
        options=选项数组（JSON 字符串，2~6 项，每项 {"key":"A","label":"改成什么样",
        "desc":"","pros":"收益","cons":"代价"}，缺代价的直接拒收）、recommend=客观推荐+理由。
        priority 用用户看板的档位名：紧急30 / 高20 / 中15 / 低10 / 卡点11 / 阻塞11
        （用户 2026-11-29 口径，app/work_window.py），也可给 0~1000 的数字，缺省「中」。
        一次只发一条：pending 里 priority 大的先呈报，其余压着别发。
        due_minutes 默认 60：到点用户没回，只挂起（ask_defer），AI 转做不需决策的事；
        倒计时只在时段内跑（上午9:00-11:30 / 下午14:30-17:30 / 晚上19:00-22:00），
        时段外自动顺延到下一个时段起点，凌晨不催；
        删数据 / 花钱 / 改行为这类高风险项永不自动执行。
        用户在看板选 A/B/C/D 或写批注，点「确认入库」；之后你用 ask_answers 接到答复。
        """
        user = need_user()
        return create_ask(user["id"], {
            "title": title, "body": body, "options": options, "recommend": recommend,
            "priority": priority, "due_minutes": due_minutes, "source": source, "anchor": anchor,
        }, "mcp")

    @mcp.tool
    def ask_pending(limit: int = 10) -> dict[str, Any]:
        """现在有哪些请示在等用户拍板（按 priority 排序）。发新请示前先看这个，别叠加。"""
        user = need_user()
        rows = pending_asks(user["id"], limit)
        return {"ok": True, "total": len(rows), "rows": rows,
                "window": ww.window_status(datetime.now(timezone.utc)),
                "note": "一次只呈报第一条；其余等这条拍板后再发。overdue=true 表示已过 due_at，"
                        "先 ask_defer 挂起，转做不需决策的事。"
                        "window.in_window=false 时不要催，等到 next_start 再提。"}

    @mcp.tool
    def ask_answers(limit: int = 20) -> dict[str, Any]:
        """接盘用户的答复：已拍板、你还没读过的请示（含五段原文 + 选项 + 批注）。

        读到就照它执行，执行完用 remember(kind=decision) 写回结论（正文带 ask_key 出处），
        然后 ask_ack 标记已接盘，台账才算闭合。
        """
        user = need_user()
        rows = answered_asks(user["id"], limit)
        return {"ok": True, "total": len(rows), "rows": rows}

    @mcp.tool
    def ask_answer(ask_key: str, answer_key: str = "", answer_note: str = "") -> dict[str, Any]:
        """用户拍板（不打开面板时口头说一句也算）：answer_key 取 A/B/C/D，answer_note 是批注。

        拍板即入库：请示置 answered，看板卡移「完成」并留痕。已拍过的不重复拍。
        answer_key 留空 + 写批注 = 只交批注（不拍板，请示保持 pending，批注进 result.notes）
        ——与面板「只交批注」按钮同口径（t-20261202-404336）。
        """
        user = need_user()
        return answer_ask(user["id"], ask_key, answer_key, answer_note, "mcp")

    @mcp.tool
    def ask_ack(ask_key: str, note: str = "") -> dict[str, Any]:
        """标记「AI 已接到这条答复」，避免下轮重复接盘。note 写你打算怎么走这条决策。"""
        user = need_user()
        return ack_ask(user["id"], ask_key, note)

    @mcp.tool
    def ask_defer(ask_key: str = "", minutes: int = 60) -> dict[str, Any]:
        """超时挂起：ask_key 留空时挂起所有已过 due_at 的 pending，卡移「需要关注」并写卡点。

        只挂起、不代做动作。复提时刻自动顺延到下一个时段起点（时段外不催）。
        本调用顺带复提：上一轮挂起且 deferred_until 已到期的请示恢复 pending、卡回「等你处理」、
        写 restore 事件；返回体的 restored 就是这一批 id（时段外恒为空）。
        """
        user = need_user()
        return defer_asks(user["id"], ask_key, minutes, "mcp")

    @mcp.tool
    def ask_window() -> dict[str, Any]:
        """用户的时段与优先级口径：现在在不在时段内、下一段几点开始、档位表。

        催拍板前先看这条：in_window=false 就别催，等到 next_start；
        priority 用 紧急30 / 高20 / 中15 / 低10 / 卡点11 / 阻塞11。
        """
        return {"ok": True, **ww.window_status(datetime.now(timezone.utc)),
                "priority_bands": ww.PRIORITY_BANDS,
                "note": "时段：上午9:00-11:30 / 下午14:30-17:30 / 晚上19:00-22:00（Asia/Shanghai）"}

    @mcp.tool
    def ask_register(title: str, body: str, options_json: str, recommend: str,
                     priority: str = "中", due_minutes: int = _DEFAULT_DUE_MINUTES,
                     source: str = "", anchor: str = "") -> dict[str, Any]:
        """登记一条请示（同 ask，五段式；MCP 直调版，options 传 JSON 字符串）。

        与 ask 工具同链路：建 mem.ask 台账 + 看板「等你处理」开卡；
        priority/due_minutes/source/anchor 同 ask。重复 title 会命中稳定 ask_key
        去重（同一条请示不要重复发）。
        """
        user = need_user()
        return create_ask(user["id"], {
            "title": title, "body": body, "options": options_json, "recommend": recommend,
            "priority": priority, "due_minutes": due_minutes, "source": source, "anchor": anchor,
        }, "mcp")

    @mcp.tool
    def ask_list(status: str = "", limit: int = 50) -> dict[str, Any]:
        """请示台账列表（只读）：status 过滤 pending/answered/deferred/expired，留空=全部。"""
        user = need_user()
        if status and status not in STATUS:
            return {"ok": False, "error": f"status 只允许 {'/'.join(STATUS)}"}
        lim = max(1, min(int(limit), 200))
        where = ["user_id = %s"]
        params: list[Any] = [user["id"]]
        if status:
            where.append("status = %s")
            params.append(status)
        wsql = " and ".join(where)
        total = _one(f"select count(*) as n from mem.ask where {wsql}", tuple(params)) or {"n": 0}
        rows = _rows(
            f"""
            select id, ask_key, title, priority, status, recommend,
                   jsonb_array_length(options) as option_n,
                   answer_key, left(answer_note, 120) as answer_note, answered_by,
                   {_TS.format(col='answered_at')} as answered_at,
                   {_TS.format(col='due_at')} as due_at,
                   case when due_at < now() and status = 'pending' then true else false end as overdue,
                   {_TS.format(col='created_at')} as created_at, card_id
            from mem.ask
            where {wsql}
            order by (status = 'pending') desc, priority desc, created_at desc
            limit %s
            """,
            (*params, lim),
        )
        return {"ok": True, "total": total["n"], "rows": rows}

    @mcp.tool
    def ask_detail(ask_key: str = "", ask_id: str = "") -> dict[str, Any]:
        """单条请示全文（只读）：ask_key 或 ask_id 给一个。"""
        user = need_user()
        ident = (ask_key or ask_id or "").strip()
        if not ident:
            return {"ok": False, "error": "ask_key 或 ask_id 必填其一"}
        row = _one(
            f"""
            select id, ask_key, title, body, options, recommend, priority, source, anchor,
                   status, answer_key, answer_note, answered_by,
                   {_TS.format(col='answered_at')} as answered_at,
                   {_TS.format(col='due_at')} as due_at, {_TS.format(col='deferred_until')} as deferred_until,
                   case when due_at < now() and status = 'pending' then true else false end as overdue,
                   ai_read_at, result, card_id,
                   {_TS.format(col='created_at')} as created_at,
                   {_TS.format(col='updated_at')} as updated_at
            from mem.ask
            where user_id = %s
              and (ask_key = %s or id::text = %s)
            order by updated_at desc limit 1
            """,
            (user["id"], ident, ident),
        )
        if not row:
            return {"ok": False, "error": f"请示不存在：{ident}"}
        row["options"] = _opts_view(row)
        return {"ok": True, "row": row}

