#!/usr/bin/env python3
"""批完之后收口：关掉 10 张被请示覆盖的老卡，并为「外网访问」补一条具体清单请示。

用法（在 zhishu-mem-app 容器内跑）：
    python tools/close_covered_decisions_20261130.py            # dry-run
    python tools/close_covered_decisions_20261130.py --apply    # 事务写库

背景：29 张老卡已迁移成 4 条请示 + 19 张执行任务；4 条请示已批，但 10 张被覆盖的
老卡仍停在 waiting 且没有 ask 记录，所以面板里点开「没有选项、也看不懂」。
本脚本不删卡，只把它们标成已关闭留痕；其中「外网访问」那条批答附言明确要求
「描述具体些我再批」，因此单独重开一条带具体清单的请示。
"""
import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

try:
    import psycopg
except ImportError:
    sys.exit("需要 psycopg（在 zhishu-mem-app 容器内跑）")

DSN = os.environ.get("MEM_DSN", "")
USER = "owner"
ACTOR = "close-covered-20261130"

COVERS = {
    2: "ask-85695fd9ed", 4: "ask-85695fd9ed", 6: "ask-85695fd9ed",
    20: "ask-07255e3b1f",
    32: "ask-45c78e37b2", 38: "ask-45c78e37b2",
    56: "ask-2ca88782d6", 57: "ask-2ca88782d6",
    58: "ask-2ca88782d6", 59: "ask-2ca88782d6",
}

FOLLOWUP_SLUG = "access-loopback-specifics-v1"
FOLLOWUP = {
    "title": "三站端口收紧清单确认",
    "priority": 20,
    "body": (
        "来龙去脉：之前那条「外网访问要不要收紧到本机」你选了 A，但附言写的是"
        "「不知道哪三个端口、哪3个站，描述具体些我再批」。现在写清楚：三个前端站是"
        "智枢 41000、国学 41001、财富 41002，配套 API 是 41010 和 41011，数据库是 <prod-port>。"
        "本机地址 127.0.0.1 的意思是只有这台电脑自己能连，局域网和公网都连不上；"
        "SSH 隧道的意思是先登到这台机器，再从机器上打开页面。"
        "不定就没有授权，整改一直挂着；定了手机/局域网直连会断，但能用 SSH 隧道替代，回退 5 分钟。"
    ),
    "options": [
        {"key": "A", "label": "三前端+API+数据库全收",
         "desc": "41000/41001/41002/41010/41011/<prod-port> 全部只听 127.0.0.1，并开本机防火墙",
         "pros": "事故后红线一次闭合，外部扫不到，审计可关",
         "cons": "手机和局域网直连全断，要用得先连 SSH 隧道或坐到本机前"},
        {"key": "B", "label": "只收数据库和 API",
         "desc": "先收紧 <prod-port>、41010、41011，三个前端 41000/41001/41002 暂留",
         "pros": "数据库和接口先安全，前端页面还能从局域网打开",
         "cons": "前端端口仍暴露，红线没完全闭合，下次审计还要再批"},
        {"key": "C", "label": "只收数据库 <prod-port>",
         "desc": "只动数据库端口，前端和 API 都不动",
         "pros": "影响面最小，外部数据库工具先挡住",
         "cons": "三个前端和 API 仍暴露，整改基本没推进"},
    ],
    "recommend": "推荐 A。清单已经写具体，红线也是事故后定的；如果确实要留手机访问，选 B 并记一笔例外，别让它变成默认。",
    "source": "backfill/20261130-close-covered",
    "anchor": "卡 id 2/4/6；ask-85695fd9ed 批答附言「描述具体些我再批」；docs/ops/board-taxonomy-20261129.md 第七节 A 批",
}


def ask_key(slug: str) -> str:
    return "ask-" + hashlib.sha1(slug.encode()).hexdigest()[:10]


def cn_len(s: str) -> int:
    return len([c for c in s if "\u4e00" <= c <= "\u9fff"])


def event(conn, card_id, to_col, note, payload):
    conn.execute(
        """insert into mem.task_event
           (user_id,card_id,card_key,action,from_col,to_col,actor,note,ok,payload,created_at)
           values (%s,%s,%s,'retax','waiting',%s,%s,%s,true,%s::jsonb,now())""",
        (USER, card_id, f"card-{card_id}", to_col, ACTOR, note,
         json.dumps(payload, ensure_ascii=False, default=str)),
    )


