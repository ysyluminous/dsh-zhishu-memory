#!/usr/bin/env python3
"""
把「流程数据库」思路落库，并按方案 5.1 演示一次真实自动拆解（2026-11-30）。

默认 dry-run，只打印将要写入的卡片；--apply 才写库。
写库走 app.task_board.create_card / app.asks.create_ask，自带 audit 留痕；
拆解另写 task_event(action='split')，思路卡 detail 追加「已拆成 N 条」。

请示卡走 create_ask 的五段式（带 2~3 个带代价的选项 + 明确推荐），
保证看板点开就能看懂、能拍板 —— 不复现上一轮「29 张没选项」的坑。
"""
from __future__ import annotations

import json
import os
import sys

APP_HOME = os.environ.get("APP_HOME", "/app")
if APP_HOME not in sys.path:
    sys.path.insert(0, APP_HOME)

APPLY = "--apply" in sys.argv
USER = "owner"
ACTOR = "page-split-demo"
PLAN_KEY = "flowdb-plan-20261130"
PARENT = "docs/ops/ai-session-orchestration-20261130.md §5.1"

PLAN = {
    "card_key": PLAN_KEY,
    "kind": "plan",
    "col": "plan",
    "gate": "none",
    "owner": "owner",
    "source": "page-quick",
    "title": "流程数据库：流转图入库、在线显示、能复刻能增改",
    "detail": "\n".join([
        "【来源】用户 2026-11-30 原话：新增一个流程数据库，能在线显示，复刻这个流程，后续可增量维护、新增别的流程。",
        "【要什么】①把刚画的多AI夜间协同流转图作为第一条流程入库；②面板能在线显示流程图；③能复刻（一键复制成新流程）；④能增量维护（改/加/删步骤）和新增别的流程。",
        "【为什么】流转图现在只是文档里的一张图和聊天里的一张图，改一次要翻文档、换个 AI 就丢；入库后所有 AI 照同一份流程干活，改一处全员同步。",
        "【约束】不动现有 #tasks 三列与会话列；会话原文仍留 omnihist，mem 只存定义与元数据；本地模型单槽、连夜禁重启两条红线照旧。",
        "【希望结果】人只描述流程，AI 拆成可执行步骤；流程可版本、可复刻、可增量维护；运行态（哪步在跑/谁在跑）能在线看到。",
    ]),
}

# 有明确验收口径、无不可逆动作、无共享路径写冲突 → 执行任务
CHILDREN = [
    {
        "card_key": "flowdb-clone-20261130",
        "kind": "task", "col": "running", "gate": "none", "owner": "ai",
        "source": "auto-split",
        "title": "复刻多AI流转图为第一条流程",
        "detail": "把方案 §5 的七步流转图（人写思路→AI拆解→派工→单槽执行→看门狗→验收→日报）作为第一条流程定义入库，节点/边/角色/门禁齐全，供后续复刻与在线显示。",
        "accept_criteria": [
            "7 个节点与流转边全部入库，能在库里按流程 id 查回完整定义",
            "每个节点写明执行者（人/远端/本地）、门禁类型、产物路径",
            "复刻测试：复制该流程生成新 id，原流程不变",
        ],
    },
    {
        "card_key": "flowdb-ui-20261130",
        "kind": "task", "col": "running", "gate": "none", "owner": "ai",
        "source": "auto-split",
        "title": "面板加流程页：在线显示流程图",
        "detail": "面板新增「流程」菜单页，列出已入库流程，点开显示节点+边+状态；不改动 #tasks 现有三列与会话列。",
        "accept_criteria": [
            "菜单能看到流程列表，点开能看到节点与连线",
            "HTTP 200、无运行时异常（跑 logs/smoke_browser.py）",
            "现有 #tasks 视图不受影响",
        ],
    },
    {
        "card_key": "flowdb-crud-20261130",
        "kind": "task", "col": "running", "gate": "none", "owner": "ai",
        "source": "auto-split",
        "title": "流程增量维护与新增别的流程",
        "detail": "提供流程/步骤/边的增删改：能新增一条别的流程、改某步执行者或门禁、加一条分支，全部写 task_event 留痕，不动存量数据。",
        "accept_criteria": [
            "能新增一条测试流程并在面板看到",
            "改一步/加一 edge 后旧版本可追溯（版本号或留痕）",
            "重复执行不产生重复流程（幂等键）",
        ],
    },
]

