# -*- coding: utf-8 -*-
"""t-20261202-5e2451：merge-or-supersede 写回工具——错题补漏回流。

A 错因（没提炼到）→ 重提炼：从 conv_message 提取新 doc
B 错因（没检回）→ 检索问题：修检索权重/索引
C 错因（检回答错）→ supersede 合并：旧 doc 标 superseded，新 doc 写入

用法：python tools/merge_or_supersede.py --wrong-cause A|B|C --qid Qxxx --bot catpaw
"""
import argparse
import json
import sys
from datetime import date

import psycopg


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wrong-cause", required=True, choices=["A", "B", "C"])
    ap.add_argument("--qid", required=True)
    ap.add_argument("--bot", default="catpaw")
    ap.add_argument("--day", default=None)
    ap.add_argument("--resolution", default="", help="补漏目标 doc path（C 类必填）")
    args = ap.parse_args()

    dsn = __import__("os").environ.get("PROBE_DSN", "")
    if not dsn:
        print("需要 PROBE_DSN"); return 2
    c = psycopg.connect(dsn); c.autocommit = True
    day = args.day or date.today().isoformat()

    with c.cursor() as cur:
        # 找当日该题记录
        cur.execute("""
            select id, correct from mem.quiz_daily
             where day=%s and bot=%s and qid=%s and attempt_no=1
             order by id desc limit 1""",
                  (day, args.bot, args.qid))
        row = cur.fetchone()
        if not row:
            print(f"未找到 quiz_daily 记录：{args.qid} {day} {args.bot}"); return 1

        qid_row_id, correct = row
        if correct:
            print(f"该题已答对（{args.qid}），无需补漏"); return 0

        # 写回 wrong_cause + resolution
        cur.execute("""
            update mem.quiz_daily set wrong_cause=%s, resolution=%s
             where id=%s""",
                  (args.wrong_cause, args.resolution[:300], qid_row_id))

        action = {
            "A": "重提炼：从 conv_message 提取新 doc 补漏",
            "B": "检索问题：修检索权重/索引",
            "C": "supersede 合并：旧 doc 标 superseded，新 doc 写入",
        }[args.wrong_cause]

        print(f"错因 {args.wrong_cause} 已打标：{args.qid} → {action}")
        if args.wrong_cause == "C" and not args.resolution:
            print("C 类需 --resolution 指定要 supersede 的旧 doc path")
            return 1
    c.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())