"""事实抽取增量入队（t-20261207-3ddf4c · 阶段 1）。

复用 mem.agent_job 做增量队列（不新建表）：
  recipe_key='fact-extract-v1'，source_type in ('doc','conv')，
  source_id = doc.path / conv.id，source_hash = 内容 sha256，
  唯一约束 (source_type, source_id, recipe_key, source_hash) 保证幂等：
  内容不变 → 同 hash → on conflict do nothing；内容变了 → 新 hash → 新 job。

──────────────────────── 断环三原则（账号主 2026-12-07 定，必须从入队源头断环）────────────────────────

1) 只抽原始材料，不抽抽取产物
   - conv：只入队会话（人说的话），mem.conv 本身就是会话记录；
   - doc：只入队 kind in ('event','artifact','note') 且来源不是 AI 派生的文档；
   - 绝对禁止从 mem.extract 再入队（extract 只写不读）。本脚本的扫描源只有
     mem.doc / mem.conv 两张表，结构上碰不到 mem.extract；再加一道硬判断：
     source_id / source_ref 里出现 'extract:' 前缀 → 直接跳过并计数
     （extract 行写出的 source_ref 形如 'doc:<path>'，不会命中本判断；
      命中即说明有人把抽取产物当源塞进来，必须显式拦下）。

2) 派生层不参与抽取
   mem.doc.kind in ('decision','rule','redline','postmortem','idea') 不入队——
   它们已经是结构化结论（人审过的规则/决策/事故复盘），再从里面抽事实是
   重复加工且会污染原始层。idea 同理（想法条目，不是原始材料）。

3) 一源一 hash 只抽一次
   靠现有唯一约束 (source_type, source_id, recipe_key, source_hash)：
   内容变了才会产生新 job；历史数据是一次性 backfill，抽完即封，
   不会周期性重抽。

实测依据（2026-12-07 本地库 127.0.0.1:41023/mem，只读）：
  doc.kind 分布：event 3285 / artifact 897 / decision 679 / doc 225 / note 216 /
  rule 147 / entity 71 / report 69 / skill 69 / spec 68 / log 62 / state 55 /
  postmortem 43 / review 35 / preset 32 / redline 11 / design 8 / idea 7 /
  plan 5 / fact 4 / accept 2 / ctx-health 1 / data 1 / flow 1 / handover 1 /
  lesson 1（合计 5995）。
  - 白名单 event/artifact/note = 4398；
  - 派生层 decision/rule/redline/postmortem/idea = 887；
  - 其余非白名单 doc（doc/entity/report/skill/spec/log/state/review/preset/
    design/plan/fact/accept/ctx-health/data/flow/handover/lesson）= 710，
    按「只抽原始材料」原则同样不入队，归入第四类计数；
  - 'extract:' 前缀在 doc.path/source_path 与 conv.id 中命中 0；
  - 白名单文档 path 顶层分布为 cloud/docs/inbox/artifacts 等原始材料区，
    无 AI 派生痕迹（.workbuddy 下仅 2 个，均为 WorkBuddy 会话记忆，
    属人的工作记录，按原始材料计）。

以后新增内容类型时的判断口径：
  问「这份材料是人在做事过程中产生的原始记录，还是 AI/流程加工出的结论？」
  - 原始（会话日志、事件流水、工件、笔记）→ 入白名单；
  - 结论（决策、规则、红线、复盘、想法）→ 派生层，永不入队；
  - 拿不准 → 先不入队，进人工清单，别让队列自我繁殖。
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys

import psycopg

RECIPE_KEY = "fact-extract-v1"
# doc 白名单：只抽原始材料（事件/工件/笔记）
DOC_KIND_WHITELIST = ("event", "artifact", "note")
# 派生层：结构化结论，不参与抽取
DERIVED_KINDS = ("decision", "rule", "redline", "postmortem", "idea")
# 抽取产物回流硬拦截前缀
EXTRACT_PREFIX = "extract:"


def _sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _dsn() -> str:
    return os.environ.get(
        "MEM_DSN",
        "postgresql://postgres:local_dev_only@127.0.0.1:41023/mem?sslmode=disable",
    )


def _is_extract_ref(source_id: str) -> bool:
    """硬判断：source_id 出现 extract: 前缀 → 抽取产物回流，拒。"""
    return (source_id or "").startswith(EXTRACT_PREFIX)


def scan_docs(cur) -> tuple[list[dict], dict]:
    """扫 mem.doc，返回 (待入队行, 分类计数)。

    分类：doc_queued / derived_skipped / extract_skip（第四类吸收
    「非白名单且非派生层」的 doc + extract: 前缀命中，保证四类之和=总源数）。
    """
    queued: list[dict] = []
    counts = {"doc_queued": 0, "derived_skipped": 0, "extract_skip": 0}
    cur.execute(
        """select path, hash, kind from mem.doc
           where kind = any(%s)""",
        (list(DOC_KIND_WHITELIST),),
    )
    for path, h, _kind in cur.fetchall():
        if _is_extract_ref(path):
            counts["extract_skip"] += 1  # 硬拦截：抽取产物回流
            continue
        queued.append({"source_type": "doc", "source_id": path,
                       "source_hash": h or _sha(""), "kind": "fact"})
        counts["doc_queued"] += 1
    cur.execute(
        """select count(*) from mem.doc
           where kind = any(%s)""",
        (list(DERIVED_KINDS),),
    )
    counts["derived_skipped"] = int(cur.fetchone()[0] or 0)
    # 第四类：其余 doc（非白名单且非派生层）+ 白名单外的 extract: 命中
    cur.execute(
        """select count(*) from mem.doc
           where kind <> all(%s) and kind <> all(%s)""",
        (list(DOC_KIND_WHITELIST), list(DERIVED_KINDS)),
    )
    counts["extract_skip"] += int(cur.fetchone()[0] or 0)
    return queued, counts


def scan_convs(cur) -> tuple[list[dict], int]:
    """扫 mem.conv（会话=原始材料），返回 (待入队行, 跳过数)。

    conv 侧 extract: 前缀命中计入 extract_skip（返回值由调用方并入）。
    """
    queued: list[dict] = []
    skipped = 0
    cur.execute("select id, hash from mem.conv")
    for cid, h in cur.fetchall():
        if _is_extract_ref(cid):
            skipped += 1  # 硬拦截：抽取产物回流
            continue
        queued.append({"source_type": "conv", "source_id": cid,
                       "source_hash": h or _sha(""), "kind": "fact"})
    return queued, skipped


def main() -> int:
    ap = argparse.ArgumentParser(description="事实抽取增量入队（agent_job 复用，断环三原则）")
    ap.add_argument("--dry-run", action="store_true", help="只统计不写库")
    ap.add_argument("--limit", type=int, default=0, help="本次最多入队条数（0=不限）")
    ap.add_argument("--source", choices=["doc", "conv", "both"], default="both")
    args = ap.parse_args()

    with psycopg.connect(_dsn(), connect_timeout=8) as c:
        with c.cursor() as cur:
            doc_jobs: list[dict] = []
            conv_jobs: list[dict] = []
            counts = {"doc_queued": 0, "conv_queued": 0,
                      "derived_skipped": 0, "extract_skip": 0}
            if args.source in ("doc", "both"):
                doc_jobs, doc_counts = scan_docs(cur)
                counts.update(doc_counts)
            if args.source in ("conv", "both"):
                conv_jobs, conv_skip = scan_convs(cur)
                counts["conv_queued"] = len(conv_jobs)
                counts["extract_skip"] += conv_skip

            total_sources = 0
            if args.source in ("doc", "both"):
                cur.execute("select count(*) from mem.doc")
                total_sources += int(cur.fetchone()[0] or 0)
            if args.source in ("conv", "both"):
                cur.execute("select count(*) from mem.conv")
                total_sources += int(cur.fetchone()[0] or 0)

            queued = ([j for j in doc_jobs if not _is_extract_ref(j["source_id"])]
                      if args.source in ("doc", "both") else [])
            queued += conv_jobs if args.source in ("conv", "both") else []
            if args.limit and args.limit > 0:
                queued = queued[: args.limit]

            # 幂等写入：唯一约束 (source_type,source_id,recipe_key,source_hash)
            inserted = 0
            if not args.dry_run:
                for j in queued:
                    cur.execute(
                        """insert into mem.agent_job
                             (id,user_id,source_type,source_id,kind,state,priority,
                              recipe_key,source_hash,batch_id)
                           values (%s,%s,%s,%s,'fact','pending',9,%s,%s,%s)
                           on conflict (source_type,source_id,recipe_key,source_hash)
                           do nothing""",
                        ("aj-fe-" + _sha(f"{j['source_type']}|{j['source_id']}|{j['source_hash']}")[:20],
                         os.environ.get("MEM_DEFAULT_USER", "owner"),
                         j["source_type"], j["source_id"], RECIPE_KEY,
                         j["source_hash"], "backfill-20261207"),
                    )
                    inserted += cur.rowcount or 0
                c.commit()

    four = (counts["doc_queued"], counts["conv_queued"],
            counts["derived_skipped"], counts["extract_skip"])
    print(f"[dry-run={args.dry_run}] source={args.source} limit={args.limit or '∞'}")
    print(f"  doc 待入队   : {four[0]}")
    print(f"  conv 待入队  : {four[1]}")
    print(f"  派生层跳过   : {four[2]}  (kind in {DERIVED_KINDS})")
    print(f"  抽取产物跳过 : {four[3]}  (extract: 前缀硬拦 + 非白名单非派生层 doc)")
    print(f"  四类合计     : {sum(four)} / 总源数 {total_sources}"
          f"（{'对账一致' if sum(four) == total_sources else '不一致，见上'}）")
    if not args.dry_run:
        print(f"  本次实际入队: {inserted}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
