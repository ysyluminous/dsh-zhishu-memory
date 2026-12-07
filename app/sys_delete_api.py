"""预删除台账 API（sys_delete）。

需求：panel 上按「类型 + 类型 id」查看某个对象的**全部内容**，并提供两个选项：
     确认删除 → 从原表物理删除，记录归档进 mem.sys_delete(state='deleted')
     保留     → 标记 state='kept'，数据原样不动

台账由自我迭代 job 写入候选（state=pending），也可手动登记。
所有动作写 mem.collab_event(task_id='sys-delete') 审计。

路由：/console/api/sysdelete/list|detail|decide|register
"""
from __future__ import annotations

import json
import secrets
from typing import Any

from starlette.requests import Request

from .config import DEFAULT_USER
from .console import _rows
from .json_out import SafeJSONResponse as JSONResponse
from .task_board import _exec

VALID_STATES = ("pending", "deleted", "kept", "")
VALID_TYPES = ("conv", "entity", "doc", "extract", "graph_node", "edge",
               "queue_item", "agent_job", "collab_task", "")


def _audit(action: str, obj_type: str, obj_id: str, user_id: str,
           extra: dict | None = None) -> None:
    try:
        _exec(
            """insert into mem.collab_event (user_id,type,from_ai,task_id,payload)
               values (%s,'note','sys-delete','sys-delete',%s)""",
            (user_id, json.dumps({"action": action, "obj_type": obj_type,
                                 "obj_id": obj_id, **(extra or {})},
                                ensure_ascii=False)),
        )
    except Exception:
        pass


# ---------------------------------------------------------------- 快照采集

def snapshot(obj_type: str, obj_id: str) -> dict[str, Any]:
    """读取一个对象在**所有相关表**里的完整内容，供 panel 展示。"""
    out: dict[str, Any] = {"obj_type": obj_type, "obj_id": obj_id, "rows": {}, "refs": {}}
    if obj_type == "conv":
        out["rows"]["conv"] = _rows("select * from mem.conv where id=%s", (obj_id,))
        out["rows"]["messages"] = _rows(
            "select omni_id,seq,role,kind,left(text,4000) text,created_at "
            "from mem.conv_message where conversation_id=%s order by seq limit 200",
            (obj_id,))
        out["refs"] = {
            "edges": _count("select count(*) c from mem.edge where src=%s or dst=%s",
                            (f"conv:{obj_id}", f"conv:{obj_id}")),
            "queue_items": _count(
                "select count(*) c from mem.queue_item where source_type='conversation' and source_id=%s",
                (obj_id,)),
            "agent_jobs": _count(
                "select count(*) c from mem.agent_job where source_type='conversation' and source_id=%s",
                (obj_id,)),
        }
    elif obj_type == "entity":
        out["rows"]["entity"] = _rows("select * from mem.entity where id=%s", (obj_id,))
        out["refs"] = {
            "edges_src": _count("select count(*) c from mem.edge where src=%s", (obj_id,)),
            "edges_dst": _count("select count(*) c from mem.edge where dst=%s", (obj_id,)),
        }
    elif obj_type == "doc":
        # obj_id 形如 doc.decision:标题 或 cloud/owner/xxx.md
        key = obj_id.split(":", 1)[1] if ":" in obj_id else obj_id
        rows = _rows("select * from mem.doc where title=%s limit 5", (key,))
        if not rows:
            rows = _rows("select * from mem.doc where path=%s limit 5", (key,))
        out["rows"]["doc"] = rows
        out["refs"] = {
            "edges": _count("select count(*) c from mem.edge where src=%s or dst=%s",
                            (obj_id, obj_id)),
        }
    elif obj_type == "extract":
        out["rows"]["extract"] = _rows(
            "select * from mem.extract where id::text=%s or coverage->>'entity_key'=%s limit 10",
            (obj_id, obj_id))
        out["refs"] = {}
    else:
        out["rows"]["unknown"] = []
    return out


def _count(sql: str, params: tuple) -> int:
    r = _rows(sql, params)
    try:
        return int(r[0]["c"]) if r else 0
    except (KeyError, TypeError, ValueError):
        return 0


# ---------------------------------------------------------------- 列表 / 详情

def list_pending(user_id: str = "", state: str = "", bucket: str = "",
                 obj_type: str = "", limit: int = 200) -> dict:
    uid = user_id or DEFAULT_USER
    cond = ["user_id=%s"]
    params: list[Any] = [uid]
    if state:
        cond.append("state=%s")
        params.append(state)
    if bucket:
        cond.append("bucket=%s")
        params.append(bucket)
    if obj_type:
        cond.append("obj_type=%s")
        params.append(obj_type)
    sql = ("select id,obj_type,obj_id,title,state,bucket,reason,source_job,"
           "payload,refs,created_at,decided_at,decided_by,note "
           "from mem.sys_delete where " + " and ".join(cond) +
           " order by created_at desc limit %s")
    params.append(max(1, min(int(limit), 1000)))
    rows = _rows(sql, tuple(params))
    stats = {r["state"]: r["c"] for r in _rows(
        "select state, count(*) c from mem.sys_delete where user_id=%s group by 1", (uid,))}
    buckets = {r["bucket"]: r["c"] for r in _rows(
        "select bucket, count(*) c from mem.sys_delete where user_id=%s group by 1", (uid,))}
    return {"items": rows, "stats": stats, "buckets": buckets}