def validate(conn) -> tuple[bool, str]:
    errs = []
    ids = list(COVERS)
    ph = ",".join(["%s"] * len(ids))
    got = {r[0]: r for r in conn.execute(
        f"select id,col,kind,closed from mem.task_board where id in ({ph})", ids).fetchall()}
    for i in ids:
        if i not in got:
            errs.append(f"老卡 {i} 不存在")
        elif got[i][1] != "waiting" or got[i][2] != "task" or got[i][3]:
            errs.append(f"老卡 {i} 状态异常：col={got[i][1]} kind={got[i][2]} closed={got[i][3]}")

    keys = list(set(COVERS.values()))
    ph = ",".join(["%s"] * len(keys))
    asks = {r[0]: r for r in conn.execute(
        f"select ask_key,status,title,answer_key,answer_note,card_id from mem.ask where ask_key in ({ph})", keys).fetchall()}
    for k in keys:
        if k not in asks:
            errs.append(f"请示 {k} 不存在")
        elif asks[k][1] != "answered":
            errs.append(f"请示 {k} 未批答：status={asks[k][1]}")

    k = ask_key(FOLLOWUP_SLUG)
    if conn.execute("select 1 from mem.ask where ask_key=%s", (k,)).fetchone():
        errs.append(f"补请示 ask_key 已存在：{k}")
    n = cn_len(FOLLOWUP["body"])
    if n > 400:
        errs.append(f"补请示正文 {n} 汉字，超过 400")
    for o in FOLLOWUP["options"]:
        for fld in ("label", "desc", "pros", "cons"):
            if not o.get(fld):
                errs.append(f"补请示选项 {o['key']} 缺 {fld}")
    if not FOLLOWUP["recommend"].strip():
        errs.append("补请示缺推荐")
    return (not errs), "\n".join(errs) if errs else "校验通过：10 张老卡在 waiting、4 条请示已批、补请示 key 无冲突"


def apply(conn) -> tuple[int, str]:
    keys = list(set(COVERS.values()))
    ph = ",".join(["%s"] * len(keys))
    asks = {r[0]: r for r in conn.execute(
        f"select ask_key,title,answer_key,answer_note,answered_at,card_id from mem.ask where ask_key in ({ph})", keys).fetchall()}

    closed = 0
    for card_id, k in sorted(COVERS.items()):
        a = asks[k]
        title, ans, note = a[1], a[2] or "", a[3] or ""
        answered = a[4]
        at = answered.strftime("%Y-%m-%d %H:%M") if isinstance(answered, datetime) else str(answered or "")
        old = conn.execute(
            "select detail from mem.task_board where id=%s", (card_id,)).fetchone()[0] or ""
        suffix = (
            f"\n\n【已归档】本卡已于迁移时并入请示「{title}」（{k}），该请示 {at} 批答：选项 {ans}。"
            + (f"批答附言：{note.strip()}" if note.strip() else "")
            + " 本卡不再需要单独决策，已关闭留痕，原文保留。"
        )
        conn.execute(
            """update mem.task_board
               set col='done', closed=true, done_at=now(), gate='none',
                   blocked_reason=%s, detail=%s, updated_by=%s, updated_at=now()
               where id=%s""",
            (f"已批答并入 {k}（见详情）", old + suffix, ACTOR, card_id),
        )
        event(conn, card_id, "done", "老卡归档：已并入已批请示", {
            "ask_key": k, "answer_key": ans, "answer_note": note,
        })
        closed += 1

    k = ask_key(FOLLOWUP_SLUG)
    arow = conn.execute(
        """insert into mem.ask
           (ask_key,title,body,options,recommend,priority,source,anchor,status,due_at,created_at,updated_at)
           values (%s,%s,%s,%s::jsonb,%s,%s,%s,%s,'pending',now() + interval '60 minutes',now(),now())
           returning id""",
        (k, FOLLOWUP["title"], FOLLOWUP["body"], json.dumps(FOLLOWUP["options"], ensure_ascii=False),
         FOLLOWUP["recommend"], FOLLOWUP["priority"], FOLLOWUP["source"], FOLLOWUP["anchor"]),
    ).fetchone()
    ask_id = arow[0]
    card = conn.execute(
        """insert into mem.task_board
           (user_id,card_key,kind,title,detail,batch,wo,source,anchor,col,
            blocked_reason,owner,order_idx,payload,created_by,updated_by,created_at,updated_at,
            gate,ask_key,accept_criteria)
           values (%s,%s,'ask',%s,%s,'backfill','',%s,%s,'waiting','',
                   'owner',0,%s::jsonb,%s,%s,now(),now(),'decide',%s,'[]'::jsonb)
           returning id""",
        (USER, f"ask-{ask_id}", FOLLOWUP["title"], FOLLOWUP["recommend"],
         FOLLOWUP["source"], FOLLOWUP["anchor"],
         json.dumps({"followup": True, "covered": [2, 4, 6]}, ensure_ascii=False),
         ACTOR, ACTOR, k),
    ).fetchone()
    new_card_id = card[0]
    conn.execute("update mem.ask set card_id=%s where id=%s", (new_card_id, ask_id))
    event(conn, new_card_id, "waiting", "补具体清单重开请示", {"ask_key": k, "covered": [2, 4, 6]})
    return closed, k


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
            return 1
        if not args.apply:
            print("\n[dry-run] 计划：关闭 10 张老卡 + 补 1 条具体清单请示；未写库。加 --apply 才执行。")
            return 0
        with conn.transaction():
            closed, k = apply(conn)
        print(f"\n[apply 完成] 已关闭老卡 {closed} 张；补请示 {k} 已进待决策。")


if __name__ == "__main__":
    sys.exit(main())
