#!/usr/bin/env python3
"""把 29 张「待决策」老卡迁移成 4 条真请示 + 19 张执行任务。

用法（在 zhishu-mem-app 容器内跑，或本机有 MEM_DSN 时）：
    python tools/backfill_decisions_20261130.py            # dry-run，默认不写库
    python tools/backfill_decisions_20261130.py --apply    # 真正写库（事务）

依据：docs/ops/decision-backfill-dryrun-20261130.md（用户已认）。
原则：不删卡、不覆盖历史；每条受影响的卡写 task_event(action='retax') 留痕。
"""
import argparse
import hashlib
import json
import os
import sys
from datetime import datetime

try:
    import psycopg
except ImportError:
    sys.exit("需要 psycopg（在 zhishu-mem-app 容器内跑）")

DSN = os.environ.get("MEM_DSN", "")
USER = "owner"
ACTOR = "backfill-20261130"

# ── 4 条真请示（正文均 ≤400 汉字，遵守五段式）─────────────────────────
ASKS = [
    {
        "slug": "access-loopback",
        "title": "外网访问要不要收紧到本机",
        "priority": 15,
        "body": (
            "来龙去脉：11-26 出过一次端口暴露的事故，之后定了红线——运维站点只许本机访问。"
            "现在有 3 张整改单没做：把三个站点的端口改成只听本机、开防火墙、把数据库端口也收紧"
            "（本机地址 127.0.0.1 的意思是只有这台机器自己能连，局域网和公网都连不上）。"
            "卡在这的是一句确认：收了以后你从手机或局域网就访问不了这三个站和数据库了。"
            "不定的后果是红线一直挂着、审计过不了；定了有回退步骤，5 分钟能恢复。"
        ),
        "options": [
            {"key": "A", "label": "三处全收：端口只听本机+开防火墙+收紧数据库端口",
             "desc": "按事故后红线一次闭合，外部扫不到",
             "pros": "红线闭合，外部访问面收归本机，审计可关",
             "cons": "手机/局域网访问全断，要用得先连 VPN 或坐到本机前"},
            {"key": "B", "label": "只收数据库端口，三个站点先留",
             "desc": "数据库收紧，站点端口暂不动",
             "pros": "保住你日常访问，数据库先安全",
             "cons": "站点端口仍暴露，红线没闭合，下次审计还得再来"},
            {"key": "C", "label": "都先不动，只出方案",
             "desc": "本次只出方案，代码与配置一概不改",
             "pros": "零影响，今天不动任何东西",
             "cons": "红线继续挂着，整改项无法关闭"},
        ],
        "recommend": "推荐 A。红线是事故后定的，外部访问可以改走 SSH 隧道或本机；"
                     "如果确实要留手机访问，选 B 但要记一笔例外，别让它变成默认。",
        "source": "backfill/20261130",
        "anchor": "docs/ops/board-taxonomy-20261129.md 第七节 A 批；卡 id 2/4/6",
        "covers": [2, 4, 6],
    },
    {
        "slug": "rate-limit-threshold",
        "title": "限速阈值定多少",
        "priority": 20,
        "body": (
            "来龙去脉：网站之前被探测脚本打过，现在想加一道限速——同一个地址短时间请求太多就先拒绝"
            "（限速就是给访问频率设个上限，超了先挡一下）。规则已经写好：健康检查、图片、静态文件"
            "都放行，探测脚本也加了白名单。卡在这的只有一个数字：每分钟多少次算「太多」，这个只有你定。"
            "不定就没法上线，防护一直空着；定得太低会误伤正常访问，定得太高挡不住探测。"
        ),
        "options": [
            {"key": "A", "label": "每分钟 60 次",
             "desc": "同一地址每分钟超过 60 次请求开始拒绝",
             "pros": "正常浏览够用，能挡住简单探测",
             "cons": "有突发流量时可能被限"},
            {"key": "B", "label": "每分钟 120 次",
             "desc": "同一地址每分钟超过 120 次请求开始拒绝",
             "pros": "几乎不误伤正常访问",
             "cons": "慢速探测可能穿透"},
            {"key": "C", "label": "先只记日志不拒绝",
             "desc": "限速规则先 observations 模式，只记录不拦截",
             "pros": "零误伤，先看真实流量再定阈值",
             "cons": "这段时间没有实际防护"},
        ],
        "recommend": "推荐 C → A：先记一周日志看峰值，再按峰值的 2 倍定，多数情况落在 A 档。",
        "source": "backfill/20261130",
        "anchor": "docs/ops/board-taxonomy-20261129.md 第七节 D 批；卡 id 20",
        "covers": [20],
    },
    {
        "slug": "db-delete-authorization",
        "title": "数据库删除动作怎么授权",
        "priority": 10,
        "body": (
            "来龙去脉：数据库治理有 5 张整改单，其中 3 张（加索引、装统计插件、加主键）做法和验收"
            "都写清了，AI 可以直接干。剩下 2 张带删除：一张是把没人用的索引列清单给你签字后删，"
            "一张是日志按月归档、老日志删之前先全量备份。卡在这的是删除授权——删错了要从备份恢复，"
            "所以不能 AI 自己定。不授权就只能出清单不动手，库会一直胖下去；授权但保留签字，风险可控。"
        ),
        "options": [
            {"key": "A", "label": "逐条签字后删",
             "desc": "每条删除清单列给你，你签一条 AI 删一条，删前先备份",
             "pros": "每条你过目，删错能追责，可恢复",
             "cons": "你要读清单，分几次完成"},
            {"key": "B", "label": "只授权加索引/插件/主键，删除都暂缓",
             "desc": "非删除项立即做，删除项全部挂起",
             "pros": "零删除风险",
             "cons": "库继续膨胀，磁盘迟早告警"},
            {"key": "C", "label": "全权交给 AI 自动删",
             "desc": "不再逐条问，AI 按清单自行删除",
             "pros": "最省事，一次清完",
             "cons": "删错要从备份恢复，不建议"},
        ],
        "recommend": "推荐 A，配套「删前先备份」。这是 29 张里唯一有不可逆动作的一批，必须签字才动。",
        "source": "backfill/20261130",
        "anchor": "docs/ops/board-taxonomy-20261129.md 第七节 E 批；卡 id 32/38",
        "covers": [32, 38],
    },
    {
        "slug": "container-approval",
        "title": "41012 容器化四件待审怎么批",
        "priority": 25,
        "body": (
            "来龙去脉：11-26 事故后，41012 这个服务是继续放容器里跑还是迁回本机，当时你说「保留容器」，"
            "但配套的四件善后一直没逐条批：一条是红线例外（按对外暴露面而不是按是不是容器来判）、"
            "一条是事实台账、一条是三件落地加一次配置文件编码事故的记录、一条是自检报告。"
            "卡在这的是四张堆在「待你审」里没人点。不批的后果是审计痕迹不全、后面的人不知道当初"
            "为什么这么定；批了就归档，AI 接盘时能看到完整依据。"
        ),
        "options": [
            {"key": "A", "label": "四条全 pass",
             "desc": "四件待审全部通过，归档进台账",
             "pros": "台账闭合，审计痕迹保住，AI 接盘有依据",
             "cons": "认了红线例外的口径，以后同类情形照此办"},
            {"key": "B", "label": "只批例外+台账，事故和自检先留",
             "desc": "先定红线口径，事故记录与自检报告暂不批",
             "pros": "先定口径，风险小",
             "cons": "事故记录还挂着，痕迹不全"},
            {"key": "C", "label": "逐条细看再定",
             "desc": "四条各自展开，一条一条过",
             "pros": "最稳，不会误批",
             "cons": "四条都要读一遍，费时间"},
        ],
        "recommend": "推荐 A。四条都是记录性质、不改代码不动服务；"
                     "其中自检那条如果驳回，会自掉「未逐项批红」的证据。",
        "source": "backfill/20261130",
        "anchor": "41012 容器化待审卡 id 56/57/58/59",
        "covers": [56, 57, 58, 59],
    },
]

