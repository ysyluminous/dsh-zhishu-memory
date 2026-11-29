#!/usr/bin/env python3
"""历史版本夜间巡检：只出「候选清单」，不自动登记（2026-11-29 用户定：历史积压晚上处理，先看清单）。

为什么只出清单：登记 supersede 会让旧条从检索面消失，是用户要亲自拍板的动作；
夜里自动登记等于替用户做决定，明确不做（app/doc_version.py:correction_warning 也只告警不登记）。

三摊候选：
  A 同标题多篇且没登记接替   —— 该定「谁接替谁」的积压
  B 正文像更正却没登记接替   —— 写回时忘了 supersedes
  C 复审到期（review_on 到期）—— 该复查的当前版

产出：
  docs/ops/version-triage-YYYY-MM-DD.md   当天清单（覆盖写，人看这份）
  data/audit/version-triage.jsonl         每次跑追加一条汇总（审计用，只记条数与 path）

跑法：
  python tools/version_triage.py                 # 出今天的清单
  python tools/version_triage.py --limit 30      # 每摊最多列 30 条
  python tools/version_triage.py --json          # 只打一行 JSON（夜里抄日志用）
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402

from app import doc_version as dv  # noqa: E402
from app.config import DATA_DIR, DEFAULT_USER, MEM_DSN  # noqa: E402

REPORT_DIR = ROOT / "docs" / "ops"
AUDIT_LOG = DATA_DIR / "audit" / "version-triage.jsonl"


def _same_title_backlog(cur, user_id: str, limit: int) -> list[dict]:
    """A 摊：同标题 ≥2 篇、且组里没有任何接替登记的（该定谁接替谁）。"""
    cur.execute(
        """with g as (
               select lower(trim(coalesce(title, ''))) as t,
                      count(*) as n,
                      max(updated_at) as latest_at,
                      bool_or(exists (select 1 from mem.supersede s
                                      where s.superseded_id = mem.doc.path)) as has_sup
               from mem.doc
               where user_id = %s and trim(coalesce(title, '')) <> ''
                 -- 行锚点（file.md#L117）是同篇文档的多处引用，不是一个主题的多版，不算版本积压
                 and path not like '%%#%%'
                 -- 待审/被拒的副本检索面默认不出现（app/visibility.py），不构成「两版并存」
                 and path not like '%%/pending/%%'
                 and path not like '%%/rejected/%%'
               group by 1
             )
             select g.t, g.n, g.latest_at,
                    (select string_agg(d.path, ' ||| ' order by d.updated_at desc nulls last, d.path)
                     from (select path, updated_at from mem.doc
                           where user_id = %s
                             and path not like '%%#%%'
                             and path not like '%%/pending/%%'
                             and path not like '%%/rejected/%%'
                             and lower(trim(coalesce(title, ''))) = g.t
                           order by updated_at desc nulls last, path
                           limit 12) d)
             from g
             where g.n >= 2 and g.has_sup is false
             order by g.n desc, g.latest_at desc limit %s""",
        (user_id, user_id, limit),
    )
    return [{"title": r[0], "n": int(r[1]), "latest_at": r[2].isoformat() if r[2] else "",
             "paths": [x.strip() for x in str(r[3] or "").split("|||") if x.strip()]}
            for r in cur.fetchall()]


def _corrections(cur, user_id: str, limit: int) -> list[dict]:
    """B 摊：正文像更正、却没登记接替。判定口径直接复用 app/doc_version.py 的正则。"""
    cur.execute(
        """select path, title, kind, updated_at, left(body, 160)
           from mem.doc
           where user_id = %s and title ~* %s
             and not exists (select 1 from mem.supersede s where s.superseded_id = mem.doc.path)
           order by updated_at desc limit %s""",
        (user_id, dv.CORRECTION_RE.pattern, limit),
    )
    return [{"path": r[0], "title": r[1] or "", "kind": r[2] or "",
             "at": r[3].isoformat() if r[3] else "", "snippet": (r[4] or "").replace("\n", " ")}
            for r in cur.fetchall()]


def run(user_id: str, limit: int) -> dict:
    with psycopg.connect(MEM_DSN, connect_timeout=20) as c:
        with c.cursor() as cur:
            a = _same_title_backlog(cur, user_id, limit)
            b = _corrections(cur, user_id, limit)
        due = dv.review_due(c, user_id)
        st = dv.stats(c)
    return {"user_id": user_id, "same_title": a, "corrections": b, "review_due": due, "stats": st}


def write_report(res: dict, day: str) -> Path:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    out = REPORT_DIR / f"version-triage-{day}.md"
    a, b, due, st = res["same_title"], res["corrections"], res["review_due"], res["stats"]
    lines = [
        f"# 历史版本巡检候选清单 {day}",
        "",
        "> 工具 `python tools/version_triage.py` 生成。**只是候选清单**：登记接替要用户拍板，"
        "夜里不自动登记（2026-11-29 定，方案 `docs/ops/version-scheme-20261129.md`）。",
        "",
        "## 版本层现状",
        "",
        f"- 接替登记 `mem.supersede`：{st.get('supersede_rows', 0)} 行",
        f"- 版本流水 `mem.doc_version`：{st.get('version_rows', 0)} 行",
        f"- 被接替隐藏的旧条：{st.get('superseded_docs', 0)} 条",
        f"- 已设复审日：{st.get('review_dates', 0)} 条，其中到期：{st.get('review_due', 0)} 条",
        f"- 同标题多篇的标题数：{st.get('dup_title_groups', st.get('dup_titles', 0))} 个",
        "",
        f"## A. 同标题多篇、没登记接替（{len(a)} 个标题）",
        "",
        "这些是同主题积压（已排除 `file.md#L117` 这种行锚点——它们是同篇文档的多处引用，不是一个主题的多版）。"
        "检索不会自动隐藏它们；要不要定「谁接替谁」，逐条拍。",
        "",
    ]
    for r in a:
        lines.append(f"- **{r['title']}**（{r['n']} 篇，最新 {r['latest_at'][:16]}）")
        for p in r["paths"][:6]:
            lines.append(f"  - `{p}`")
    lines += ["", f"## B. 正文像更正、没登记接替（{len(b)} 条）", ""]
    lines.append("写回时没带 `supersedes`，旧口径还留在检索面。要接替就补登记，不接替就不用管。")
    lines.append("")
    for r in b:
        lines.append(f"- `{r['path']}`｜{r['kind']}｜{r['at'][:16]}｜{r['title']}")
        lines.append(f"  - {r['snippet']}")
    lines += ["", f"## C. 复审到期（{len(due)} 条）", ""]
    lines.append("`remember` 时传过 `review_on` 的条目，到期进这份清单。")
    lines.append("")
    for r in due:
        lines.append(f"- `{r['path']}`｜复审日 {r['review_on']}｜{r['title']}")
    lines.append("")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def append_audit(res: dict, day: str, report: Path) -> None:
    AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
    rec = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "day": day,
        "user_id": res["user_id"],
        "same_title_titles": len(res["same_title"]),
        "same_title_docs": sum(r["n"] for r in res["same_title"]),
        "corrections": len(res["corrections"]),
        "review_due": len(res["review_due"]),
        "stats": res["stats"],
        "report": str(report.relative_to(ROOT)),
        "registered": 0,          # 夜里永不登记，留个字段防自欺
    }
    with AUDIT_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser(description="历史版本巡检：只出候选清单，不自动登记")
    ap.add_argument("--user", default=DEFAULT_USER)
    ap.add_argument("--limit", type=int, default=40, help="每摊最多列多少条")
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--json", action="store_true", help="只打一行 JSON 汇总")
    ap.add_argument("--no-write", action="store_true", help="只看不动文件")
    args = ap.parse_args()

    res = run(args.user, max(1, min(args.limit, 200)))
    counts = {
        "same_title_titles": len(res["same_title"]),
        "same_title_docs": sum(r["n"] for r in res["same_title"]),
        "corrections": len(res["corrections"]),
        "review_due": len(res["review_due"]),
    }
    if args.json:
        print(json.dumps({"ok": True, "date": args.date, **counts, "stats": res["stats"]},
                         ensure_ascii=False))
    if args.no_write:
        return 0

    report = write_report(res, args.date)
    append_audit(res, args.date, report)
    print(f"清单已写 {report.relative_to(ROOT)}")
    print(f"A 同标题积压 {counts['same_title_titles']} 个标题 / {counts['same_title_docs']} 篇")
    print(f"B 像更正没登记 {counts['corrections']} 条")
    print(f"C 复审到期 {counts['review_due']} 条")
    print("夜里不登记任何接替（registered=0），要动的一律等用户拍板。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
