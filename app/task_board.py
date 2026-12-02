"""任务看板：`mem.task_board` 读写 + `/console/api/tasks*` 三个端点。

为什么单独一个模块（2026-11-28 用户定）：
- 看板的卡片不是 `mem.task`（外部定时任务注册表）、不是 `mem.queue_item`（摄取队列）、
  也不是 `mem.todo`（0 行，真待办写在远程 `growth.time_entry(kind='task')`），
  复用哪一张都会把别人的语义搅浑，所以新建 `mem.task_board` 一张表（批红见
  `cloud/owner/pending/20261128-4d93d0ea.md`）。
- 看板五栏：running 运行中 / waiting 等你处理 / attention 需要关注 / review 待验收 / done 完成
  （2026-11-30 M1 加 review，底稿 docs/ops/board-taxonomy-20261129.md 第六节）；
  `plan` 是右上角「添加计划」的落点，前端单独显示成横条，不当第六栏。
- 一张卡 = 一个最小点。审计的 25 张工单拆成「先确认 + 再执行」，加未闭合项、
  待审条目、独立小点，共约 70 张（`tools/seed_task_board.py` 灌）。

鉴权口径（用户 2026-11-28 批红之②，2026-11-29 改）：
- GET 与现 7 页一致**无鉴权**：41012/41013 只绑 127.0.0.1，页面读卡片不是攻击面。
- 写端点两条路：**登录会话 cookie**（浏览器）或 `x-review-token`（MCP 工具 / 脚本）。
  2026-11-29 用户定「登录了就能做，页面不再问令牌」，所以面板这条路认 cookie，
  cookie 的验签由 `app/console_auth.py` 的 ConsoleAuthMiddleware 完成（`/console/api/*` 全在里面），
  本模块再自己认一次 cookie，是为了让「没登录」在这里留下明确的 401 审计行，而不只是被中间件挡掉。
- MCP 工具和脚本没有 cookie，令牌这条**保留不动**，值只在 `docker/.env`，
  不进代码、不进聊天、不进 git，代码里只读 `config.REVIEW_TOKEN`。
- 两条路都没有时写端点一律 401（fail-closed）。

审计口径：console 路径历史上**不写** `logs/auth-events.jsonl`（`app/service.py:36` 那套只覆盖
带 key 的 MCP/HTTP 面），所以看板的每次写都往 `mem.task_event` 落一行，含被拒的写
（action=auth_fail）。行内只记 actor / 栏位变化 / 走了哪条鉴权路（会话还是令牌）及其长度，
**永不记口令、令牌、cookie 的值**。
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
from typing import Any

from starlette.requests import Request

# Decimal / datetime 原样进响应不 500：统一出口（app/json_out.py）。
from .json_out import SafeJSONResponse as JSONResponse

from .config import DB_LABEL, DEFAULT_USER, MEM_DSN, REVIEW_TOKEN, SERVICE_ENV
# 登录会话与令牌两条鉴权路都在 console_auth 里，不在这里重造（2026-11-29）。
from .console_auth import session_from_request, token_ok as console_token_ok
from .service import _conn

COLS = ("running", "waiting", "attention", "review", "done", "plan")
BOARD_COLS = ("running", "waiting", "attention", "review", "done")
# ask = 决策请示卡（2026-11-29 用户定：请示进「等你处理」，选 A/B/C/D 或批注后确认入库）
KINDS = ("task", "plan", "ask")
OWNERS = ("owner", "ai")
# gate = 「在等人做什么动作」（2026-11-30 M1，底稿 docs/ops/board-taxonomy-20261129.md 第三节）。
# 以前拍板 / 授权 / 验收 / 知会全被压成 col='waiting' + 一句 blocked_reason 文案，看板里
# 既没有选项也没有验收标准；M1 把它钉进数据结构，视图是 gate 的派生结果，不新增一份数据。
GATES = ("none", "decide", "approve", "accept", "info")
GATE_LABELS = {
    "none": "没人等",
    "decide": "拍板",
    "approve": "授权",
    "accept": "验收",
    "info": "知会",
}
BATCHES = ("A", "B", "C", "D", "E", "F", "board")
COL_LABELS = {
    "running": "运行中",
    "waiting": "等你处理",
    "attention": "需要关注",
    "review": "待验收",
    "done": "完成",
    "plan": "计划",
}
_WO_RE = re.compile(r"^WO-[A-F]\d{1,3}$")
_TITLE_MAX = 200
_DETAIL_MAX = 4000
_CRITERIA_MAX = 20          # 验收标准最多 20 条，多了就是没在写验收标准
_CRITERIA_ITEM_MAX = 200


# ── 数据库薄封装：只碰 task_board / task_event / v_task_board_col ──────────
def _rows(sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(sql, params)
            cols = [d.name for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]


def _one(sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    got = _rows(sql, params)
    return got[0] if got else None


def _exec(sql: str, params: tuple[Any, ...] = ()) -> int:
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(sql, params)
            n = cur.rowcount
        c.commit()
    return n


# 看板栏位 → item_state 通用台账状态（第 ④ 步接入，2026-11-30）。
# 看板 col 是业务取值，不进 item_state 主表；这里只把「卡片当前处于什么阶段」
# 翻译成台账状态，产出用 output 指回 task_board.id，不复制正文。
# board_card 的状态集沿用 conv 链：new→extracted(已挂结论)→queued(待你处理)→done。
_BOARD_COL_TO_STATE = {
    "plan":     "new",
    "running":  "queued",
    "waiting":  "queued",
    "attention":"queued",
    "review":   "queued",
    "done":     "done",
}


def _sync_item_state(subject_type: str, subject_id: str, state: str,
                     output_id: str = "", reason: str = "", by: str = "board") -> None:
    """把看板/队列的状态推进同步进 mem.item_state（失败只告警，不阻断主流程）。

    这是「重复抽取拦截」的最后一环：看板卡与队列条目一旦创建/移动，台账里就
    留下对应行，抽取前反查 item_state 即可知道这条素材有没有被处理过。
    """
    try:
        _exec(
            """insert into mem.item_state
                 (subject_type, subject_id, state, output_type, output_id, reason, changed_by)
               values (%s,%s,%s,%s,%s,%s,%s)
               on conflict (subject_type, subject_id) do update
                 set state = excluded.state,
                     output_type = coalesce(excluded.output_type, mem.item_state.output_type),
                     output_id = coalesce(nullif(excluded.output_id,''), mem.item_state.output_id),
                     reason = case when excluded.reason = '' then mem.item_state.reason
                                   else excluded.reason end,
                     changed_by = excluded.changed_by,
                     changed_at = now()""",
            (subject_type, subject_id, state, "task_board" if output_id else "none",
             output_id, reason[:200], by),
        )
    except Exception as exc:  # noqa: BLE001 —— 台账同步失败不能阻断看板写入
        print(f"[task_board] item_state 同步失败（忽略）: {exc}", flush=True)


_SELECT_COLS = """
  id, user_id, card_key, kind, title, detail, batch, wo, source, anchor,
  col, blocked_reason, owner, order_idx, closed,
  gate, ask_key,
  coalesce(accept_criteria, '[]'::jsonb) as accept_criteria,
  accept_result::text as accept_result,
  quadrant, roi_score, importance, urgency,
  to_char(done_at at time zone 'Asia/Shanghai','MM-DD HH24:MI:SS') as done_at,
  to_char(created_at at time zone 'Asia/Shanghai','MM-DD HH24:MI:SS') as created_at,
  to_char(updated_at at time zone 'Asia/Shanghai','MM-DD HH24:MI:SS') as updated_at,
  created_by, updated_by, payload
