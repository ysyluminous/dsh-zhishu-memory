#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""活表通用调度循环（t-20261207-a9c43c / R2）：selector 物化 → 取活 → 派岗位 → 写回 → 重试熔断。

设计口径（不新增常驻进程、不新建表、不改 R1 列语义）：
- recipe = mem.prompt_template 的一行（key 取最新 version）。selector_sql 是「数据」：
  只允许单条 SELECT（无 `;`、无写操作关键字），缺顶层 LIMIT 时自动包一层
  `select * from (<selector>) lt_sub limit <batch_size>`；所有落库 SQL 一律参数化 %s。
- 物化：执行 selector 得到待处理行 → 每行映射成 mem.agent_job（state='pending'，
  kind='live_table'，带 recipe_key/batch_id/source_hash）。去重靠唯一约束
  (source_type, source_id, recipe_key, source_hash) + `on conflict do nothing`；
  plan_hash 另算（避免撞老唯一索引 agent_job_dedup_idx 导致「源变了却插不进新 job」）。
- 调度：`... where state='pending' and recipe_key=%s order by priority desc, id asc
  limit %s for update skip locked`，两阶段把 pending→running 独占。
- 执行（本版 = 判断岗位，不真调模型）：按 recipe.agent_post 决定岗位、recipe.model
  决定模型，写进 job.progress/model，结果字段（output_ref/confidence/tokens/finished_at）
  留空，状态置 review。**不收尾调模型，留给下一版**。
  说明：agent_job.state 的 CHECK 枚举只有 pending/running/review/done/failed，
  没有 ready；此处沿用 review 作为「已派单待下一版执行」的停泊态，用
  progress.stage='dispatched' 区分。
- 重试/熔断：派单失败（如 agent_post 非法/为空，自动派单必须有具体岗位）→
  attempts+1；attempts>=retry_max → state='failed' 且 fail_code='needs_review'
  （枚举无 needs_review，按卡要求落到 failed 并在 fail_msg 标注）；否则回 pending 重试。
  同一 recipe 连续失败达 --breaker-threshold（默认 5）→ prompt_template.enabled=false
  并打印告警；连续失败数从 DB 尾部状态回算，跨进程/跨轮持久。
- 限额：单次处理最多 batch_size*5 条；累计 cost 超 --cost-limit（默认 0=不限）即停。

用法：
    python tools/live_table.py --recipe <key> --dry-run       # 只算将物化条数+样例3条，不写库
    python tools/live_table.py --recipe <key> --once          # 物化+取一批执行+写回，跑完退出
    python tools/live_table.py --recipe <key> --loop --interval 60
    # 执行侧（R3）：岗位只通过 CLI 认领/回填，不直接写业务表
    python tools/live_table.py --take --recipe <key> --n 5 [--by <ai_id>]
    python tools/live_table.py --complete --job <id> --state done|failed \\
        [--output-ref <path>] [--note <文本>] [--by <ai_id>]
    # 测试用假 recipe 时记得跑完清理（见 tests/test_live_table.py tearDown）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import DEFAULT_USER, MEM_DSN  # noqa: E402

ALLOWED_POSTS = ("auditor", "worker", "scout", "batch")
BREAKER_DEFAULT = 5
KIND = "live_table"

# 写操作/DDL/危险关键字（`;` 另判）；词边界，避免误伤 updated_at/created_at 等列名
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|truncate|grant|revoke|create|copy|merge|call|"
    r"do|vacuum|reindex|into)\b",
    re.I,
)
# 顶层 LIMIT：仅当 selector 以 limit <n>( offset <m>)? 结尾才认为已带 limit，否则包一层
_TOP_LIMIT = re.compile(r"\blimit\s+\d+(\s+offset\s+\d+)?\s*$", re.I | re.S)
_STARTS_SELECT = re.compile(r"^\s*(select|with)\b", re.I)


class RecipeError(RuntimeError):
    """recipe 配置/状态不可运行。"""


class SelectorError(RuntimeError):
    """selector 校验不通过（非单条 SELECT / 含写操作 / 含 `;` 等）。"""


class DispatchError(RuntimeError):
    """派单判断失败（如 agent_post 非法/为空）。"""


class CompleteError(RuntimeError):
    """回填被拒（job 不存在 / 状态非 running / 认领者不匹配）。"""


