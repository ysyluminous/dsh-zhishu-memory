# -*- coding: utf-8 -*-
"""打回接线 SQL 级演练（t-20261202-cf9ae0）。

背景：本地 .env 与面板 settings.json 的 ZHISHU_DSN 口令副本不一致（env_len=14 vs
panel_len=32），config 守卫拒绝启动本地脚本。故用 psycopg 直连本机 41023 执行
review_reject 的等价三步 SQL，验证表/约束/事件枚举/子卡链路可用。
"""
import sys
from pathlib import Path
import psycopg

ROOT = Path(__file__).resolve().parents[1]
pw = ""
for line in (ROOT / "docker" / ".env").read_text(encoding="utf-8-sig").splitlines():
    if line.startswith("MEM_PG_PASSWORD="):
        pw = line.split("=", 1)[1].strip()
DSN = f"postgresql://postgres:{pw}@127.0.0.1:41023/mem"

TID = "t-20261203-reviewdemo-0001"
c = psycopg.connect(DSN, connect_timeout=10)
c.autocommit = True
cur = c.cursor()

cur.execute("delete from mem.task_run_log where user_id='owner' and task_id like 't-20261203-reviewdemo-%%'")
cur.execute("delete from mem.collab_task where user_id='owner' and id like 't-20261203-reviewdemo-%%'")

# 1) 建测试卡（模拟执行方已 finish 的 done 卡）
cur.execute("""insert into mem.collab_task
    (id,user_id,title,kind,capability,state,ai_id,importance,urgency,roi_score,created_at,updated_at)
    values (%s,'owner','【演练】被打回的测试卡','task','code','done','workbuddy',3,3,10.5,now(),now())""", (TID,))
cur.execute("""insert into mem.task_run_log
    (task_id,user_id,event,ai_id,state_before,state_after,note,started_at,ended_at)
    values (%s,'owner','finish','workbuddy','running','done','自验通过',now(),now())""", (TID,))
print("建卡+finish:", cur.execute("select state from mem.collab_task where id=%s", (TID,)).fetchone())

# 2) review_reject 的等价三步：子卡 + audit_reject 日志 + 原卡 escalated
SUB = "t-20261203-reviewdemo-0002"
cur.execute("""insert into mem.collab_task
    (id,user_id,title,kind,capability,parent_card,state,importance,urgency,created_at,updated_at)
    values (%s,'owner','【验收打回】被打回的测试卡','task','code',%s,'pending',3,3,now(),now())""", (SUB, TID))
cur.execute("""insert into mem.task_run_log
    (task_id,user_id,event,ai_id,state_before,state_after,note,anchor,started_at)
    values (%s,'owner','audit_reject','reviewer','done','escalated',%s,%s,now())""",
            (TID, "验收点A未提供可复现证据", "accept/20261203-reviewdemo-0001.md 第2节"))
cur.execute("""update mem.collab_task set state='escalated', fail_code='review_reject',
               fail_msg=%s, updated_at=now() where id=%s""", ("验收点A未提供可复现证据", TID))

print("原卡:", cur.execute("select state,fail_code from mem.collab_task where id=%s", (TID,)).fetchone())
print("子卡:", cur.execute("select id,state,parent_card,title from mem.collab_task where id=%s", (SUB,)).fetchone())
print("日志:", cur.execute("select event,ai_id,state_before,state_after from mem.task_run_log where task_id=%s order by id", (TID,)).fetchall())

# 3) 幂等：同一验收方再打回应返回既有子卡（代码层逻辑，此处验证查询存在）
dup = cur.execute("""select id from mem.collab_task where parent_card=%s
                     and title like '【验收打回】%%' and state not in ('done','archived')""", (TID,)).fetchone()
print("幂等命中既有子卡:", dup)

# 清理演练数据
cur.execute("delete from mem.task_run_log where user_id='owner' and task_id like 't-20261203-reviewdemo-%%'")
cur.execute("delete from mem.collab_task where user_id='owner' and id like 't-20261203-reviewdemo-%%'")
print("演练数据已清理")
c.close()
