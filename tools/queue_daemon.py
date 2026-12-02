"""记忆队列 daemon：pending 持续消化 + 断档告警（t-20261202-0311d5）。

    python tools/queue_daemon.py --once --limit 10                 # 单轮（计划任务/nightly 调用）
    python tools/queue_daemon.py --once --allow-rule-fallback      # LLM 不可用时允许规则档兜底
    python tools/queue_daemon.py --check-only                      # 只做断档检查，不消费
    python tools/queue_daemon.py --loop --interval-sec 3600        # 常驻循环

设计口径（对齐 tools/process_queue.py，不改 mem.queue_item 表结构）：
- 幂等：两阶段认领——先查 pending，再 `update ... set status='processing'
  where status='pending'` 按 returning 拿到本轮独占集合；重复执行/并发只会认领到
  未被处理的行，连跑两次第二轮 consumed=0。
- 残留自愈：'processing' 停滞超过 --claim-timeout-sec 的行视为上次崩溃残留，
  回收为 pending 重消化（meta.qd_recover 标记）。
- 失败重试：failed 且 meta.qd_retries < --retry-cap 的行每轮回收为 pending 重试。
- 不造假：默认 LLM-only，端点探测失败整轮跳过（记 queue_round 事件，
  skipped_reason=endpoint_down）；显式 --allow-rule-fallback 才走规则档
  （method=rule，低置信如实留痕）。
- 消化留痕：每条写 mem.collab_event(type='note', task_id='queue-daemon')，
  轮末写一条 queue_round 汇总事件。
- 断档告警：pending>0 且距最近一次消化超过 --stall-hours（默认 24h；从未消化过
  则按最老 pending 的年龄计）→ mem.queue_alert 记 open 告警（同类去重，
  恢复消化自动 resolve）。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.config import MEM_DSN  # noqa: E402
import process_queue as pq  # noqa: E402  复用同目录 CLI 的抽取/落库实现，不重建轮子

TASK_ID = "queue-daemon"


def _endpoint_up(base: str, timeout: int = 6) -> bool:
    if not base:
        return False
    try:
        with urllib.request.urlopen(base.rstrip("/") + "/models", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def event(cur, payload: dict, note: str = "") -> None:
    cur.execute(
        """insert into mem.collab_event (user_id, type, from_ai, task_id, payload)
           values (%s, 'note', %s, %s, %s)""",
        ("owner", TASK_ID, TASK_ID, json.dumps(payload, ensure_ascii=False)),
    )


def recover_and_retry(cur, claim_timeout_sec: int, retry_cap: int) -> dict:
    """残留 processing 回收 + failed 重试回收（先查后写，返回各自条数）。"""
    cur.execute(
        """update mem.queue_item
              set status='pending', updated_at=now(),
                  meta = coalesce(meta,'{}'::jsonb) || '{"qd_recover":true}'::jsonb
            where status='processing'
              and updated_at < now() - (%s || ' seconds')::interval
          returning id""",
        (claim_timeout_sec,),
    )
    recovered = cur.rowcount
    cur.execute(
        """update mem.queue_item
              set status='pending', updated_at=now(),
                  meta = coalesce(meta,'{}'::jsonb)
                         || jsonb_build_object('qd_retries',
                              coalesce((meta->>'qd_retries')::int, 0) + 1)
            where status='failed'
              and coalesce((meta->>'qd_retries')::int, 0) < %s
          returning id""",
        (retry_cap,),
    )
    retried = cur.rowcount
    return {"recovered": recovered, "retried": retried}


def claim_batch(cur, user: str, limit: int, source: str) -> list[dict]:
    """两阶段认领：select 候选 → update status='pending'→'processing' 独占。"""
    sql = """select id, source_type, source_id, title, summary, score, priority
               from mem.queue_item
              where user_id=%s and status='pending'"""
    params: list = [user]
    if source:
        sql += " and source_type=%s"
        params.append(source)
    sql += " order by priority asc, score desc nulls last, created_at asc limit %s"
    params.append(limit)
    cur.execute(sql, params)
    cols = ["id", "source_type", "source_id", "title", "summary", "score", "priority"]
    cand = [dict(zip(cols, r)) for r in cur.fetchall()]
    if not cand:
        return []
    cur.execute(
        """update mem.queue_item
              set status='processing', updated_at=now()
            where id = any(%s) and status='pending'
          returning id""",
        ([c["id"] for c in cand],),
    )
    claimed_ids = {r[0] for r in cur.fetchall()}
    return [c for c in cand if c["id"] in claimed_ids]


def stall_check(cur, user: str, stall_hours: float) -> dict:
    """断档判定：pending>0 且距最近消化 > stall_hours（从未消化则按最老 pending 年龄）。"""
    cur.execute(
        """select (select count(*) from mem.queue_item
                    where user_id=%s and status='pending'),
                  (select max(processed_at) from mem.queue_item
                    where user_id=%s and status='ready'),
                  (select min(created_at) from mem.queue_item
                    where user_id=%s and status='pending')""",
        (user, user, user),
    )
    pending, last_ready, oldest = cur.fetchone()
    pending = int(pending or 0)
    hours_since = None
    if pending > 0:
        if last_ready:
            cur.execute("select extract(epoch from (now() - %s)) / 3600.0", (last_ready,))
        else:
            cur.execute("select extract(epoch from (now() - %s)) / 3600.0", (oldest,))
        hours_since = round(float(cur.fetchone()[0] or 0), 2)
    stalled = pending > 0 and (hours_since is None or hours_since >= stall_hours)

    cur.execute(
        "select id, raised_at from mem.queue_alert where user_id=%s and kind='stall' and resolved_at is null",
        (user,),
    )
    open_row = cur.fetchone()
    detail = f"pending={pending} hours_since_last={hours_since} stall_hours={stall_hours}"
    if stalled and not open_row:
        cur.execute(
            """insert into mem.queue_alert (user_id, kind, pending_count, hours_since_last, detail)
               values (%s, 'stall', %s, %s, %s)""",
            (user, pending, hours_since, detail),
        )
        action = "raised"
    elif stalled and open_row:
        cur.execute(
            """update mem.queue_alert
                  set pending_count=%s, hours_since_last=%s, detail=%s, raised_at=raised_at
                where id=%s and resolved_at is null""",
            (pending, hours_since, detail, open_row[0]),
        )
        action = "still_open"
    elif not stalled and open_row:
        cur.execute(
            """update mem.queue_alert
                  set resolved_at=now(), resolved_note=%s
                where id=%s and resolved_at is null""",
            ("队列恢复消化（pending 或最近消化时间回到阈值内）", open_row[0]),
        )
        action = "resolved"
    else:
        action = "ok"
    return {"pending": pending, "hours_since_last": hours_since,
            "stalled": stalled, "alert_action": action}


def run_round(user: str, limit: int, source: str, allow_rule: bool,
              stall_hours: float, claim_timeout_sec: int, retry_cap: int) -> dict:
    t0 = time.time()
    ep = pq._endpoint()
    mode = "llm" if (ep and ep.base and _endpoint_up(ep.base)) else ""
    with psycopg.connect(MEM_DSN, connect_timeout=8) as mem:
        with mem.cursor() as cur:
            cur.execute("select count(*) from mem.queue_item where user_id=%s and status='pending'", (user,))
            pending_before = int(cur.fetchone()[0])

            rec = recover_and_retry(cur, claim_timeout_sec, retry_cap) if not source else {"recovered": 0, "retried": 0}

            if not mode and not allow_rule:
                result = {"pending_before": pending_before, "claimed": 0, "consumed": 0,
                          "failed": 0, "skipped_no_template": 0, "mode": "skipped",
                          "skipped_reason": "endpoint_down", **rec,
                          "pending_after": pending_before, "duration_s": round(time.time() - t0, 1)}
                event(cur, {"event": "queue_round", **result})
                stall = stall_check(cur, user, stall_hours)
                mem.commit()
                return {**result, "stall": stall}

            claimed = claim_batch(cur, user, limit, source)
            consumed = failed = skip_nt = 0
            for item in claimed:
                # 幂等守卫（先查后写）：extract 表已有该 source_item 的行 = 历史上消化过
                # （队列状态被外部重置回 pending 的场景），不再重复抽取，只对齐状态。
                cur.execute(
                    "select 1 from mem.extract where source_item_id=%s limit 1",
                    (item["id"],),
                )
                if cur.fetchone():
                    cur.execute(
                        """update mem.queue_item
                              set status='ready', processed_at=coalesce(processed_at, now()), updated_at=now()
                            where id=%s""",
                        (item["id"],),
                    )
                    event(cur, {"event": "queue_skipped", "item_id": item["id"],
                                "source_type": item["source_type"], "reason": "already_extracted"})
                    continue
                content = pq.load_content(item)
                cur.execute(
                    """select template from mem.prompt_template
                        where source_type=%s and enabled=true
                        order by version desc limit 1""",
                    (item["source_type"],),
                )
                row = cur.fetchone()
                if not row:
                    cur.execute(
                        """update mem.queue_item
                              set status='skipped', updated_at=now(),
                                  meta = coalesce(meta,'{}'::jsonb) || '{"skip_reason":"no_template"}'::jsonb
                            where id=%s""",
                        (item["id"],),
                    )
                    skip_nt += 1
                    event(cur, {"event": "queue_skipped", "item_id": item["id"],
                                "source_type": item["source_type"], "reason": "no_template"})
                    continue
                prompt = pq.render(row[0], item, content)
                if mode == "llm":
                    try:
                        nseg = len(pq.segment_text(content))
                        if nseg > 1:
                            result_obj, method = pq.call_llm_segments(row[0], item, content)
                        else:
                            result_obj = pq.call_llm(prompt)
                            method = "llm"
                    except RuntimeError as exc:
                        cur.execute(
                            "update mem.queue_item set status='failed', updated_at=now() where id=%s",
                            (item["id"],),
                        )
                        failed += 1
                        event(cur, {"event": "queue_failed", "item_id": item["id"],
                                    "source_type": item["source_type"], "error": str(exc)[:300]})
                        continue
                else:  # allow_rule 且端点不可用：规则档兜底，低置信如实留痕
                    result_obj = pq.rule_extract(content)
                    method = "rule"
                pq.save(cur, user, item, result_obj, method)
                consumed += 1
                event(cur, {"event": "queue_consumed", "item_id": item["id"],
                            "source_type": item["source_type"], "method": method,
                            "summary_chars": len(result_obj.get("summary") or ""),
                            "confidence": result_obj.get("confidence")})

            cur.execute("select count(*) from mem.queue_item where user_id=%s and status='pending'", (user,))
            pending_after = int(cur.fetchone()[0])
            result = {"pending_before": pending_before, "claimed": len(claimed),
                      "consumed": consumed, "failed": failed,
                      "skipped_no_template": skip_nt, "mode": mode or "rule",
                      **rec, "pending_after": pending_after,
                      "duration_s": round(time.time() - t0, 1)}
            event(cur, {"event": "queue_round", **result})
            stall = stall_check(cur, user, stall_hours)
            mem.commit()
            return {**result, "stall": stall}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--once", action="store_true", default=True)
    ap.add_argument("--loop", action="store_true", help="常驻循环（配合 --interval-sec）")
    ap.add_argument("--interval-sec", type=int, default=3600)
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--source", default="")
    ap.add_argument("--user", default="owner")
    ap.add_argument("--allow-rule-fallback", action="store_true",
                    help="LLM 不可用时允许规则档兜底（method=rule，低置信）")
    ap.add_argument("--stall-hours", type=float, default=24.0)
    ap.add_argument("--claim-timeout-sec", type=int, default=3600)
    ap.add_argument("--retry-cap", type=int, default=2)
    ap.add_argument("--check-only", action="store_true", help="只做断档检查，不消费")
    args = ap.parse_args()

    if args.loop:
        while True:
            try:
                r = run_round(args.user, args.limit, args.source, args.allow_rule_fallback,
                              args.stall_hours, args.claim_timeout_sec, args.retry_cap)
                print(json.dumps(r, ensure_ascii=False))
            except KeyboardInterrupt:
                return 0
            except Exception as exc:
                print(f"round error: {type(exc).__name__}: {str(exc)[:200]}", file=sys.stderr)
            time.sleep(args.interval_sec)
        return 0

    if args.check_only:
        with psycopg.connect(MEM_DSN, connect_timeout=8) as mem:
            with mem.cursor() as cur:
                stall = stall_check(cur, args.user, args.stall_hours)
            mem.commit()
        print(json.dumps({"check_only": True, "stall": stall}, ensure_ascii=False))
        return 0

    r = run_round(args.user, args.limit, args.source, args.allow_rule_fallback,
                  args.stall_hours, args.claim_timeout_sec, args.retry_cap)
    print(json.dumps(r, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