def detail(rec_id: str, user_id: str = "") -> dict:
    uid = user_id or DEFAULT_USER
    rec = (_rows("select * from mem.sys_delete where id=%s and user_id=%s", (rec_id, uid)) or [None])[0]
    if not rec:
        return {"ok": False, "error": "记录不存在"}
    snap = snapshot(rec["obj_type"], rec["obj_id"])
    return {"ok": True, "record": rec, "snapshot": snap}


# ---------------------------------------------------------------- 决策

# 各类型对应的「物理删除」SQL（按顺序执行）；返回受影响行数
_DELETE_SQL: dict[str, list[tuple[str, tuple]]] = {
    "conv": [
        ("delete from mem.edge where src=%s or dst=%s", lambda i: (f"conv:{i}", f"conv:{i}")),
        ("delete from mem.queue_item where source_type='conversation' and source_id=%s",
         lambda i: (i,)),
        ("delete from mem.agent_job where source_type='conversation' and source_id=%s",
         lambda i: (i,)),
        ("delete from mem.conv_message where conversation_id=%s", lambda i: (i,)),
        ("delete from mem.conv where id=%s", lambda i: (i,)),
    ],
    "entity": [
        ("delete from mem.edge where src=%s or dst=%s", lambda i: (i, i)),
        ("delete from mem.graph_edge where src=%s or dst=%s", lambda i: (i, i)),
        ("delete from mem.entity where id=%s", lambda i: (i,)),
    ],
    "graph_node": [
        ("delete from mem.graph_edge where src=%s or dst=%s", lambda i: (i, i)),
        ("delete from mem.graph_node where id=%s", lambda i: (i,)),
    ],
    "extract": [
        ("delete from mem.extract where id::text=%s", lambda i: (i,)),
    ],
}