# 要人给方案/签字 → 正式请示（五段式，带选项，点开就能看懂）
ASK = {
    "title": "流程存哪儿？",
    "body": (
        "这事怎么来的：你想把流转图入库、能复刻能增改。\n"
        "现在卡在哪：库里已有 graph_node/graph_edge（9000+ 节点）和 idea/idea_step，能直接拿来当流程节点和边；"
        "但它们没有版本字段、说明只能塞文本，复刻和增量维护会别扭。\n"
        "定与不定的后果：不定就先按复用做，后面想复刻/版本管理时还得迁一次；定了就一次到位。"
    ),
    "options": [
        {
            "key": "A",
            "label": "复用现有图表，零建表",
            "desc": "graph_node + graph_edge 用 kind='flow' 隔离，今天就能出图。",
            "pros": "不改表结构、当天可见、与已有图查询打通",
            "cons": "没有版本字段，步骤说明只能塞 text，复刻/回滚要自己造",
        },
        {
            "key": "B",
            "label": "新建轻量流程表",
            "desc": "mem.flow / flow_step / flow_edge 三张表，payload 用 jsonb，带版本号。",
            "pros": "复刻、版本、增量维护天然支持，不污染知识图谱",
            "cons": "要建 3 张表 + 一个接口，今天做不完；但不动存量表",
        },
        {
            "key": "C",
            "label": "先 A 后 B，分两步",
            "desc": "先复用把显示跑通，确认好用后再迁到独立表。",
            "pros": "最快看到效果，需求错了改动小",
            "cons": "中间要迁一次，两套口径并存一阵子",
        },
    ],
    "recommend": "推荐 B：你要的复刻+增量维护+新增别的流程都要结构和版本，独立表一次到位反而省事；复用图表省了建表，后面还是得迁。",
    "priority": 50,
    "source": "方案5.1自动拆解",
    "anchor": PARENT,
    "with_card": True,
}

# 只缺一个事实 → 关注卡（不猜）
ATTENTION = {
    "card_key": "flowdb-runtime-20261130",
    "kind": "plan", "col": "attention", "gate": "info", "owner": "owner",
    "source": "auto-split",
    "title": "待定：流程运行态从哪取",
    "detail": (
        "【缺什么】流程要在线显示「跑到哪一步、谁在跑、心跳新不新」，但数据源没定。\n"
        "【候选】①mem.conv.meta（方案 §3 已有 tool/status/heartbeat 约定）；"
        "②mem.task_board 的任务卡状态；③两者合并。\n"
        "【不猜】在流程存哪（请示 A/B/C）拍板前不定这个，避免两套口径。\n"
        f"【出处】{PARENT}"
    ),
}


