# -*- coding: utf-8 -*-
"""t-20261202-5e2451：考卷日跑——每日10题（60%新题+40%错题重测），错题 A/B/C 分因。

用法：python tools/run_quiz_daily.py [--bot catpaw] [--n 10] [--day YYYY-MM-DD]
"""
import argparse
import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

import psycopg

DSN_ENV = "PROBE_DSN"
random.seed(42)


def judge(question: str, answer_text: str, q) -> bool:
    """判定对错（judge_rule=judge_only 用 answer_key 对错；letter/all_tokens 用关键词）。"""
    rule = (q.get("judge_rule") or "judge_only").strip()
    ans = (answer_text or "").strip()
    key = (q.get("answer_key") or "").strip()
    if rule == "judge_only":
        return ans == key
    if rule == "letter":
        return key in ans
    # all_tokens：answer_key 每个词都要在 ans 里
    return all(k in ans for k in key.split())


def classify_wrong(q, answer_text, conv_texts) -> str:
    """错因分因：A=没提炼到 B=没检回 C=检回答错。

    A：题面信息在 conv_message 里根本找不到（提炼缺失）
    B：题面信息能搜到但 bot 没检回（检索问题）
    C：题面信息能搜到且检回了但答错（理解/表述问题）
    """
    # 简化判定：judge 类题 answer_key 不在 answer_text → 检了也错 → C
    # short/choice 类：题面关键词在 conv 里找不到 → A；能找到但没答到 → B/C
    if q.get("qtype") == "judge":
        return "C"  # 判断题答错=检回答错
    # short/choice：查题面关键词是否在 conv_texts（模拟检索）
    kw = (q.get("question") or "")[:20]
    if conv_texts and any(kw in t for t in conv_texts[:50]):
        return "B"  # 能搜到但没检回/没答对
    return "A"  # conv 里找不到=没提炼到


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bot", default="catpaw")
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--day", default=None, help="YYYY-MM-DD，默认今天")
    args = ap.parse_args()

    dsn = __import__("os").environ.get(DSN_ENV) or ""
    if not dsn:
        print("需要 PROBE_DSN 环境变量"); return 2
    c = psycopg.connect(dsn); c.autocommit = True

    day = args.day or date.today().isoformat()
    n_new = int(args.n * 0.6)      # 60% 新题
    n_retake = args.n - n_new      # 40% 错题重测

    with c.cursor() as cur:
        # ① 抽新题（quiz_bank active 未答过的）
        cur.execute("""
            select qid, question, answer, answer_key, judge_rule, qtype, pool, scope
              from mem.quiz_bank
             where active = true
               and qid not in (select qid from mem.quiz_daily where bot=%s and day < %s)
             order by random() limit %s""",
                  (args.bot, day, n_new))
        new_qs = cur.fetchall()
        if len(new_qs) < n_new:
            cur.execute("""
                select qid, question, answer, answer_key, judge_rule, qtype, pool, scope
                  from mem.quiz_bank where active = true
                  order by random() limit %s""", (n_new,))
            new_qs = cur.fetchall()

        # ② 抽错题重测（历史答错的题）
        cur.execute("""
            select qid from (
                select distinct qid from mem.quiz_daily
                 where bot=%s and correct = false
            ) t order by random() limit %s""", (args.bot, n_retake))
        retake_qids = [r[0] for r in cur.fetchall()]
        retake_qs = []
        if retake_qids:
            cur.execute("""
                select qid, question, answer, answer_key, judge_rule, qtype, pool, scope
                  from mem.quiz_bank where qid = any(%s)""",
                      (retake_qids,))
            retake_qs = cur.fetchall()

        # ③ 模拟 conv_texts（检索判定用；实际由 bot 答题时传）
        cur.execute("select left(text, 200) from mem.conv_message_all order by random() limit 50")
        conv_texts = [r[0] for r in cur.fetchall()]

        # ④ 记录 quiz_daily（未答题：answered=false）
        inserted = 0
        for q in new_qs + retake_qs:
            is_retake = q[0] in retake_qids
            cur.execute("""
                insert into mem.quiz_daily (day, bot, qid, attempt_no, is_retake, answered, source)
                select %s, %s, %s, 1, %s, false, %s
                where not exists (select 1 from mem.quiz_daily
                                  where day=%s and bot=%s and qid=%s and attempt_no=1)""",
                          (day, args.bot, q[0], is_retake,
                           "retake2" if is_retake else "draw",
                           day, args.bot, q[0]))
            inserted += cur.rowcount

        print(f"quiz_daily {day} bot={args.bot}: 抽 {len(new_qs)} 新题 + {len(retake_qs)} 重测 = {inserted} 条")

    c.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())