def decide(rec_id: str, action: str, user_id: str = "", note: str = "") -> dict:
    """action='delete' 确认删除 / 'keep' 保留。事务内完成并归档。"""
    uid = user_id or DEFAULT_USER
    rec = (_rows("select * from mem.sys_delete where id=%s and user_id=%s", (rec_id, uid)) or [None])[0]
    if not rec:
        return {"ok": False, "error": "记录不存在"}
    if rec["state"] == "pending":
        pass
    elif action == "reopen" and rec["state"] in ("kept", "deleted"):
        # 允许撤销一次误操作（deleted 只代表当时已执行，原数据不可逆，仅恢复台账态）
        _exec("update mem.sys_delete set state='pending', decided_at=null, "
              "decided_by=null, note=%s where id=%s", (note[:300], rec_id))
        _audit("reopen", rec["obj_type"], rec["obj_id"], uid)
        return {"ok": True, "state": "pending"}
    else:
        return {"ok": False, "error": f"state={rec['state']} 不可再决策"}

    if action == "keep":
        _exec("update mem.sys_delete set state='kept', decided_at=now(), decided_by=%s, "
              "note=%s where id=%s", (uid, note[:300], rec_id))
        _audit("keep", rec["obj_type"], rec["obj_id"], uid)
        return {"ok": True, "state": "kept"}

    if action != "delete":
        return {"ok": False, "error": f"未知动作 {action}"}

    # 删除前再取一次最新快照，保证 payload 是删前状态
    snap = snapshot(rec["obj_type"], rec["obj_id"])
    steps: list[dict] = []
    try:
        for sql, args_fn in _DELETE_SQL.get(rec["obj_type"], []):
            args = args_fn(rec["obj_id"])
            n = _exec(sql, args)
            tbl = sql.split(" from ")[-1].split(" where ")[0]
            steps.append({"table": tbl, "args": [str(a) for a in args], "affected": int(n)})
        _exec(
            "update mem.sys_delete set state='deleted', decided_at=now(), decided_by=%s, "
            "note=%s, payload=%s where id=%s",
            (uid, note[:300],
             json.dumps({"snapshot": snap, "steps": steps}, ensure_ascii=False, default=str),
             rec_id),
        )
        _audit("delete", rec["obj_type"], rec["obj_id"], uid,
               {"rows": len(snap.get("rows") or {})})
        return {"ok": True, "state": "deleted"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def register(obj_type: str, obj_id: str, title: str = "", bucket: str = "manual_confirm",
             reason: str = "", source_job: str = "manual", user_id: str = "",
             note: str = "") -> dict:
    """把一个对象登记为待确认删除候选（若已 pending 则幂等返回）。"""
    uid = user_id or DEFAULT_USER
    if obj_type not in VALID_TYPES:
        return {"ok": False, "error": f"不支持的类型 {obj_type}"}
    exist = _rows("select id from mem.sys_delete where obj_type=%s and obj_id=%s and "
                  "state='pending'", (obj_type, obj_id))
    if exist:
        return {"ok": True, "id": exist[0]["id"], "created": False}
    rid = "sd-" + secrets.token_hex(6)
    snap = snapshot(obj_type, obj_id)
    _exec(
        """insert into mem.sys_delete
             (id,obj_type,obj_id,title,state,bucket,reason,source_job,payload,refs,user_id,note)
           values (%s,%s,%s,%s,'pending',%s,%s,%s,%s,%s,%s,%s)""",
        (rid, obj_type, obj_id, (title or obj_id)[:160], bucket, reason[:300],
         source_job[:80],
         json.dumps(snap, ensure_ascii=False, default=str),
         json.dumps(snap.get("refs") or {}, ensure_ascii=False),
         uid, note[:300]),
    )
    _audit("register", obj_type, obj_id, uid)
    return {"ok": True, "id": rid, "created": True}


# ---------------------------------------------------------------- 路由注册

def register_sys_delete(mcp) -> None:  # noqa: ANN001
    def _uid(request: Request) -> str:
        return str(getattr(request.state, "user_id", "") or DEFAULT_USER)

    async def listing(request: Request) -> JSONResponse:
        q = request.query_params
        return JSONResponse(list_pending(
            _uid(request), q.get("state", ""), q.get("bucket", ""),
            q.get("obj_type", ""), int(q.get("limit", "200") or 200)))

    async def det(request: Request) -> JSONResponse:
        return JSONResponse(detail(request.query_params.get("id") or "", _uid(request)))

    async def _post(fn):
        async def _h(request: Request) -> JSONResponse:
            body = await request.json()
            return JSONResponse(fn(str(body.get("id") or ""), str(body.get("action") or ""),
                                  _uid(request), str(body.get("note") or "")))
        return _h

    async def reg(request: Request) -> JSONResponse:
        b = await request.json()
        return JSONResponse(register(
            str(b.get("obj_type") or ""), str(b.get("obj_id") or ""),
            str(b.get("title") or ""), str(b.get("bucket") or "manual_confirm"),
            str(b.get("reason") or ""), str(b.get("source_job") or "manual"),
            _uid(request), str(b.get("note") or "")))

    mcp.custom_route("/console/api/sysdelete/list", methods=["GET"])(listing)
    mcp.custom_route("/console/api/sysdelete/detail", methods=["GET"])(det)
    mcp.custom_route("/console/api/sysdelete/decide", methods=["POST"])(_post(decide))
    mcp.custom_route("/console/api/sysdelete/register", methods=["POST"])(reg)


# ---------------------------------------------------------------- RSI 飞轮只读接口

def rsi_metrics(limit: int = 1) -> dict:
    """每个指标取最近 N 个快照（用于趋势）。"""
    rows = _rows(
        "select metric, value, at from mem.rsi_metric "
        "where id in (select id from (select id, row_number() over "
        "(partition by metric order by at desc) rn from mem.rsi_metric) x where rn<= %s) "
        "order by metric, at desc", (max(1, min(int(limit), 50)),))
    out: dict[str, list] = {}
    for r in rows:
        out.setdefault(r["metric"], []).append({"v": float(r["value"]),
                                                "at": str(r["at"])[:19]})
    return {"metrics": out}


def rsi_plans(user_id: str = "", state: str = "", limit: int = 100) -> dict:
    uid = user_id or DEFAULT_USER
    sql = ("select id,title,kind,state,priority,rationale,payload,result,claimed_by,"
           "created_at,updated_at from mem.rsi_plan where 1=1")
    params: list[Any] = []
    if state:
        sql += " and state=%s"
        params.append(state)
    sql += f" order by priority, created_at desc limit {max(1, min(int(limit), 500))}"
    return {"items": _rows(sql, tuple(params))}


def register_rsi(mcp) -> None:  # noqa: ANN001
    def _uid(request: Request) -> str:
        return str(getattr(request.state, "user_id", "") or DEFAULT_USER)

    async def metrics(request: Request) -> JSONResponse:
        try:
            lim = int(request.query_params.get("limit", "1"))
        except ValueError:
            lim = 1
        return JSONResponse(rsi_metrics(lim))

    async def plans(request: Request) -> JSONResponse:
        return JSONResponse(rsi_plans(_uid(request), request.query_params.get("state", ""),
                                      int(request.query_params.get("limit", "100") or 100)))

    mcp.custom_route("/console/api/rsi/metrics", methods=["GET"])(metrics)
    mcp.custom_route("/console/api/rsi/plans", methods=["GET"])(plans)