# ─────────────────────────── selector 校验 + 执行
def validate_selector(sql: str) -> tuple[str, bool]:
    """校验 selector_sql，返回 (可直接执行的 SQL, 是否被自动包了 limit)。

    - 非空、单条 SELECT/CTE、无 `;`、无写操作关键字；
    - 缺顶层 LIMIT 时包成 `select * from (<sql>) lt_sub limit %s`（%s 由调用方传 batch_size）。
    """
    if not isinstance(sql, str) or not sql.strip():
        raise SelectorError("selector_sql 为空")
    s = sql.strip()
    if ";" in s:
        raise SelectorError("selector_sql 含 ';'，只允许单条语句")
    if not _STARTS_SELECT.match(s):
        raise SelectorError("selector_sql 必须以 select / with 开头（只允许单条 SELECT）")
    m = _FORBIDDEN.search(s)
    if m:
        raise SelectorError(f"selector_sql 含写操作/危险关键字: {m.group(1)!r}")
    if _TOP_LIMIT.search(s):
        return s, False
    return f"select * from (\n{s}\n) lt_sub limit %s", True


def execute_selector(cur, sql: str, wrapped: bool, batch_size: int) -> list[dict]:
    if wrapped:
        cur.execute(sql, (batch_size,))
    else:
        cur.execute(sql)
    cols = [d.name for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def _sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def new_job_id() -> str:
    return "aj-" + hashlib.sha1((os.urandom(16) + str(time.time()).encode())).hexdigest()[:20]


def _row_source_hash(row: dict) -> str:
    return _sha(json.dumps(row, ensure_ascii=False, sort_keys=True, default=str))


def _row_source_id(row: dict) -> str:
    for k in ("source_id", "id", "doc_key", "path", "key"):
        v = row.get(k)
        if v not in (None, ""):
            return str(v)
    # 兜底：取第一列
    for v in row.values():
        if v not in (None, ""):
            return str(v)
    return ""


def row_to_job(row: dict, recipe: dict, batch_id: str, user: str) -> dict:
    """selector 一行 → agent_job 插入参数（不落库）。"""
    source_type = str(row.get("source_type") or recipe.get("source_type") or KIND)
    source_id = _row_source_id(row)
    source_hash = str(row.get("source_hash") or _row_source_hash(row))
    try:
        priority = int(row.get("priority") or 2)
    except (TypeError, ValueError):
        priority = 2
    priority = max(1, min(priority, 5))
    recipe_key = recipe["key"]
    plan_hash = _sha(f"{recipe_key}|{source_type}|{source_id}|{source_hash}")
    return {
        "id": new_job_id(),
        "user_id": user,
        "source_type": source_type,
        "source_id": source_id,
        "kind": KIND,
        "state": "pending",
        "priority": priority,
        "plan_hash": plan_hash,
        "source_hash": source_hash,
        "recipe_key": recipe_key,
        "batch_id": batch_id,
        "model": str(recipe.get("model") or ""),
    }


def materialize(cur, recipe: dict, rows: list[dict], batch_id: str, user: str) -> int:
    """按唯一约束去重插入；返回新增 job 数。"""
    inserted = 0
    for row in rows:
        job = row_to_job(row, recipe, batch_id, user)
        cur.execute(
            """insert into mem.agent_job
                 (id, user_id, source_type, source_id, kind, state, priority,
                  plan_hash, source_hash, recipe_key, batch_id, model)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               on conflict do nothing
               returning id""",
            (job["id"], job["user_id"], job["source_type"], job["source_id"], job["kind"],
             job["state"], job["priority"], job["plan_hash"], job["source_hash"],
             job["recipe_key"], job["batch_id"], job["model"]),
        )
        if cur.fetchone():
            inserted += 1
    return inserted


def count_existing(cur, recipe_key: str, jobs: list[dict]) -> int:
    """dry-run 用：这批 key 里已物化过的条数（不写库）。"""
    n = 0
    for job in jobs:
        cur.execute(
            """select 1 from mem.agent_job
                where source_type=%s and source_id=%s and recipe_key=%s and source_hash=%s
                limit 1""",
            (job["source_type"], job["source_id"], job["recipe_key"], job["source_hash"]),
        )
        if cur.fetchone():
            n += 1
    return n


# ─────────────────────────── recipe 读取
def load_recipe(cur, recipe_key: str) -> dict:
    cur.execute(
        """select key, version, source_type, title, model, enabled,
                  selector_sql, agent_post, batch_size, concurrency,
                  output_target, retry_max
             from mem.prompt_template
            where key=%s
            order by version desc
            limit 1""",
        (recipe_key,),
    )
    row = cur.fetchone()
    if not row:
        raise RecipeError(f"recipe 不存在: {recipe_key}")
    cols = ["key", "version", "source_type", "title", "model", "enabled",
            "selector_sql", "agent_post", "batch_size", "concurrency",
            "output_target", "retry_max"]
    return dict(zip(cols, row))


# ─────────────────────────── 派单判断（本版不真调模型）
def dispatch_decision(recipe: dict) -> dict:
    """按 agent_post 决定岗位、model 决定模型；非法/为空则抛 DispatchError（自动派单必须有岗位）。"""
    post = recipe.get("agent_post")
    if post not in ALLOWED_POSTS:
        raise DispatchError(
            f"recipe.agent_post={post!r} 非合法岗位（{','.join(ALLOWED_POSTS)}），无法自动派单"
        )
    model = str(recipe.get("model") or "")
    return {
        "stage": "dispatched",
        "agent_post": post,
        "model": model or "default",
        "note": "R2：已判定岗位与模型，结果字段留给下一版实际调模型",
        "dispatched_at": datetime.now(timezone.utc).isoformat(),
    }


# ─────────────────────────── 连续失败回算（熔断持久化）
def failure_streak(cur, recipe_key: str) -> int:
    """从 DB 尾部回算该 recipe 连续失败数：最近若干终态里，开头连续 failed 的条数。"""
    cur.execute(
        """select state from mem.agent_job
            where recipe_key=%s and state in ('failed','review','done')
            order by updated_at desc, id desc
            limit 100""",
        (recipe_key,),
    )
    streak = 0
    for (state,) in cur.fetchall():
        if state == "failed":
            streak += 1
        else:
            break
    return streak


def disable_recipe(cur, recipe: dict) -> None:
    cur.execute(
        "update mem.prompt_template set enabled=false where key=%s and version=%s",
        (recipe["key"], recipe["version"]),
    )


# ─────────────────────────── 调度/执行/状态流转
def claim_batch(cur, recipe_key: str, limit: int, user: str) -> list[dict]:
    cur.execute(
        """select id, source_type, source_id, priority, attempts, cost, model, progress
             from mem.agent_job
            where state='pending' and recipe_key=%s and user_id=%s
            order by priority desc, id asc
            limit %s
            for update skip locked""",
        (recipe_key, user, max(1, limit)),
    )
    cols = ["id", "source_type", "source_id", "priority", "attempts", "cost", "model", "progress"]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def process_batch(cur, recipe: dict, batch: list[dict], breaker_threshold: int,
                  streak: int) -> dict:
    """对一批已锁定的行做「派单判断 + 状态流转」；返回统计与是否触发熔断。"""
    dispatched = failed = retried = 0
    cost_sum = 0.0
    breaker_tripped = False
    handled = 0
    retry_max = int(recipe.get("retry_max") or 2)
    for job in batch:
        handled += 1
        attempts_new = int(job.get("attempts") or 0) + 1
        # 两阶段认领：pending → running（独占，attempts+1）
        cur.execute(
            """update mem.agent_job
                  set state='running', claimed_at=now(), attempts=%s, updated_at=now()
                where id=%s""",
            (attempts_new, job["id"]),
        )
        try:
            progress = dispatch_decision(recipe)
            cur.execute(
                """update mem.agent_job
                      set state='review', progress=%s::jsonb, model=%s,
                          fail_code='', fail_msg='', updated_at=now()
                    where id=%s""",
                (json.dumps(progress, ensure_ascii=False),
                 progress["model"] if progress["model"] != "default" else "",
                 job["id"]),
            )
            dispatched += 1
            streak = 0
            try:
                cost_sum += float(job.get("cost") or 0)
            except (TypeError, ValueError):
                pass
        except DispatchError as exc:
            msg = str(exc)[:300]
            if attempts_new >= retry_max:
                cur.execute(
                    """update mem.agent_job
                          set state='failed', fail_code='needs_review',
                              fail_msg=%s, updated_at=now()
                        where id=%s""",
                    (f"needs_review: {msg}", job["id"]),
                )
                failed += 1
                streak += 1
            else:
                cur.execute(
                    """update mem.agent_job
                          set state='pending', fail_code='retry_pending',
                              fail_msg=%s, updated_at=now()
                        where id=%s""",
                    (msg, job["id"]),
                )
                retried += 1
                streak += 1
            if streak >= breaker_threshold:
                disable_recipe(cur, recipe)
                breaker_tripped = True
                print(
                    f"[live_table][ALERT] recipe={recipe['key']} 连续 {streak} 次失败 "
                    f">= 阈值 {breaker_threshold}，已置 enabled=false 暂停该 recipe",
                    file=sys.stderr,
                )
                break
    return {
        "dispatched": dispatched,
        "failed": failed,
        "retried": retried,
        "handled": handled,
        "cost_sum": cost_sum,
        "streak": streak,
        "breaker_tripped": breaker_tripped,
    }


# ─────────────────────────── 执行侧接管（R3：take/complete，岗位不直写业务表）
def take(recipe_key: str, n: int = 1, by: str = "live_table_cli") -> list[dict]:
    """原子认领 review/dispatched 的 job。

    单事务内 `for update skip locked`，两线程并发只会有其中一方拿到同一行；
    认领后 state→running、claimed_at=now()、progress 合并
    {stage: running, by, taken_at}（保留既有 stage 历史）。
    返回可直接被岗位消费的 job 列表。
    """
    n = max(1, int(n))
    taken: list[dict] = []
    with psycopg.connect(MEM_DSN, connect_timeout=8) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """select id, source_type, source_id, source_hash, recipe_key, model
                     from mem.agent_job
                    where state='review'
                      and progress->>'stage'='dispatched'
                      and recipe_key=%s
                    order by priority desc, id asc
                    limit %s
                    for update skip locked""",
                (recipe_key, n),
            )
            rows = cur.fetchall()
            now_iso = datetime.now(timezone.utc).isoformat()
            for r in rows:
                cur.execute(
                    """update mem.agent_job
                          set state='running', claimed_at=now(), updated_at=now(),
                              progress = coalesce(progress, '{}'::jsonb) || %s::jsonb
                        where id=%s""",
                    (json.dumps({"stage": "running", "by": by, "taken_at": now_iso},
                                ensure_ascii=False), r[0]),
                )
                taken.append({
                    "id": r[0],
                    "source_type": r[1],
                    "source_id": r[2],
                    "source_hash": r[3],
                    "recipe_key": r[4],
                    "model": r[5],
                })
        conn.commit()
    return taken


