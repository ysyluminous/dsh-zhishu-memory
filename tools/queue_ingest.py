"""Ingest conversations and CMS items into the unified queue.

    python tools/queue_ingest.py --days 7 --cms-limit 50
"""
from __future__ import annotations

import argparse
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import MEM_DSN, ZHISHU_DSN  # noqa: E402


def qid() -> str:
    return uuid.uuid4().hex[:20]


def _mark_item_state(cur, subject_type: str, subject_id: str, output_id: str,
                     state: str, reason: str) -> None:
    """入队后在 mem.item_state 登记一行，回填 output_id 指向 queue_item。

    这是「重复抽取拦截」的最后一环：素材一旦入队，台账即记 state=queued 且
    指向队列条目；抽取前反查 item_state 命中即跳过，不再重抽。
    失败不阻断入队（与主流程解耦，只告警）。
    """
    try:
        cur.execute(
            """insert into mem.item_state
                 (subject_type, subject_id, state, output_type, output_id, reason, changed_by)
               values (%s,%s,%s,'queue_item',%s,%s,'queue-ingest')
               on conflict (subject_type, subject_id) do update
                 set state = excluded.state,
                     output_type = 'queue_item',
                     output_id = excluded.output_id,
                     reason = excluded.reason,
                     changed_by = 'queue-ingest',
                     changed_at = now()""",
            (subject_type, subject_id, state, output_id, reason[:200]),
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[queue_ingest] item_state 登记失败（忽略）: {exc}", flush=True)


def _enqueue_job(user: str, source_type: str, source_id: str, title: str,
                 summary: str, priority: int) -> None:
    """事件驱动管线（A2）：入队后同步生成 agent_job；失败不阻断入队。"""
    try:
        from app import agent_pipeline
        agent_pipeline.enqueue(user, source_type, source_id, "queue_item",
                               f"{title}\n{summary}", priority=priority, title=title)
    except Exception as exc:  # noqa: BLE001
        print(f"[queue_ingest] agent_job 入队失败（忽略）: {exc}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--cms-limit", type=int, default=50)
    ap.add_argument("--user", default="owner")
    args = ap.parse_args()

    inserted = 0
    updated = 0

    with psycopg.connect(MEM_DSN, connect_timeout=8) as mem:
        with mem.cursor() as cur:
            # conversations
            cur.execute(
                """select id, source, title, snippet, message_count, updated_at
                   from mem.conv
                   where user_id=%s and updated_at >= now() - make_interval(days => %s)
                     and message_count >= 2
                   order by updated_at desc""",
                (args.user, args.days),
            )
            convs = cur.fetchall()
            for cid, source, title, snippet, count, updated in convs:
                text = (snippet or "").strip()
                low = text.startswith(("<system-reminder", "OS Version:", "You are ")) or len(text) < 20
                status = "skipped" if low else "pending"
                score = 0 if low else min(100.0, 20 + float(count or 0) / 10.0)
                cur.execute(
                    """insert into mem.queue_item
                       (id,user_id,source_type,source_id,title,summary,status,priority,score,tags,meta)
                       values (%s,%s,'conversation',%s,%s,%s,%s,2,%s,%s,%s)
                       on conflict (user_id,source_type,source_id) do update
                         set title=excluded.title, summary=excluded.summary,
                             score=excluded.score, updated_at=now(),
                             status=case when mem.queue_item.status='pending' then excluded.status else mem.queue_item.status end
                       returning id""",
                    (qid(), args.user, cid, f"{source}: {title or ''}", text[:400], status,
                     score, ["conversation", source], psycopg.types.json.Jsonb({
                         "message_count": count, "source": source,
                         "updated_at": updated.isoformat() if updated else None,
                     })),
                )
                qrow = cur.fetchone()
                inserted += cur.rowcount
                # 只有真正入队（pending）才登记台账，skipped 不动 conv 状态。
                if status == "pending" and qrow:
                    _mark_item_state(cur, "conv", str(cid), qrow[0], "queued",
                                     f"ingest: conversation")
                    _enqueue_job(args.user, "conversation", str(cid),
                                 f"{source}: {title or ''}", text[:400], 2)

            # CMS articles/resources
            if args.cms_limit > 0:
                with psycopg.connect(ZHISHU_DSN, connect_timeout=8) as zh:
                    with zh.cursor() as zcur:
                        zcur.execute(
                            """select id, source, title, body, updated_at
                               from cms.search_docs
                               where source in ('cms_book_chapters','cms_resource')
                               order by updated_at desc nulls last limit %s""",
                            (args.cms_limit,),
                        )
                        rows = zcur.fetchall()
                for sid, source, title, body, updated in rows:
                    cur.execute(
                        """insert into mem.queue_item
                           (id,user_id,source_type,source_id,title,summary,status,priority,score,tags,meta)
                           values (%s,%s,%s,%s,%s,%s,'pending',3,50,%s,%s)
                           on conflict (user_id,source_type,source_id) do update
                             set title=excluded.title, summary=excluded.summary,
                                 score=excluded.score, updated_at=now()
                           returning id""",
                        (qid(), args.user, source, sid, title or "",
                         (body or "")[:400], [source], psycopg.types.json.Jsonb({
                             "updated_at": updated.isoformat() if updated else None,
                         })),
                    )
                    qrow = cur.fetchone()
                    inserted += cur.rowcount
                if qrow:
                    _mark_item_state(cur, "doc", str(sid), qrow[0], "queued",
                                     f"ingest: {source}")
                    _enqueue_job(args.user, source, str(sid), title or "",
                                 (body or "")[:400], 3)
        mem.commit()
        with mem.cursor() as cur:
            cur.execute("select count(*) from mem.queue_item where user_id=%s", (args.user,))
            total = cur.fetchone()[0]
            cur.execute("select status,count(*) from mem.queue_item where user_id=%s group by 1 order by 2 desc", (args.user,))
            by_status = cur.fetchall()
    print(f"queue ingest done: rows touched {inserted}, total {total}, status {by_status}")


if __name__ == "__main__":
    main()
