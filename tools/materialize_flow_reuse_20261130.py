#!/usr/bin/env python3
"""
把多 AI 夜间协同流转图写进「现有图表 + 现有文档表」，零建表零重启（2026-11-30）。

用户拍板 A（复用现有图表）：不建 mem.flow 新表，用
  - graph_node  kind='flow'（流程头）+ kind='flow_step'（步骤）+ ref_id 指回流程
  - graph_edge  relation='flow_next' / 'flow_branch'（流转/分支）
同时写一份 mem.doc（path=flows/...），让面板「记忆」页无需改后端即可在线看到内容。

默认 dry-run；--apply 才写库。幂等：重复跑不产生重复节点/边/文档。
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

APPLY = "--apply" in sys.argv
USER = "owner"
ACTOR = "page-reuse-flow"

FLOW_ID = "flow:multi-ai-nightly"
FLOW_TITLE = "多 AI 夜间协同流转"
DOC_PATH = "flows/multi-ai-nightly.md"

# (step_id, 标题, 执行者, 门禁, 产物)
STEPS = [
    ("s1", "人写思路与验收", "人", "无（人主动）", "task_board 思路卡"),
    ("s2", "AI 自动拆分方案/任务/请示", "远端 WorkBuddy+混元", "decide 夜间跳过", "task_board 子卡 + split 留痕"),
    ("s3", "派工：方案/看门狗给远端，批处理给本地", "调度器", "本地单槽排队", "running 卡 + owner/watcher"),
    ("s4", "本地单槽顺序执行", "本地 Paseo+Pi+Strata", "空闲才发(/metrics)", "产物路径 + 锁"),
    ("s5", "看门狗巡检心跳/产物/卡状态", "远端 WorkBuddy+混元", "只写事故不重启", "事故卡 / 心跳"),
    ("s6", "独立验收，结论写回", "watcher 会话", "accept", "accept_result 写回"),
    ("s7", "日报 + 下一条动作 + 交接", "远端 WorkBuddy+混元", "无 next_action 不归档", "daily md + next_action"),
]
EDGES = [
    ("s1", "s2", "flow_next"),
    ("s2", "s3", "flow_next"),
    ("s3", "s4", "flow_next"),
    ("s4", "s5", "flow_next"),
    ("s5", "s6", "flow_next"),
    ("s6", "s7", "flow_next"),
    ("s5", "s4", "flow_branch"),  # 故障回路：发现异常回到本地链路（只标不重启）
]


def node_body(step_id, title, actor, gate, output):
    return {
        "step": step_id, "title": title, "actor": actor, "gate": gate, "output": output,
        "flow_id": FLOW_ID,
    }


def doc_body() -> str:
    lines = [
        f"# {FLOW_TITLE}",
        "",
        "> 位置：复用 graph_node/graph_edge 存结构化流程（决策 A），本页是面板可见副本。",
        "> 真源：`graph_node(kind=flow/flow_step)` + `graph_edge(flow_next/flow_branch)`。",
        "",
        "## 流转步骤",
        "",
        "| 序号 | 步骤 | 执行者 | 门禁/约束 | 产物 |",
        "|---|---|---|---|---|",
    ]
    for i, (sid, title, actor, gate, output) in enumerate(STEPS, 1):
        lines.append(f"| {i} | {title} | {actor} | {gate} | {output} |")
    lines += [
        "",
        "## 流转边",
        "",
    ]
    for src, dst, rel in EDGES:
        lines.append(f"- {src} --{rel}--> {dst}")
    lines += [
        "",
        "## 夜间硬约束",
        "",
        "- 本地模型单槽（Strata parallel=1），空闲才发，超时不重发。",
        "- 连夜禁重启：容器、Strata/Pi 进程都不动；故障只写事故卡。",
        "- 写同一路径要加锁；每条会话收工留 next_action + watcher。",
        "- 请示类（decide/approve）夜间跳过，不自动执行。",
        "",
        "出处：docs/ops/ai-session-orchestration-20261130.md §5 / §9；看板卡 106-111；请示 ask-56aa6001b2 拍 A。",
    ]
    return "\n".join(lines)


def main() -> None:
    import psycopg

    print("=== 模式 ===", "APPLY（写库）" if APPLY else "DRY-RUN（不写库）")
    print(f"流程节点: 1 头 + {len(STEPS)} 步;  流转边: {len(EDGES)};  文档: {DOC_PATH}")
    print("\n步骤:")
    for sid, title, actor, gate, output in STEPS:
        print(f"  {sid} {title} [{actor}] gate={gate}")
    print("\n文档预览(前 400 字):")
    print(doc_body()[:400])
    if not APPLY:
        print("\n dry-run 结束，未写库。要落库加 --apply")
        return

    dsn = os.environ["MEM_DSN"]
    body = doc_body()
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            # 1) 流程头
            cur.execute(
                """insert into mem.graph_node
                   (id,kind,title,ref_type,ref_id,scope,visibility,owner_user_id,updated_at)
                   values (%s,'flow',%s,'flow','', 'private','private',%s,now())
                   on conflict (id) do update set title=excluded.title, updated_at=now()""",
                (FLOW_ID, FLOW_TITLE, USER),
            )
            # 2) 步骤节点：说明塞 title（无 payload 字段），执行者/门禁写 text 列（若存在）
            for sid, title, actor, gate, output in STEPS:
                nid = f"{FLOW_ID}:{sid}"
                # graph_node 无 payload/text 字段：执行者/门禁/产物全塞 title（text 类型，无长度限制）
                label = f"{title}｜执行:{actor}｜门禁:{gate}｜产物:{output}"
                cur.execute(
                    """insert into mem.graph_node
                       (id,kind,title,ref_type,ref_id,scope,visibility,owner_user_id,updated_at)
                       values (%s,'flow_step',%s,'flow',%s,'private','private',%s,now())
                       on conflict (id) do update set title=excluded.title, updated_at=now()""",
                    (nid, label, FLOW_ID, USER),
                )
            # 3) 流转边（注意 graph_edge 主键 src,dst,relation）
            for src, dst, rel in EDGES:
                cur.execute(
                    """insert into mem.graph_edge
                       (src,dst,relation,weight,scope,visibility,owner_user_id,updated_at)
                       values (%s,%s,%s,1,'private','private',%s,now())
                       on conflict (src,dst,relation) do update set weight=1, updated_at=now()""",
                    (f"{FLOW_ID}:{src}", f"{FLOW_ID}:{dst}", rel, USER),
                )
            # 4) 面板可见副本（面板「记忆」页直接读，无需改后端）
            cur.execute(
                """insert into mem.doc (path,kind,title,body,hash,user_id,visibility,updated_at)
                   values (%s,'flow',%s,%s,%s,%s,'personal',now())
                   on conflict (path) do update set
                     title=excluded.title, body=excluded.body, hash=excluded.hash, updated_at=now()
                   where mem.doc.hash <> excluded.hash""",
                (DOC_PATH, FLOW_TITLE, body, digest, USER),
            )
            # 5) 留痕
            cur.execute(
                """insert into mem.task_event
                   (user_id,card_id,card_key,action,actor,note,ok,payload)
                   values (%s,%s,%s,%s,%s,%s,true,%s::jsonb)""",
                (USER, 106, FLOW_ID, "flow_materialize", ACTOR,
                 f"复用现有图表落库: {len(STEPS)}步/{len(EDGES)}边 + 面板可见 doc",
                 json.dumps({"flow_id": FLOW_ID, "doc_path": DOC_PATH, "decision": "A"}, ensure_ascii=False)),
            )
        conn.commit()
    print("\n落库完成: graph_node 头1+步%d, graph_edge %d, doc %s" % (len(STEPS), len(EDGES), DOC_PATH))


if __name__ == "__main__":
    main()