def complete(job_id: str, new_state: str, by: str = "live_table_cli",
             output_ref: str | None = None, note: str = "") -> dict:
    """认领者回填 job；done 落 output_ref，failed 累加 attempts 达 retry_max 转 needs_review。

    校验：job 必须 state='running' 且 progress->>'by' == by，否则抛 CompleteError。
    每次回填在 progress.history 追加一条 {at, by, state, note}。
    """
    if new_state not in ("done", "failed"):
        raise CompleteError(f"state 只允许 done|failed，收到 {new_state!r}")
    with psycopg.connect(MEM_DSN, connect_timeout=8) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """select state, attempts, progress, recipe_key, output_ref
                     from mem.agent_job where id=%s for update""",
                (job_id,),
            )
            row = cur.fetchone()
            if not row:
                raise CompleteError(f"job 不存在: {job_id}")
            state, attempts, progress, recipe_key, prev_output_ref = row
            progress = dict(progress or {})
            if state != "running":
                raise CompleteError(f"job 当前 state={state!r}，只有 running 可回填")
            claimed_by = progress.get("by")
            if claimed_by != by:
                raise CompleteError(
                    f"越权：job 由 {claimed_by!r} 认领，--by={by!r} 不匹配，拒绝回填")

            now_iso = datetime.now(timezone.utc).isoformat()
            history = list(progress.get("history") or [])
            history.append({"at": now_iso, "by": by, "state": new_state, "note": note})

            if new_state == "done":
                progress.update({"stage": "done", "by": by, "finished_at": now_iso,
                                 "history": history})
                cur.execute(
                    """update mem.agent_job
                          set state='done', output_ref=%s, progress=%s::jsonb,
                              finished_at=now(), updated_at=now(),
                              fail_code='', fail_msg=''
                        where id=%s""",
                    (output_ref, json.dumps(progress, ensure_ascii=False), job_id),
                )
                result_state = "done"
                result_output_ref = output_ref
            else:
                new_attempts = int(attempts or 0) + 1
                retry_max = 2
                if recipe_key:
                    cur.execute(
                        """select retry_max from mem.prompt_template
                            where key=%s order by version desc limit 1""",
                        (recipe_key,),
                    )
                    rr = cur.fetchone()
                    if rr and rr[0] is not None:
                        retry_max = int(rr[0])
                if new_attempts >= retry_max:
                    progress.update({"stage": "failed", "by": by, "history": history})
                    cur.execute(
                        """update mem.agent_job
                              set state='failed', attempts=%s,
                                  fail_code='needs_review', fail_msg=%s,
                                  progress=%s::jsonb, updated_at=now()
                            where id=%s""",
                        (new_attempts, note, json.dumps(progress, ensure_ascii=False), job_id),
                    )
                    result_state = "failed"
                else:
                    # 退回 review/dispatched 以便重试（attempts 已累加）
                    progress.update({"stage": "dispatched", "by": by, "history": history})
                    cur.execute(
                        """update mem.agent_job
                              set state='review', attempts=%s,
                                  fail_code='', fail_msg='',
                                  progress=%s::jsonb, updated_at=now()
                            where id=%s""",
                        (new_attempts, json.dumps(progress, ensure_ascii=False), job_id),
                    )
                    result_state = "review"
                result_output_ref = prev_output_ref
        conn.commit()
    return {
        "id": job_id,
        "state": result_state,
        "attempts": int(attempts or 0) if new_state == "done" else new_attempts,
        "output_ref": result_output_ref,
        "progress": progress,
    }


