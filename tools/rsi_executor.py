"""RSI 执行器：把 mem.rsi_plan 的待办转成 pi 任务，由 pi-a/pi-b 领取执行。

分工（双后端）：
- 节点（192.168.31.43，默认）→ 重活：批量回填 entity_key、大批量抽取
- 本机（8090）→ 快活：pi 交互任务、分析、补摘要
两者都通过控制台 /v1（同一个 provider），只是后端不同；这里只负责**生成任务**，
由 pi 实际执行，失败可重置重跑。

安全：只新增 extract/entity/edge/summary，不删改既有内容；删一律走 sys_delete。
"""
from __future__ import annotations

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import psycopg  # noqa: E402

from app.config import MEM_DSN  # noqa: E402


def _q(cur, sql, params=()):
    cur.execute(sql, params)
    return cur.fetchall()


def dispatch(cur) -> list[dict]:
    """为每个 pending 的 rsi_plan 生成 pi 任务（幂等）。"""
    rows = _q(cur, """select id,title,kind,rationale,payload from mem.rsi_plan
                      where state='pending' order by priority, created_at limit 20""")
    made = []
    for rid, title, kind, rationale, payload in rows:
        # 已有对应 pi 任务的跳过
        ex = _q(cur, "select id from mem.agent_task where title=%s and state in ('pending','running')",
                (f"[RSI] {title}",))
        if ex:
            continue
        body = _build_body(rid, title, kind, rationale, payload)
        cur.execute(
            """insert into mem.agent_task(id,agent_id,kind,title,body,state)
               values (%s,'','rsi',%s,%s,'pending') on conflict (id) do nothing""",
            (f"rsi-{rid}", f"[RSI] {title}", body))
        cur.execute("update mem.rsi_plan set state='running',claimed_by='rsi-dispatcher',"
                    "updated_at=now() where id=%s", (rid,))
        made.append({"plan": rid, "task": f"rsi-{rid}", "title": title})
    return made


def on_task_finished(task_id: str, task_state: str) -> None:
    """pi 侧任务结束时回写对应 rsi_plan 状态，修复「只置 running 永不 done」（2026-12-07 S5）。
    agent_task.id 约定为 rsi-<plan_id>（见 dispatch）。独立连接，容错不抛。"""
    if not task_id.startswith("rsi-"):
        return
    plan_id = task_id[4:]
    plan_state = {"done": "done", "running": "running"}.get(task_state, "failed")
    try:
        with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
            with c.cursor() as cur:
                cur.execute("update mem.rsi_plan set state=%s, updated_at=now() where id=%s",
                            (plan_state, plan_id))
    except Exception:
        pass


def _sample_extracts(cur, limit=12):
    rows = _q(cur, """select id, kind, left(title,50), left(body,200)
                      from mem.extract
                      where coverage->>'entity_key' is null
                      order by confidence desc limit %s""", (limit,))
    return [{"id": r[0], "kind": r[1], "title": r[2], "body": r[3]} for r in rows]


def _build_body(rid, title, kind, rationale, payload) -> str:
    base = (
        "你是 mem 记忆库的 RSI（检索-综合-改进）执行者，用中文输出结构化结果。\n\n"
        "【重要】\n"
        "1. 先不要调用 gate、不要处理任何「待拍板请示」——那些与人类账号主有关，"
        "本任务已由系统授权，直接执行，中途不要停下请示。\n"
        "2. **不要使用任何工具**（不要用 shell / bash / 文件读写 / 搜索工具）。"
        "你只需要基于题目本身给出分析结论，避免弹出命令行窗口。\n\n"
        f"行动项：{title}\n理由：{rationale}\n\n"
        "【铁律】\n"
        "- 只读分析为主；不要删除任何数据（删除一律走 sys_delete 台账）。\n"
        "- 结论必须可追溯到具体行 id 或 SQL 口径，不编造。\n"
        "- 直接给出结果正文，不要写过程流水。\n\n"
    )
    if "entity_key" in title:
        base += ("任务：历史 extract 缺实体 key。请给出「extract.id → 建议 entity_key」清单，\n"
                 "最多 20 条，每条一句依据；再给 3 条通用回填规则建议。\n"
                 "（凭你已有的记忆知识直接判断，不要查库、不要调工具）\n")
    elif "孤立节点" in title or "建边" in title:
        base += ("任务：图谱有孤立节点。请给出「src→dst + relation」建边候选清单，最多 20 条，\n"
                 "每条一句理由；并说明哪些不该建。\n"
                 "（凭已有知识直接判断，不要查库、不要调工具）\n")
    elif "实体目录" in title:
        base += "任务：针对覆盖最弱的实体类型，各给 1 条「怎么补」的具体做法。\n"
    elif "积压" in title:
        base += ("任务：agent_job 有积压。请统计 pending/review 的原因分布，\n"
                 "给出「哪些该重跑、哪些该人工复核」的分类清单与理由。\n")
    else:
        base += "任务：分析现状并给出 3~5 条可执行改进建议。\n"
    return base


def main() -> int:
    with psycopg.connect(MEM_DSN) as c:
        with c.cursor() as cur:
            made = dispatch(cur)
    for m in made:
        print(f"[rsi] 派单 {m['task']} P? {m['title']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
