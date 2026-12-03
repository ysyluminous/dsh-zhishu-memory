# -*- coding: utf-8 -*-
"""任务卡 brief 模板 v1 只读校验器（不批量改库）。

用法（容器内 PYTHONPATH=/app）：
  python tools/task_card_validate.py --check t-20261203-e97a5c
  python tools/task_card_validate.py --coverage [--write-report]
规范见 docs/task-card-template-v1.md。
"""
import argparse
import datetime
import json

from app.collab import _exec as run
from app.console import _rows

REQUIRED = [
    "role_prerequisite", "background", "goal", "steps", "clues", "constraints",
    "acceptance", "deliverables", "writeback", "reply_format", "handoff_script",
    # t-20261203-c11b38：验证工具必填（浏览器验收必须写 ego-browser + 凭据获取路径）
    "verify_tool",
]


def card_rows(where=""):
    return _rows(
        "select id,state,ai_id,brief from mem.collab_task "
        "where brief is not null " + where + " order by id"
    )


def check_one(brief):
    issues = []
    for k in REQUIRED:
        if k not in brief or brief[k] in (None, "", [], {}):
            issues.append("missing:" + k)
    hs = str(brief.get("handoff_script") or "")
    if "handoff_script" in brief and len(hs) < 400:
        issues.append("weak:handoff_script_len=%d(<400)" % len(hs))
    steps = brief.get("steps") or []
    if steps and not any(("claim" in str(s).lower()) or ("认领" in str(s)) for s in steps[:1]):
        issues.append("weak:steps[0]_no_claim")
    acc = " ".join(str(a) for a in (brief.get("acceptance") or []))
    if acc and ("验收" not in acc):
        issues.append("weak:acceptance_no_reviewer")
    return issues


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check")
    ap.add_argument("--coverage", action="store_true")
    ap.add_argument("--write-report", action="store_true")
    args = ap.parse_args()

    if args.check:
        row = _rows("select id,state,ai_id,brief from mem.collab_task where id=%s", (args.check,))
        if not row:
            print("NO CARD:", args.check)
            return
        r = row[0]
        issues = check_one(r["brief"] or {})
        print(json.dumps({"id": r["id"], "state": r["state"], "issues": issues,
                          "keys": sorted((r["brief"] or {}).keys())}, ensure_ascii=False, indent=1))
        return

    rows = card_rows()
    total = len(rows)
    bad = []
    cov = {k: 0 for k in REQUIRED}
    for r in rows:
        b = r["brief"] or {}
        for k in REQUIRED:
            if k in b and b[k] not in (None, "", [], {}):
                cov[k] += 1
        iss = check_one(b)
        if iss:
            bad.append({"id": r["id"], "state": r["state"], "issues": iss})
    print("total=%d unqualified=%d" % (total, len(bad)))
    print("coverage:", json.dumps({k: "%d/%d" % (v, total) for k, v in cov.items()}, ensure_ascii=False))
    for x in bad[:40]:
        print(" ", x["id"], x["state"], ";".join(x["issues"]))

    if args.write_report:
        body = "# 任务卡模板 v1 覆盖率报告\n\n生成时间：%s\n\n总卡数 %d，不合格 %d。\n\n" % (
            datetime.date.today().isoformat(), total, len(bad))
        body += "## 必填键覆盖\n\n" + "\n".join(
            "- `%s`: %d/%d" % (k, v, total) for k, v in cov.items()) + "\n\n## 不合格清单\n\n"
        body += "\n".join("- `%s` (%s) %s" % (x["id"], x["state"], ";".join(x["issues"])) for x in bad) + "\n"
        path = "review/task-card-coverage-%s.md" % datetime.date.today().isoformat()
        import hashlib
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
        run("""insert into mem.doc(path,kind,title,body,hash,user_id,visibility,updated_at)
               values(%s,'review','任务卡模板 v1 覆盖率报告',%s,%s,'owner','personal',now())
               on conflict (path) do update set body=excluded.body,hash=excluded.hash,updated_at=now()""",
            (path, body, digest))
        print("report saved:", path)


if __name__ == "__main__":
    main()