"""


# ── 校验与纯逻辑（handler 与 tests 共用，不碰库）────────────────────────
def write_auth(request: Request) -> tuple[bool, str]:
    """写端点鉴权（2026-11-29 改）：登录会话 cookie 优先，其次令牌（MCP 工具 / 脚本没有 cookie）。

    两条都没有 → (False, "none")，调用方一律 401。cookie 验签复用 app/console_auth.py：
    密钥没配、会话过期都返回 None，缺省天然 fail-closed。
    """
    if session_from_request(request):
        return True, "session"
    if console_token_ok(request):
        return True, "token"
    return False, "none"


def token_ok(request: Request) -> bool:
    """旧口径只认令牌；保留给老调用方，新代码用 write_auth。"""
    expected = (REVIEW_TOKEN or "").strip()
    got = (request.headers.get("x-review-token") or "").strip()
    if not expected or not got:
        return False
    return hmac.compare_digest(got, expected)


def token_probe(request: Request) -> dict[str, Any]:
    """被拒时留痕用的形状：只记走的哪条路、值多长，绝不记口令 / 令牌 / cookie 的值。"""
    got = (request.headers.get("x-review-token") or "").strip()
    session = session_from_request(request)
    return {
        "server_token": bool((REVIEW_TOKEN or "").strip()),
        "has_session": bool(session),
        "has_token": bool(got),
        "token_len": len(got),
        "via": "session" if session else ("token" if got else "none"),
    }


def slug_key(title: str, prefix: str = "") -> str:
    """用户在页面上新建卡片时生成的稳定业务键：可读前缀 + 标题哈希，重复标题不撞键。"""
    base = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "-", (title or "").strip())[:24].strip("-")
    digest = hashlib.md5((title or "").encode("utf-8")).hexdigest()[:6]
    head = f"{prefix}-" if prefix else ""
    return f"{head}{base or 'card'}-{digest}"


def clean_card(body: dict[str, Any], *, require_title: bool) -> tuple[dict[str, Any] | None, str]:
    """入参清洗：白名单字段 + 取值范围。返回 (可用字段, 错误信息)。"""
    b = body if isinstance(body, dict) else {}
    title = str(b.get("title") or "").strip()
    if require_title and not title:
        return None, "title 必填"
    if len(title) > _TITLE_MAX:
        return None, f"title 超过 {_TITLE_MAX} 字"
    kind = str(b.get("kind") or "task").strip()
    if kind not in KINDS:
        return None, f"kind 只允许 {'/'.join(KINDS)}"
    col = str(b.get("col") or b.get("column") or "").strip()
    if col and col not in COLS:
        return None, f"col 只允许 {'/'.join(COLS)}"
    # A–F 是大写批次，board 是看板自身的批次：统一成规范形态再判白名单，
    # 不要把 "board" 大写化成 "BOARD" 把自己家的批次判成非法（2026-11-28 自测抓到这条）。
    raw_batch = str(b.get("batch") or "").strip()
    batch = ""
    if raw_batch:
        batch = "board" if raw_batch.lower() == "board" else raw_batch.upper()
    if batch and batch not in BATCHES:
        return None, f"batch 只允许 {'/'.join(BATCHES)}"
    wo = str(b.get("wo") or "").strip().upper()
    if wo and not _WO_RE.match(wo):
        return None, "wo 形如 WO-A1 / WO-F12"
    owner = str(b.get("owner") or "ai").strip()
    if owner not in OWNERS:
        return None, f"owner 只允许 {'/'.join(OWNERS)}"
    # gate = 在等人做什么动作（M1）。缺省 none，缺字段的旧卡一律按 none 读，不动存量。
    gate = str(b.get("gate") or "none").strip()
    if gate not in GATES:
        return None, f"gate 只允许 {'/'.join(GATES)}"
    ask_key = str(b.get("ask_key") or "").strip()[:120]
    # accept_criteria：验收标准清单，最多 _CRITERIA_MAX 条、每条不超过 _CRITERIA_ITEM_MAX 字。
    criteria_raw = b.get("accept_criteria") or []
    if not isinstance(criteria_raw, (list, tuple)):
        return None, "accept_criteria 必须是数组"
    criteria = [str(x).strip()[:_CRITERIA_ITEM_MAX] for x in criteria_raw if str(x).strip()]
    if len(criteria) > _CRITERIA_MAX:
        return None, f"accept_criteria 最多 {_CRITERIA_MAX} 条"
    try:
        order_idx = int(b.get("order_idx") or 0)
    except (TypeError, ValueError):
        return None, "order_idx 必须是整数"
    return {
        "title": title,
        "detail": str(b.get("detail") or "")[:_DETAIL_MAX],
        "kind": kind,
        "col": col,
        "batch": batch,
        "wo": wo,
        "source": str(b.get("source") or "page")[:120],
        "anchor": str(b.get("anchor") or "")[:400],
        "blocked_reason": str(b.get("blocked_reason") or "")[:400],
        "owner": owner,
        "gate": gate,
        "ask_key": ask_key,
        "accept_criteria": criteria,
        "order_idx": order_idx,
        "card_key": str(b.get("card_key") or "").strip()[:120],
        "payload": b.get("payload") if isinstance(b.get("payload"), dict) else {},
    }, ""


def done_expr(col: str) -> str:
    """进 done 落时间、离开 done 清空：一条 SQL 里说完，不给调用方留「忘了置空」的机会。"""
    return "coalesce(done_at, now())" if col == "done" else "null"


def gate_error(kind: str, gate: str, owner: str, col: str, criteria: list[str] | None) -> str:
    """写入侧分类铁律（底稿 docs/ops/board-taxonomy-20261129.md 第三节治理规则 2/3）。

    把人的三件事（拍板 decide / 授权 approve / 验收 accept）与 AI 的活分开：
    - gate=none 的 AI 卡不得进 waiting/attention：AI 不许把自家活塞进「等你处理」；
      owner=owner 的人工卡例外（存量 50 张工单执行卡就是这种，M2 再统一 retax）。
    - kind=task 进 running 必须先写 accept_criteria：没验收标准的活不许开跑。
    只读纯判断，不碰库；create/move 两条写入路径共用。
    """
    if gate == "none" and owner == "ai" and col in ("waiting", "attention"):
        return f"{GATE_LABELS['none']}的卡不得进「{COL_LABELS[col]}」（AI 不许把自家活塞进等人栏）"
    if kind == "task" and col in ("running", "review") and not (criteria or []):
        return "工单进「运行中」/「待验收」必须先写验收标准（accept_criteria）"
    return ""


# ── 读 ────────────────────────────────────────────────────────────────────
def list_cards(
    user: str,
    *,
    q: str = "",
    col: str = "",
    batch: str = "",
    kind: str = "",
    limit: int = 200,
    offset: int = 0,
    recent_done_days: int = 0,
    quadrant: str = "",
    sort: str = "order",
) -> dict[str, Any]:
    where = ["user_id = %s"]
    params: list[Any] = [user]
    if col:
        where.append("col = %s")
        params.append(col)
    if batch:
        where.append("batch = %s")
        params.append(batch.upper())
    if kind:
        where.append("kind = %s")
        params.append(kind)
    if quadrant and quadrant in ("Q1", "Q2", "Q3", "Q4"):
        where.append("quadrant = %s")
        params.append(quadrant)
    like = f"%{q.strip()}%"
    if q.strip():
        where.append("(title like %s or detail like %s or wo like %s or blocked_reason like %s)")
        params += [like, like, like, like]
    if recent_done_days > 0:
        # 「完成」栏默认只看近 7 天：完成卡留着不删，但满屏历史完成项会把看板压成流水账。
        where.append("not (col = 'done' and done_at < now() - make_interval(days => %s))")
        params.append(int(recent_done_days))
    clause = " and ".join(where)

    total = _one(f"select count(*) as n from mem.task_board where {clause}", tuple(params)) or {}
    order = ("roi_score desc, order_idx asc" if sort == "roi"
             else "order_idx asc, id asc")
    rows = _rows(
        f"""
        select {_SELECT_COLS}
        from mem.task_board
        where {clause}
        order by {order}
        limit %s offset %s
        """,
        (*params, max(1, min(limit, 500)), max(0, offset)),
    )
    counts = {c: 0 for c in COLS}
    for r in _rows("select col, cards, closed, last_touched from mem.v_task_board_col where user_id = %s", (user,)):
        counts[r["col"]] = int(r["cards"])
    return {"total": int(total.get("n") or 0), "rows": rows, "counts": counts}


def card_events(card_id: int, limit: int = 30) -> list[dict[str, Any]]:
    return _rows(
        f"""
        select id, card_id, card_key, action, from_col, to_col, actor, note, ok, error,
               to_char(created_at at time zone 'Asia/Shanghai','MM-DD HH24:MI:SS') as created_at
        from mem.task_event
        where card_id = %s
        order by id desc
        limit %s
        """,
        (int(card_id), max(1, min(limit, 200))),
    )


# ── 审计：写操作留痕，失败不许影响业务响应 ──────────────────────────────
def audit(**kw: Any) -> bool:
    try:
        _exec(
            """
            insert into mem.task_event
              (user_id, card_id, card_key, action, from_col, to_col, actor, note, ok, error, payload)
            values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
            """,
            (
                kw.get("user_id") or DEFAULT_USER,
                kw.get("card_id"),
                str(kw.get("card_key") or "")[:120],
                str(kw.get("action") or "move")[:40],
                str(kw.get("from_col") or "")[:20],
                str(kw.get("to_col") or "")[:20],
                str(kw.get("actor") or "")[:40],
                str(kw.get("note") or "")[:400],
                bool(kw.get("ok", True)),
                str(kw.get("error") or "")[:400],
                json.dumps(kw.get("payload") or {}, ensure_ascii=False, default=str),
            ),
        )
        return True
    except Exception as exc:  # 留痕写不进去：业务照做，异常只回给调用方计数
        return False


# ── 写 ────────────────────────────────────────────────────────────────────
def create_card(user: str, body: dict[str, Any], actor: str) -> dict[str, Any]:
    fields, err = clean_card(body, require_title=True)
    if err:
        return {"ok": False, "error": err}
    key = fields["card_key"] or slug_key(fields["title"], fields["wo"] or fields["batch"] or "plan")
    col = fields["col"] or ("plan" if fields["kind"] == "plan" else "running")
    bad = gate_error(fields["kind"], fields["gate"], fields["owner"], col, fields["accept_criteria"])
    if bad:
        return {"ok": False, "error": bad}
    if _one("select id from mem.task_board where user_id = %s and card_key = %s", (user, key)):
        return {"ok": False, "error": f"card_key 已存在：{key}"}
    row = _one(
        f"""
        insert into mem.task_board
          (user_id, card_key, kind, title, detail, batch, wo, source, anchor, col,
           blocked_reason, owner, gate, ask_key, accept_criteria, order_idx, payload,
           created_by, updated_by)
        values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s::jsonb,%s,%s)
        returning {_SELECT_COLS}
        """,
        (
            user, key, fields["kind"], fields["title"], fields["detail"], fields["batch"], fields["wo"],
            fields["source"], fields["anchor"], col, fields["blocked_reason"], fields["owner"],
            fields["gate"], fields["ask_key"], json.dumps(fields["accept_criteria"], ensure_ascii=False),
            fields["order_idx"], json.dumps(fields["payload"], ensure_ascii=False, default=str),
            actor, actor,
        ),
    )
    if not row:
        return {"ok": False, "error": "写入失败"}
    # 第 ④ 步接入：卡片落库即在台账登记一行（board_card），抽取前可反查去重。
    _sync_item_state(
        "board_card", str(row["id"]), _BOARD_COL_TO_STATE.get(col, "new"),
        output_id=str(row["id"]), reason=f"card:{key}", by=actor,
    )
    audit(
        user_id=user, card_id=row["id"], card_key=key, action="plan" if fields["kind"] == "plan" else "create",
        from_col="", to_col=col, actor=actor, note="页面新建卡片",
        payload={"wo": fields["wo"], "batch": fields["batch"]},
    )
    return {"ok": True, "row": row}


def move_card(user: str, body: dict[str, Any], actor: str) -> dict[str, Any]:
    """拖卡 / 改状态：只允许改栏位、关闭标记、卡点说明，正文要改走审计重灌。"""
    b = body if isinstance(body, dict) else {}
    try:
        card_id = int(b.get("id"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "id 必填且为整数"}
    to_col = str(b.get("col") or b.get("column") or "").strip()
    if to_col not in COLS:
        return {"ok": False, "error": f"col 只允许 {'/'.join(COLS)}"}
    cur = _one(
        "select id, card_key, col, kind, title, done_at, closed, owner, gate, accept_criteria "
        "from mem.task_board where user_id = %s and id = %s", (user, card_id))
    if not cur:
        return {"ok": False, "error": "没有找到这张卡片"}
    # M1 分类铁律：拖卡改 col 时同样要卡。accept_criteria 在 PG 里是 jsonb，驱动已转成 list；
    # 万一拿到字符串（老数据/直连），解析兜底，不让校验因类型抛异常。
    ac = cur.get("accept_criteria")
    if isinstance(ac, str):
        try:
            ac = json.loads(ac)
        except (ValueError, TypeError):
            ac = []
    bad = gate_error(cur["kind"], cur.get("gate") or "none", cur.get("owner") or "ai", to_col, ac)
    if bad:
        return {"ok": False, "error": bad}
    # 验收结论（2026-11-30）：gate='accept' 的卡点「通过 / 打回」时写 accept_result。
    # verdict 只允许 pass/reject，打回必填一句原因；时间用库时区，和其余列口径一致。
    ar = b.get("accept_result")
    accept_sql = ""
    accept_params: list[Any] = []
    verdict_note = ""
    if isinstance(ar, dict) and ar:
        verdict = str(ar.get("verdict") or "").strip()
        if verdict not in ("pass", "reject"):
            return {"ok": False, "error": "验收结论只允许 pass / reject"}
        note = str(ar.get("note") or "")[:400]
        if verdict == "reject" and not note:
            return {"ok": False, "error": "打回必须写一句原因"}
        accept_sql = (
            ", accept_result = jsonb_build_object("
            "'verdict', %s, 'note', %s, 'by', %s, "
            "'at', to_char(now() at time zone 'Asia/Shanghai','YYYY-MM-DD HH24:MI:SS'))"
        )
        accept_params = [verdict, note, actor]
        verdict_note = f" · 验收 {verdict}{('：' + note) if note else ''}"
    closed = b.get("closed")
    closed = bool(cur["closed"]) if closed is None else bool(closed)
    blocked = b.get("blocked_reason")
    fields, err = clean_card(
        {"title": cur["title"], "col": to_col, "owner": b.get("owner") or "ai",
         "blocked_reason": b.get("blocked_reason") or "", "order_idx": b.get("order_idx") or 0},
        require_title=False,
    )
    if err:
        return {"ok": False, "error": err}
    row = _one(
        f"""
        update mem.task_board
           set col = %s,
               done_at = {done_expr(to_col)},
               closed = %s,
               blocked_reason = coalesce(nullif(%s, ''), blocked_reason),
               order_idx = %s,
               updated_by = %s,
               updated_at = now()
               {accept_sql}
         where user_id = %s and id = %s
        returning {_SELECT_COLS}
        """,
        (to_col, closed, (blocked or ""), fields["order_idx"], actor, *accept_params, user, card_id),
    )
    if not row:
        return {"ok": False, "error": "更新失败"}
    # 第 ④ 步接入：拖卡改栏时同步台账状态（done 栏 → done，其余活跃栏 → queued）。
    _sync_item_state(
        "board_card", str(row["id"]), _BOARD_COL_TO_STATE.get(to_col, "queued"),
        output_id=str(row["id"]), reason=f"move:{cur['col']}→{to_col}", by=actor,
    )
    audit(
        user_id=user, card_id=card_id, card_key=cur["card_key"], action="close" if closed else "move",
        from_col=cur["col"], to_col=to_col, actor=actor,
        note=(str(b.get("note") or "")[:400] + verdict_note)[:400],
        payload={"title": cur["title"][:120], "verdict": (ar or {}).get("verdict") if isinstance(ar, dict) else None},
    )
    return {"ok": True, "row": row, "from_col": cur["col"], "to_col": to_col}


# ── HTTP 端点 ─────────────────────────────────────────────────────────────
def tasks_list(request: Request) -> JSONResponse:
    p = request.query_params
    # 查询参数一律是字符串，int() 前必须先兜住：`?limit=abc` 直接 int() 会抛 ValueError → 500。
    # 与 move_card / tasks_events 同一口径：非法值回 400 并说清是哪个参数，不静默改成默认值。
    try:
        limit = int(p.get("limit") or 500)
        offset = int(p.get("offset") or 0)
        recent_done_days = int(p.get("recent_done_days") or 0)
    except (TypeError, ValueError):
        return JSONResponse(
            {"ok": False, "error": "limit / offset / recent_done_days 必须是整数"},
            status_code=400,
        )
    data = list_cards(
        DEFAULT_USER,
        q=p.get("q", ""),
        col=p.get("col", ""),
        batch=p.get("batch", ""),
        kind=p.get("kind", ""),
        limit=limit,
        offset=offset,
        recent_done_days=recent_done_days,
        quadrant=(p.get("quadrant") or "").strip(),
        sort=(p.get("sort") or "order").strip(),
    )
    return JSONResponse({
        "ok": True,
        "env": SERVICE_ENV,
        "db": DB_LABEL,
        "total": data["total"],
        "rows": data["rows"],
        "counts": data["counts"],
        "labels": COL_LABELS,
        "meta": {
            "board_cols": BOARD_COLS,
            # 2026-11-29 起写操作认登录会话，页面不再问审核令牌；这里只自报现状，不含任何值。
            "auth_required": True,
            "auth_modes": ["session", "token"],
            "token_available": bool((REVIEW_TOKEN or "").strip()),
            "writes": ["POST /console/api/tasks", "POST /console/api/tasks/move"],
        },
    })


async def tasks_create(request: Request) -> JSONResponse:
    actor = (request.query_params.get("actor") or "page").strip()[:40]
    ok, via = write_auth(request)
    if not ok:
        audit(action="auth_fail", actor=actor, ok=False, error="POST /console/api/tasks 无登录会话且无令牌",
              payload=token_probe(request))
        return JSONResponse({"ok": False, "error": "unauthorized"}, status_code=401)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "body 必须是 JSON"}, status_code=400)
    out = await asyncio.to_thread(create_card, DEFAULT_USER, body if isinstance(body, dict) else {}, actor)
    return JSONResponse(out, status_code=200 if out.get("ok") else 400)


async def tasks_move(request: Request) -> JSONResponse:
    actor = (request.query_params.get("actor") or "page").strip()[:40]
    ok, via = write_auth(request)
    if not ok:
        audit(action="auth_fail", actor=actor, ok=False, error="POST /console/api/tasks/move 无登录会话且无令牌",
              payload=token_probe(request))
        return JSONResponse({"ok": False, "error": "unauthorized"}, status_code=401)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"ok": False, "error": "body 必须是 JSON"}, status_code=400)
    out = await asyncio.to_thread(move_card, DEFAULT_USER, body if isinstance(body, dict) else {}, actor)
    return JSONResponse(out, status_code=200 if out.get("ok") else 400)


def tasks_events(request: Request) -> JSONResponse:
    """卡片操作留痕：只读，跟着 GET 一起无鉴权（同一台机器上的管理页）。"""
    raw = (request.query_params.get("id") or "").strip()
    try:
        card_id = int(raw)
    except (TypeError, ValueError):
        return JSONResponse({"ok": False, "error": "id 必填且为整数"}, status_code=400)
    return JSONResponse({"ok": True, "rows": card_events(card_id)})


def register_task_board(mcp) -> None:
    """挂到服务本体的同源路径（和 register_console / register_context 同一处）。"""
    mcp.custom_route("/console/api/tasks", methods=["GET"])(tasks_list)
    mcp.custom_route("/console/api/tasks", methods=["POST"])(tasks_create)
    mcp.custom_route("/console/api/tasks/move", methods=["POST"])(tasks_move)
    mcp.custom_route("/console/api/tasks/events", methods=["GET"])(tasks_events)