# 19 张执行任务：做法+验收已明确，移 AI 台待执行
TASK_IDS = [8, 10, 12, 14, 16, 18, 22, 24, 26, 28, 30, 34, 36, 40, 42, 44, 46, 48, 50]

# 请示卡的 card_key 稳定键
def ask_key(slug: str) -> str:
    return "ask-" + hashlib.sha1(slug.encode()).hexdigest()[:10]


def cn_len(s: str) -> int:
    return len([c for c in s if "\u4e00" <= c <= "\u9fff"])


def validate(conn) -> tuple[bool, str]:
    """前置校验：卡片存在且状态正确、ask_key 无冲突、请示字段完整。"""
    errs = []
    all_covers = [i for a in ASKS for i in a["covers"]]
    if len(set(all_covers)) != len(all_covers):
        errs.append("请示覆盖的卡 ID 有重复")
    if set(all_covers) & set(TASK_IDS):
        errs.append("请示覆盖卡与执行任务卡 ID 有交叉")

    ids = all_covers + TASK_IDS
    ph = ",".join(["%s"] * len(ids))
    got = {r[0]: r for r in conn.execute(
        f"select id,col,kind,closed,title from mem.task_board where id in ({ph})", ids).fetchall()}
    for i in ids:
        if i not in got:
            errs.append(f"卡 {i} 不存在")
        elif got[i][2] != "task" or got[i][1] != "waiting" or got[i][3]:
            errs.append(f"卡 {i} 不是打开的 waiting 工单：col={got[i][1]} kind={got[i][2]} closed={got[i][3]}")

    for a in ASKS:
        n = cn_len(a["body"])
        if n > 400:
            errs.append(f"请示「{a['title']}」正文 {n} 汉字，超过 400")
        if not a["recommend"].strip():
            errs.append(f"请示「{a['title']}」缺推荐")
        keys = [o["key"] for o in a["options"]]
        if len(set(keys)) != len(keys):
            errs.append(f"请示「{a['title']}」选项 key 重复")
        for o in a["options"]:
            for fld in ("label", "pros", "cons"):
                if not o.get(fld):
                    errs.append(f"请示「{a['title']}」选项 {o['key']} 缺 {fld}")
        k = ask_key(a["slug"])
        if conn.execute("select 1 from mem.ask where ask_key=%s", (k,)).fetchone():
            errs.append(f"ask_key 冲突：{k}")

    return (len(errs) == 0), "\n".join(errs) if errs else "全部校验通过"