# ─────────────────────────── 顶层流程
def _recipe_or_raise(cur, recipe_key: str) -> dict:
    recipe = load_recipe(cur, recipe_key)
    if not recipe.get("enabled"):
        raise RecipeError(f"recipe 已停用（enabled=false）: {recipe_key}")
    return recipe


def dry_run(recipe_key: str, user: str = DEFAULT_USER) -> dict:
    with psycopg.connect(MEM_DSN, connect_timeout=8) as conn:
        with conn.cursor() as cur:
            recipe = _recipe_or_raise(cur, recipe_key)
            sql, wrapped = validate_selector(recipe["selector_sql"] or "")
            batch_size = int(recipe.get("batch_size") or 20)
            rows = execute_selector(cur, sql, wrapped, batch_size)
            jobs = [row_to_job(r, recipe, "dryrun", user) for r in rows]
            existing = count_existing(cur, recipe["key"], jobs)
        conn.rollback()  # 只读：确保不写
    samples = []
    for j in jobs[:3]:
        samples.append({
            "source_type": j["source_type"],
            "source_id": j["source_id"],
            "source_hash": j["source_hash"][:16] + "…",
        })
    return {
        "recipe": recipe_key,
        "enabled": True,
        "auto_wrapped_limit": wrapped,
        "batch_size": batch_size,
        "selected_count": len(rows),
        "already_materialized": existing,
        "would_insert": len(rows) - existing,
        "samples": samples,
    }


