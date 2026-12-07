"""持续 RSI（检索-综合-改进）飞轮。

三件事：
1. `evaluate()`  采集飞轮指标写入 mem.rsi_metric（可观测）
2. `plan()`      把「该做什么」生成 mem.rsi_plan，交给 pi-a/pi-b 领取执行
3. CLI           evaluate / plan / report / loop

设计原则：只新增不删改；所有动作可被面板与监工看到；双后端（节点/本机）都可承载。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import secrets
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import psycopg  # noqa: E402

from app.config import MEM_DSN  # noqa: E402


def _q(cur, sql: str, params: tuple = ()) -> list[tuple]:
    cur.execute(sql, params)
    return cur.fetchall()


# ------------------------------------------------------------------ 指标

def evaluate(cur) -> dict[str, float]:
    """采集一批飞轮指标，写 rsi_metric，返回 {指标: 值}。"""
    m: dict[str, float] = {}

    rows = _q(cur, """
        select count(*) total,
               count(*) filter (where coverage->>'entity_key' is not null) with_key
        from mem.extract""")
    total, with_key = int(rows[0][0] or 0), int(rows[0][1] or 0)
    m["extract_entity_cov"] = round(100.0 * with_key / total, 2) if total else 0.0
    m["extract_total"] = float(total)

    rows = _q(cur, """select count(*) from mem.conv""")
    convs = int(rows[0][0] or 0)
    rows = _q(cur, """select count(*) from mem.conv where message_count=0""")
    zero = int(rows[0][0] or 0)
    m["conv_zero_pct"] = round(100.0 * zero / convs, 2) if convs else 0.0
    m["conv_total"] = float(convs)

    rows = _q(cur, """
        select (select count(*) from mem.graph_node),
               (select count(*) from mem.graph_edge),
               (select count(*) from mem.entity)""")
    nodes, edges, entities = (int(x or 0) for x in rows[0])
    m["graph_nodes"], m["graph_edges"], m["entity_count"] = float(nodes), float(edges), float(entities)
    rows = _q(cur, """select count(*) from mem.graph_node n
                      where not exists (select 1 from mem.graph_edge e
                                        where e.src=n.id or e.dst=n.id)""")
    iso = int(rows[0][0] or 0)
    m["graph_isolated_pct"] = round(100.0 * iso / nodes, 2) if nodes else 0.0

    rows = _q(cur, """select count(*), count(*) filter (where state='pending')
                      from mem.sys_delete""")
    m["sysdelete_pending"] = float(rows[0][1] or 0)

    rows = _q(cur, """select count(*) from mem.self_iter_candidate""")
    m["candidates_total"] = float(rows[0][0] or 0)

    rows = _q(cur, """select coalesce(sum(prompt_tokens),0), coalesce(sum(completion_tokens),0),
                             count(*) from mem.agent_llm_call where at > now()-interval '24 hours'""")
    pt, ct, calls = (int(x or 0) for x in rows[0])
    m["llm_calls_24h"], m["tokens_24h"] = float(calls), float(pt + ct)

    rows = _q(cur, """select count(*), count(*) filter (where length(coalesce(result,''))>40)
                      from mem.agent_task""")
    tasks, ok = int(rows[0][0] or 0), int(rows[0][1] or 0)
    m["pi_tasks_total"] = float(tasks)
    m["pi_tasks_ok_rate"] = round(100.0 * ok / tasks, 2) if tasks else 0.0

    rows = _q(cur, """select count(*) filter (where state in ('pending','review'))
                      from mem.agent_job""")
    m["agentjob_backlog"] = float(rows[0][0] or 0)

    for k, v in m.items():
        cur.execute("insert into mem.rsi_metric(metric,value,detail) values (%s,%s,%s)",
                    (k, v, json.dumps({"ts": time.strftime("%F %T")}, ensure_ascii=False)))
    return m


# ------------------------------------------------------------------ 规划

def _top_registry_gaps(cur, limit: int = 5) -> list[tuple]:
    return _q(cur, """
        select r.entity_key, r.name_cn, r.l1_category,
               (select count(*) from mem.extract x where x.coverage->>'entity_key'=r.entity_key) ex
        from mem.entity_registry r
        order by ex asc, r.sort_order asc limit %s""", (limit,))


def _high_value_convs(cur, limit: int = 5) -> list[tuple]:
    return _q(cur, """
        select c.id, left(c.title,50), c.message_count, left(coalesce(c.snippet,''),60)
        from mem.conv c
        where c.message_count >= 5 and length(coalesce(c.snippet,'')) < 40
        order by c.message_count desc limit %s""", (limit,))


def plan(cur) -> list[dict]:
    """根据指标生成 RSI 行动项。已存在的同标题 pending 项不重复。"""
    m = evaluate(cur)
    cur.execute("select title from mem.rsi_plan where state in ('pending','running')")
    have = {r[0] for r in cur.fetchall()}

    items: list[dict] = []
    rid = lambda: "rp-" + secrets.token_hex(5)  # noqa: E731

    if m.get("extract_entity_cov", 0) < 80:
        items.append({
            "id": rid(), "priority": 1, "kind": "improve",
            "title": "回填历史 extract 的 entity_key（覆盖率冲 80%）",
            "rationale": f"当前实体覆盖 {m.get('extract_entity_cov',0)}%，"
                         f"{int(m.get('extract_total',0))} 条里缺 key",
            "payload": {"metric": "extract_entity_cov", "target": 80},
        })
    if m.get("conv_zero_pct", 0) > 5:
        items.append({
            "id": rid(), "priority": 2, "kind": "cleanup",
            "title": "清理 0 消息空会话（含预删除台账复核）",
            "rationale": f"空会话占 {m.get('conv_zero_pct',0)}%，另有 {int(m.get('sysdelete_pending',0))} 条待确认",
            "payload": {"metric": "conv_zero_pct"},
        })
    if m.get("graph_isolated_pct", 0) > 10:
        items.append({
            "id": rid(), "priority": 2, "kind": "link",
            "title": "处理图谱孤立节点（共现→建边候选）",
            "rationale": f"孤立节点占 {m.get('graph_isolated_pct',0)}%",
            "payload": {"metric": "graph_isolated_pct"},
        })
    gaps = _top_registry_gaps(cur)
    if gaps:
        txt = "、".join(f"{g[0]}({g[1]})={g[3]}" for g in gaps[:5])
        items.append({
            "id": rid(), "priority": 3, "kind": "improve",
            "title": "补齐实体目录覆盖最弱的类型",
            "rationale": f"覆盖最低：{txt}",
            "payload": {"gaps": [g[0] for g in gaps]},
        })
    if m.get("agentjob_backlog", 0) > 5:
        items.append({
            "id": rid(), "priority": 2, "kind": "monitor",
            "title": "消化 agent_job 积压（重跑失败/复核）",
            "rationale": f"积压 {int(m.get('agentjob_backlog',0))} 条",
            "payload": {"metric": "agentjob_backlog"},
        })

    made = []
    for it in items:
        if it["title"] in have:
            continue
        cur.execute(
            """insert into mem.rsi_plan(id,title,kind,state,priority,rationale,payload)
               values (%s,%s,%s,'pending',%s,%s,%s) on conflict (id) do nothing""",
            (it["id"], it["title"], it["kind"], it["priority"],
             it["rationale"], json.dumps(it["payload"], ensure_ascii=False)))
        made.append(it)
    return made


# ------------------------------------------------------------------ 报告

def report(cur) -> str:
    rows = _q(cur, """select metric,value from mem.rsi_metric
                      where id in (select max(id) from mem.rsi_metric group by metric)
                      order by metric""")
    lines = ["# RSI 飞轮快照", ""]
    for k, v in rows:
        lines.append(f"- {k}: {v}")
    pend = _q(cur, """select count(*) from mem.rsi_plan where state='pending'""")[0][0]
    done = _q(cur, """select count(*) from mem.rsi_plan where state='done'""")[0][0]
    lines += ["", f"rsi_plan：待办 {pend} · 已完成 {done}"]
    return "\n".join(lines)


# ------------------------------------------------------------------ CLI

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--evaluate", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--interval", type=int, default=900)
    a = ap.parse_args()

    while True:
        try:
            with psycopg.connect(MEM_DSN) as c:
                with c.cursor() as cur:
                    if a.report:
                        print(report(cur))
                    made = plan(cur)
                    if a.plan or a.evaluate or True:
                        m = evaluate(cur)
                    if made:
                        print("[rsi] 新行动项：")
                        for it in made:
                            print(f"  P{it['priority']} {it['title']}")
                    if a.plan:
                        pass
                    # 顺带把 rsi_plan 转成 pi 任务（RSI 闭环的关键一步）
                    try:
                        import importlib.util as _ilu
                        _spec = _ilu.spec_from_file_location(
                            "rsi_executor", pathlib.Path(__file__).parent / "rsi_executor.py")
                        _m = _ilu.module_from_spec(_spec)
                        _spec.loader.exec_module(_m)
                        made_tasks = _m.dispatch(cur)
                        for t in made_tasks:
                            print(f"[rsi] 派单 {t['task']}：{t['title']}")
                    except Exception as e:  # noqa: BLE001
                        print(f"[rsi] 派单异常 {type(e).__name__}: {e}", file=sys.stderr)
            if a.loop:
                time.sleep(a.interval)
                continue
        except Exception as e:  # noqa: BLE001
            print(f"[rsi] 异常 {type(e).__name__}: {e}", file=sys.stderr)
            if a.loop:
                time.sleep(60)
                continue
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
