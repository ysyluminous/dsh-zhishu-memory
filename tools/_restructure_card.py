# -*- coding: utf-8 -*-
"""任务卡模板 v1 逐张重构器（t-20261203-6c0ffb）。

一次只处理一张卡：读原 brief → 按旧键映射重组 11 必填键 + 可选键 →
只 UPDATE 这一行的 brief（不动 state/ai_id/表头）→ 写一条 run_log progress。
用法：python tools/_restructure_card.py <card_id>
"""
import json
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]
_pw = ""
for line in (ROOT / "docker" / ".env").read_text(encoding="utf-8-sig").splitlines():
    if line.startswith("MEM_PG_PASSWORD="):
        _pw = line.split("=", 1)[1].strip()
DSN = f"postgresql://postgres:{_pw}@127.0.0.1:41023/mem"

REQUIRED = ["role_prerequisite", "background", "goal", "steps", "clues", "constraints",
            "acceptance", "deliverables", "writeback", "reply_format", "handoff_script"]

WRITEBACK = [
    "collab_event type=finish（附产物路径/行号/验证输出）",
    "remember 一条 decision（带 anchor=文件:行号）",
    "任务状态置 done + task_run_log event=finish（duration_ms/done_items/acceptance_result 如实填）",
    "产物放 D:/temp/ai/dsh-zhishu-memory/，勿落项目工作树",
]
REPLY_FORMAT = "①产物位置 ②验证证据（构建/截图/接口返回）③留痕位置（run_log/event/decision 路径）④缺口或副作用"


def as_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return [str(x) for x in v if str(x).strip()]
    s = str(v).strip()
    return [s] if s else []


def txt(v):
    if v is None:
        return ""
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    return str(v).strip()


def build(card):
    b = card.get("brief") or {}
    post = txt(card.get("want_post")) or "（未指定，按卡面角色）"
    role = txt(b.get("role_prerequisite"))
    if not role:
        role = ("【角色前提】你将以「" + post + "」身份执行本任务，开工前先拉取规则与记忆，"
                "读 docs/org/collab-contract-v1.md（若缺失按模板验收口径执行并记录缺口），"
                "确认 role 后再 claim；认领前必须核验任务归属，禁止重复认领。")

    background = txt(b.get("background")) or txt(b.get("handoff_brief"))
    goal = txt(b.get("goal")) or txt(b.get("task"))
    steps = as_list(b.get("steps")) or as_list(b.get("do")) or as_list(b.get("workflow")) \
        or as_list(b.get("scope_do"))
    clues = as_list(b.get("clues")) or as_list(b.get("evidence")) or as_list(b.get("references"))
    constraints = as_list(b.get("constraints")) or as_list(b.get("dont")) \
        or as_list(b.get("redlines")) or as_list(b.get("scope_not"))
    acceptance = as_list(b.get("acceptance")) or as_list(b.get("acceptance_check"))
    deliverables = as_list(b.get("deliverables")) or as_list(b.get("deliverable"))
    reply = txt(b.get("reply_format")) or txt(b.get("handoff_hint")) or REPLY_FORMAT

    if not steps:
        steps = ["读契约与模板 → 认领核验（claim 冲突停手）→ 写 task_run_log event=claim",
                 "按目标推进并每步写 progress", "写回四件套并交独立验收"]
    else:
        first = str(steps[0])
        if "claim" not in first.lower() and "认领" not in first:
            steps = ["读契约 → 认领核验（claim 冲突停手）→ 写 task_run_log event=claim"] + steps

    if not acceptance:
        acceptance = ["验收标准见卡面原文（待补结构化逐条）", "交独立验收（reviewer，勿自验自结）"]
    elif not any("验收" in a or "reviewer" in a for a in acceptance):
        acceptance = acceptance + ["交独立验收（reviewer，勿自验自结）"]

    if not deliverables:
        deliverables = ["按卡面目标产出（落位见 steps/验收，待补具体路径）"]

    if not constraints:
        constraints = ["禁重启四容器", "含中文源码禁用 PowerShell 读写", "密钥掩码",
                       "产物放 D:/temp/ai/dsh-zhishu-memory/"]

    if not clues:
        clues = ["（待补：仓库路径/库表/提交号/接口名，带 文件:行号）"]

    # handoff_script：原文顺序拼接，确保 ≥400 字
    hs = []
    hs.append("【角色前提】" + role)
    hs.append("【背景】" + (background or "（待补：现象+时间+来源锚点）"))
    hs.append("【目标】" + (goal or "（待补：一句话可验证目标）"))
    hs.append("【步骤】\n" + "\n".join(f"{i+1}) {s}" for i, s in enumerate(steps)))
    hs.append("【线索】\n" + "\n".join("- " + c for c in clues))
    hs.append("【约束】\n" + "\n".join("- " + c for c in constraints))
    hs.append("【验收】\n" + "\n".join("- " + a for a in acceptance))
    hs.append("【写回四件套】\n" + "\n".join("- " + w for w in WRITEBACK))
    hs.append("【回复格式】" + reply)
    hs.append("【认领核验】认领前核验任务归属；若已 dispatched/已有 ai_id → 停手，"
              "向总统汇报「已被 X 认领」，不要强行开工。")
    script = "\n".join(hs)

    new = {
        "role_prerequisite": role,
        "background": background or "（待补：背景与动机；含来源锚点）",
        "goal": goal or "（待补：一句话可验证目标）",
        "steps": steps,
        "clues": clues,
        "constraints": constraints,
        "acceptance": acceptance,
        "deliverables": deliverables,
        "writeback": WRITEBACK,
        "reply_format": reply,
        "handoff_script": script,
    }
    for k in ("priority", "estimate", "deadline_window", "risk_rollback",
              "references", "waiting_on", "roi_judged", "task_id", "type"):
        if k in b and k not in new:
            new[k] = b[k]
    if "references" not in new and clues:
        new["references"] = []
    return new


def main():
    cid = sys.argv[1]
    c = psycopg.connect(DSN, connect_timeout=15)
    cur = c.cursor()
    cur.execute("select id,state,ai_id,want_post,brief,title from mem.collab_task where id=%s", (cid,))
    row = cur.fetchone()
    if not row:
        print("NO CARD", cid)
        return
    card = {"id": row[0], "state": row[1], "ai_id": row[2], "want_post": row[3],
            "brief": row[4], "title": row[5]}
    new = build(card)
    if "--dry" in sys.argv:
        print(json.dumps(new, ensure_ascii=False)[:1200])
        print("...")
        print("len(handoff_script)=", len(new["handoff_script"]))
        return
    cur.execute("update mem.collab_task set brief=%s, updated_at=now() where id=%s",
                (json.dumps(new, ensure_ascii=False), cid))
    cur.execute("""insert into mem.task_run_log
        (user_id,task_id,ai_id,event,state_before,state_after,note,anchor,started_at)
        values ('owner',%s,%s,'progress',%s,%s,'模板v1重构：11必填键+handoff_script','docs/task-card-template-v1.md',now())""",
                (cid, card["ai_id"] or "", card["state"], card["state"]))
    c.commit()
    print("RESTRUCTURED", cid, "handoff_len=", len(new["handoff_script"]))
    c.close()


if __name__ == "__main__":
    main()
