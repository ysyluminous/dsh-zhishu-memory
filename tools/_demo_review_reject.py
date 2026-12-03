# -*- coding: utf-8 -*-
"""打回接线演练（t-20261202-cf9ae0）：建测试卡 → review_reject → 验证子卡/事件/状态。只建测试数据。"""
import sys, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import collab  # noqa: E402

TEST = "t-20261203-reviewdemo-0001"

# 清理旧演练残留
with collab._conn(collab.MEM_DSN) as c:
    with c.cursor() as cur:
        cur.execute("delete from mem.collab_task where user_id='owner' and id like 't-20261203-reviewdemo-%%'")
        c.commit()

created = collab.task_create(
    title="【演练】被打回的测试卡",
    kind="task", capability="code", parent_card="",
    brief={"acceptance": ["验收点A"], "do": ["做A"]},
    importance=3, urgency=3, user_id="owner")
tid = created["id"]
print("测试卡:", tid)

# 模拟执行方认领并完成
collab.claim(tid, ai_id="workbuddy", via="demo", user_id="owner")
collab.finish(tid, ok=True, anchor="mem.doc:demo", msg="自验通过", ai_id="workbuddy",
              user_id="owner", via="demo")
print("执行方 finish 后 state:", collab._one(
    "select state from mem.collab_task where user_id='owner' and id=%s", (tid,))["state"])

# 独立性校验：执行方不能自己打回
try:
    collab.review_reject(tid, reviewer_ai="workbuddy", reason="自测独立性",
                         user_id="owner", via="demo")
    print("!! 独立性校验未生效")
except ValueError as e:
    print("独立性校验 OK:", e)

# 验收方打回
res = collab.review_reject(tid, reviewer_ai="reviewer",
                           reason="验收点A未提供可复现证据",
                           evidence="accept/<date>-<tid>.md 第2节",
                           user_id="owner", via="demo")
print("打回结果:", json.dumps(res, ensure_ascii=False))

st = collab._one("select state,fail_code,fail_msg from mem.collab_task where user_id='owner' and id=%s", (tid,))
print("原卡:", dict(st))
sub = collab._one("select id,state,parent_card,title,ai_id from mem.collab_task where user_id='owner' and id=%s",
                  (res.get("sub_card"),))
print("子卡:", dict(sub))
logs = collab._rows("select event,ai_id,state_before,state_after,left(note,40) n "
                    "from mem.task_run_log where user_id='owner' and task_id=%s order by id", (tid,))
for r in logs:
    print("  log:", r["event"], r["ai_id"], r["state_before"], "->", r["state_after"], r["n"])

# 幂等复现
res2 = collab.review_reject(tid, reviewer_ai="reviewer", reason="重复打回",
                            user_id="owner", via="demo")
print("幂等:", json.dumps(res2, ensure_ascii=False))