def run_once(recipe_key: str, user: str = DEFAULT_USER, breaker_threshold: int = BREAKER_DEFAULT,
             cost_limit: float = 0.0) -> dict:
    t0 = time.time()
    batch_id = f"lt-{int(time.time())}-{os.urandom(3).hex()}"
    with psycopg.connect(MEM_DSN, connect_timeout=8) as conn:
        with conn.cursor() as cur:
            recipe = _recipe_or_raise(cur, recipe_key)
            sql, wrapped = validate_selector(recipe["selector_sql"] or "")
            batch_size = int(recipe.get("batch_size") or 20)
            cap = batch_size * 5

            # 物化
            rows = execute_selector(cur, sql, wrapped, batch_size)
            inserted = materialize(cur, recipe, rows, batch_id, user)
            conn.commit()

            # 持续取活直到 cap / 无活 / 熔断 / 成本超限
            streak = failure_streak(cur, recipe["key"])
            processed = dispatched = failed = retried = 0
            cost_total = 0.0
            batches = 0
            breaker_tripped = False
            while processed < cap:
                limit = min(batch_size, cap - processed)
                batch = claim_batch(cur, recipe["key"], limit, user)
                if not batch:
                    break
                stats = process_batch(cur, recipe, batch, breaker_threshold, streak)
                conn.commit()
                batches += 1
                processed += stats["handled"]
                dispatched += stats["dispatched"]
                failed += stats["failed"]
                retried += stats["retried"]
                cost_total += stats["cost_sum"]
                streak = stats["streak"]
                if stats["breaker_tripped"]:
                    breaker_tripped = True
                    break
                if cost_limit and cost_total >= float(cost_limit):
                    print(f"[live_table] 累计成本 {cost_total} >= cost_limit {cost_limit}，停止",
                          file=sys.stderr)
                    break
            recipe = load_recipe(cur, recipe_key)  # 回读 enabled（熔断/外部停用都在这里反映）
        conn.commit()
    return {
        "recipe": recipe_key,
        "batch_id": batch_id,
        "auto_wrapped_limit": wrapped,
        "batch_size": batch_size,
        "cap": cap,
        "materialized": inserted,
        "processed": processed,
        "dispatched": dispatched,
        "failed": failed,
        "retried": retried,
        "batches": batches,
        "breaker_tripped": breaker_tripped,
        "recipe_enabled_after": bool(recipe.get("enabled")),
        "cost_total": round(cost_total, 6),
        "duration_s": round(time.time() - t0, 2),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="活表通用调度循环（selector 物化→取活→派岗位→写回→重试熔断）")
    ap.add_argument("--recipe", help="mem.prompt_template.key（取最新 version）；--complete 不需要")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="只算将物化条数+样例3条，不写库")
    mode.add_argument("--once", action="store_true", help="物化+取一批执行+写回，跑完退出")
    mode.add_argument("--loop", action="store_true", help="循环（给人工/外部调度调用，非常驻服务）")
    mode.add_argument("--take", action="store_true",
                      help="原子认领 review/dispatched 的 job（state→running）")
    mode.add_argument("--complete", action="store_true", help="认领者回填 job（done/failed）")
    ap.add_argument("--interval", type=int, default=60, help="--loop 间隔秒，默认 60")
    ap.add_argument("--user", default=DEFAULT_USER)
    ap.add_argument("--breaker-threshold", type=int, default=BREAKER_DEFAULT,
                    help="同一 recipe 连续失败多少次后停用（默认 5）")
    ap.add_argument("--cost-limit", type=float, default=0.0, help="单次累计成本上限，0=不限")
    ap.add_argument("--n", type=int, default=1, help="--take 认领条数，默认 1")
    ap.add_argument("--job", help="--complete 的 job id")
    ap.add_argument("--state", choices=["done", "failed"], help="--complete 目标状态")
    ap.add_argument("--output-ref", default=None, help="--complete done 时产物指针")
    ap.add_argument("--note", default="", help="--complete 备注（failed 时进 fail_msg/history）")
    ap.add_argument("--by", default=None, help="认领者 ai_id（take/complete 必填且需一致）")
    args = ap.parse_args()
    by = args.by or "live_table_cli"

    try:
        if args.complete:
            if not args.job:
                raise CompleteError("--complete 需要 --job <id>")
            if not args.state:
                raise CompleteError("--complete 需要 --state done|failed")
            print(json.dumps(complete(args.job, args.state, by,
                                      args.output_ref, args.note),
                             ensure_ascii=False))
            return 0
        if args.take:
            if not args.recipe:
                raise RecipeError("--take 需要 --recipe <key>")
            print(json.dumps(take(args.recipe, args.n, by), ensure_ascii=False))
            return 0
        if not args.recipe:
            raise RecipeError("--dry-run/--once/--loop 需要 --recipe <key>")
        if args.dry_run:
            print(json.dumps(dry_run(args.recipe, args.user), ensure_ascii=False))
            return 0
        if args.once:
            print(json.dumps(run_once(args.recipe, args.user, args.breaker_threshold,
                                      args.cost_limit), ensure_ascii=False))
            return 0
        # loop
        while True:
            try:
                r = run_once(args.recipe, args.user, args.breaker_threshold, args.cost_limit)
                print(json.dumps(r, ensure_ascii=False))
                if r.get("breaker_tripped") or not r.get("recipe_enabled_after", True):
                    print(f"[live_table] recipe={args.recipe} 已停用，循环退出", file=sys.stderr)
                    return 0
            except RecipeError as exc:
                print(f"[live_table] {exc}", file=sys.stderr)
                return 2
            except KeyboardInterrupt:
                return 0
            except Exception as exc:  # noqa: BLE001
                print(f"[live_table] round error: {type(exc).__name__}: {str(exc)[:200]}",
                      file=sys.stderr)
            time.sleep(max(1, args.interval))
    except (RecipeError, SelectorError, CompleteError) as exc:
        print(f"[live_table] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