def event(conn, card_id, to_col, note, payload):
    conn.execute(
        """insert into mem.task_event
           (user_id,card_id,card_key,action,from_col,to_col,actor,note,ok,payload,created_at)
           values (%s,%s,%s,'retax','waiting',%s,%s,%s,true,%s::jsonb,now())""",
        (USER, card_id, f"card-{card_id}", to_col, ACTOR, note,
         json.dumps(payload, ensure_ascii=False, default=str)),
    )


def apply(conn):
    created = []
    # 1) 4 条请示 → mem.ask + 请示卡
    for a in ASKS:
        k = ask_key(a["slug"])
        arow = conn.execute(
            """insert into mem.ask
               (ask_key,title,body,options,recommend,priority,source,anchor,status,due_at,created_at,updated_at)
               values (%s,%s,%s,%s::jsonb,%s,%s,%s,%s,'pending',now() + interval '60 minutes',now(),now())
               returning id,ask_key""",
            (k, a["title"], a["body"], json.dumps(a["options"], ensure_ascii=False),
             a["recommend"], a["priority"], a["source"], a["anchor"]),
        ).fetchone()
        ask_id, ask_key_val = arow[0], arow[1]
        card = conn.execute(
            """insert into mem.task_board
               (user_id,card_key,kind,title,detail,batch,wo,source,anchor,col,
                blocked_reason,owner,order_idx,payload,created_by,updated_by,created_at,updated_at)
               values (%s,%s,'ask',%s,%s,'backfill','',%s,%s,'waiting','',
                       'owner',0,'{}'::jsonb,%s,%s,now(),now())
               returning id""",
            (USER, f"ask-{ask_id}", a["title"], a["recommend"], a["source"],
             a["anchor"], ACTOR, ACTOR),
        ).fetchone()
        card_id = card[0]
        conn.execute("update mem.ask set card_id=%s where id=%s", (card_id, ask_id))
        event(conn, card_id, "waiting", f"新建请示覆盖卡 {a['covers']}", {"ask_key": k, "slug": a["slug"]})
        created.append((k, card_id))

        # 被覆盖的老卡：标 blocked_reason 指向新请示，留 retax 痕迹（不删、不改 col）
        cover_ids = a["covers"]
        ph = ",".join(["%s"] * len(cover_ids))
        old = conn.execute(f"select id,card_key from mem.task_board where id in ({ph})", cover_ids).fetchall()
        for o in old:
            old_id = o[0]
            conn.execute(
                "update mem.task_board set blocked_reason=%s, updated_by=%s, updated_at=now() where id=%s",
                (f"已归请示 {k}（见决策列）", ACTOR, old_id),
            )
            event(conn, old_id, "waiting", f"归入请示 {k}", {"ask_key": k, "role": "covered"})

    # 2) 19 张执行任务 → running / owner=ai
    ph = ",".join(["%s"] * len(TASK_IDS))
    tasks = conn.execute(
        f"select id,card_key from mem.task_board where id in ({ph})", TASK_IDS).fetchall()
    for t in tasks:
        task_id = t[0]
        conn.execute(
            """update mem.task_board
               set col='running', owner='ai', blocked_reason='', done_at=null,
                   updated_by=%s, updated_at=now()
               where id=%s""",
            (ACTOR, task_id),
        )
        event(conn, task_id, "running", "做法与验收已明确，转 AI 台待执行", {"role": "executor"})

    return created, len(tasks)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真正写库（默认 dry-run）")
    args = ap.parse_args()
    if not DSN:
        sys.exit("缺少 MEM_DSN")

    with psycopg.connect(DSN, connect_timeout=10) as conn:
        ok, msg = validate(conn)
        print("=== 前置校验 ===")
        print(msg)
        if not ok:
            print("校验失败，不执行"); return 1

        print(f"\n=== 计划 ===\n请示 {len(ASKS)} 条 / 覆盖老卡 {sum(len(a['covers']) for a in ASKS)} 张 / 执行任务 {len(TASK_IDS)} 张")
        for a in ASKS:
            print(f"  · {ask_key(a['slug'])}  {a['title']}  (覆盖 {a['covers']})")
        print("  · 执行任务 ID:", TASK_IDS)

        if not args.apply:
            print("\n[dry-run] 未写库。加 --apply 才执行。")
            return 0

        with conn.transaction():
            created, ntask = apply(conn)
        print(f"\n[apply 完成] 新建请示 {len(created)} 条，执行任务转 AI 台 {ntask} 张，留痕已写。")

    return 0


if __name__ == "__main__":
    sys.exit(main())