def main() -> None:
    from app.task_board import create_card
    from app.asks import create_ask
    import psycopg

    print("=== 模式 ===", "APPLY（写库）" if APPLY else "DRY-RUN（不写库）")
    print("\n[思路卡]", PLAN["title"])
    print("  detail 字数:", len(PLAN["detail"]))
    print("\n[拆出的子卡]")
    for c in CHILDREN:
        print(f"  - [{c['col']}/{c['owner']}] {c['title']}  验收{len(c['accept_criteria'])}条")
    print(f"\n[请示卡] {ASK['title']}  选项{len(ASK['options'])}个  推荐={ASK['recommend'][:20]}…")
    print(f"[关注卡] {ATTENTION['title']}")

    if not APPLY:
        print("\n dry-run 结束，未写库。要落库加 --apply")
        return

    dsn = os.environ["MEM_DSN"]
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            # 幂等：本脚本重复跑不产生重复卡
            keys = [PLAN_KEY] + [c["card_key"] for c in CHILDREN] + [ATTENTION["card_key"]]
            cur.execute(
                "select card_key from mem.task_board where card_key = any(%s)", (keys,)
            )
            exists = {r[0] for r in cur.fetchall()}
            cur.execute("select id from mem.ask where title = %s", (ASK["title"],))
            ask_exists = cur.fetchone()

    created: list[int] = []
    if PLAN_KEY not in exists:
        r = create_card(USER, PLAN, ACTOR)
        if not r.get("ok"):
            raise SystemExit(f"思路卡写入失败: {r.get('error')}")
        parent_id = r["row"]["id"]
        created.append(parent_id)
    else:
        with psycopg.connect(dsn) as conn:
            parent_id = conn.execute(
                "select id from mem.task_board where card_key = %s", (PLAN_KEY,)
            ).fetchone()[0]

    split_note = []
    payload = {"parent_plan_id": parent_id, "parent_card_key": PLAN_KEY, "split_by": ACTOR}
    for c in CHILDREN:
        if c["card_key"] in exists:
            continue
        body = dict(c)
        body["payload"] = dict(payload)
        r = create_card(USER, body, ACTOR)
        if not r.get("ok"):
            raise SystemExit(f"子卡 {c['card_key']} 写入失败: {r.get('error')}")
        cid = r["row"]["id"]
        created.append(cid)
        split_note.append(c["title"])
        _audit_split(cid, c["card_key"], dsn, "执行任务")

    if ATTENTION["card_key"] not in exists:
        body = dict(ATTENTION)
        body["payload"] = dict(payload)
        r = create_card(USER, body, ACTOR)
        if not r.get("ok"):
            raise SystemExit(f"关注卡写入失败: {r.get('error')}")
        created.append(r["row"]["id"])
        split_note.append(ATTENTION["title"])
        _audit_split(r["row"]["id"], ATTENTION["card_key"], dsn, "关注")

    ask_id = None
    if not ask_exists:
        r = create_ask(USER, ASK, ACTOR)
        if not r.get("ok"):
            raise SystemExit(f"请示写入失败: {r.get('error')}")
        ask_id = r.get("ask_id") or r.get("id")
        split_note.append(ASK["title"] + "（请示）")

    # 思路卡 detail 追加拆解摘要（不覆盖原文）
    if split_note:
        addition = "\n\n【AI 自动拆解】已拆成 %d 条：\n%s\n请示类夜间跳过，执行类当前无调度器不会自动跑。" % (
            len(split_note), "\n".join(f"- {t}" for t in split_note)
        )
        with psycopg.connect(dsn) as conn:
            conn.execute(
                "update mem.task_board set detail = detail || %s, updated_at = now() where id = %s",
                (addition, parent_id),
            )
            conn.execute(
                """insert into mem.task_event
                   (user_id, card_id, card_key, action, from_col, to_col, actor, note, ok, payload)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,true,%s::jsonb)""",
                (USER, parent_id, PLAN_KEY, "split_done", "", "plan", ACTOR,
                 f"自动拆解 {len(split_note)} 条",
                 json.dumps({"children": split_note, "ask_id": ask_id}, ensure_ascii=False)),
            )
    print("\n落库完成，新增卡 id:", created, "请示:", ask_id)


def _audit_split(card_id: int, card_key: str, dsn: str, note: str) -> None:
    import json
    import psycopg
    with psycopg.connect(dsn) as conn:
        conn.execute(
            """insert into mem.task_event
               (user_id, card_id, card_key, action, from_col, to_col, actor, note, ok, payload)
               values (%s,%s,%s,%s,%s,%s,%s,%s,true,%s::jsonb)""",
            (USER, card_id, card_key, "split", "", "", ACTOR,
             f"由思路卡 {PLAN_KEY} 拆出的{note}",
             json.dumps({"parent_card_key": PLAN_KEY, "rule": PARENT}, ensure_ascii=False)),
        )


if __name__ == "__main__":
    main()
