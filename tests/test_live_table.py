#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/live_table.py 自测（t-20261207-a9c43c / R2）。

覆盖验收：①dry-run 不写库 ②once 物化并流转状态 ③重复 once 不产生重复 job
④恶意 selector 被拒 ⑤失败达 retry_max 进 failed(fail_code=needs_review) 且熔断停用 recipe
⑥测试数据清理干净。

全部用临时 recipe key 前缀 `__lt_test_` 与临时 source_type，tearDown 按前缀清理。
运行：python tests/test_live_table.py   （或 python -m unittest tests.test_live_table）
"""
from __future__ import annotations

import os
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import psycopg  # noqa: E402

from app.config import DEFAULT_USER, MEM_DSN  # noqa: E402
import live_table as lt  # noqa: E402

PREFIX = "__lt_test_"
SEL_OK = (
    "select path as source_id, hash as source_hash "
    "from mem.doc order by path limit 3"
)


def _count_jobs(recipe_key: str) -> int:
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute("select count(*) from mem.agent_job where recipe_key=%s", (recipe_key,))
            return int(cur.fetchone()[0])


def _job_states(recipe_key: str) -> list[tuple]:
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute(
                "select state, fail_code, progress->>'stage', model "
                "from mem.agent_job where recipe_key=%s order by id", (recipe_key,))
            return cur.fetchall()


def _recipe_enabled(recipe_key: str) -> bool:
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute("select enabled from mem.prompt_template where key=%s "
                        "order by version desc limit 1", (recipe_key,))
            row = cur.fetchone()
            return bool(row and row[0])


def _add_recipe(key: str, *, source_type: str, agent_post, retry_max: int,
                batch_size: int, selector: str = SEL_OK) -> None:
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute(
                """insert into mem.prompt_template
                     (key, version, source_type, template, model, enabled,
                      selector_sql, agent_post, batch_size, concurrency, retry_max)
                   values (%s, 1, %s, '', '', true, %s, %s, %s, 1, %s)""",
                (key, source_type, selector, agent_post, batch_size, retry_max),
            )
        c.commit()


def _cleanup() -> None:
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute("delete from mem.agent_job where recipe_key like %s", (PREFIX + "%",))
            cur.execute("delete from mem.prompt_template where key like %s", (PREFIX + "%",))
        c.commit()


def _insert_review_job(job_id: str, recipe_key: str, source_type: str,
                       attempts: int = 0) -> None:
    """直接造一条 review/dispatched 的 job（不经过 R2 派单，attempts 可控）。"""
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute(
                """insert into mem.agent_job
                     (id, user_id, source_type, source_id, state, recipe_key, attempts,
                      progress, source_hash, plan_hash)
                   values (%s, %s, %s, %s, 'review', %s, %s, %s::jsonb, %s, %s)""",
                (job_id, DEFAULT_USER, source_type, job_id, recipe_key, attempts,
                 '{"stage": "dispatched"}', "h-" + job_id, "p-" + job_id),
            )
        c.commit()


def _job_row(job_id: str):
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute(
                """select state, attempts, fail_code, fail_msg, output_ref, progress,
                          finished_at
                     from mem.agent_job where id=%s""",
                (job_id,),
            )
            return cur.fetchone()


class LiveTableTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _cleanup()

    @classmethod
    def tearDownClass(cls) -> None:
        _cleanup()

    def setUp(self) -> None:
        _cleanup()
        self.ok_key = PREFIX + "ok"
        self.fail_key = PREFIX + "fail"

    def tearDown(self) -> None:
        _cleanup()

    # ④ 恶意 selector 被拒
    def test_selector_rejects_write(self) -> None:
        for bad in (
            "update mem.doc set title='x'",
            "delete from mem.doc",
            "select 1; drop table mem.doc",
            "insert into mem.doc(path) values ('x')",
            "create table evil(x int)",
        ):
            with self.assertRaises(lt.SelectorError, msg=bad):
                lt.validate_selector(bad)

    # 自动包 limit
    def test_selector_autowrap(self) -> None:
        sql, wrapped = lt.validate_selector("select path from mem.doc")
        self.assertTrue(wrapped)
        self.assertIn("lt_sub limit %s", sql)
        sql2, wrapped2 = lt.validate_selector(SEL_OK)
        self.assertFalse(wrapped2)

    # ① dry-run 不写库
    def test_dry_run_no_write(self) -> None:
        _add_recipe(self.ok_key, source_type="lt_test_ok", agent_post="worker",
                    retry_max=2, batch_size=3)
        before = _count_jobs(self.ok_key)
        r = lt.dry_run(self.ok_key)
        after = _count_jobs(self.ok_key)
        self.assertEqual(before, 0)
        self.assertEqual(after, 0, "dry-run 不得写库")
        self.assertEqual(r["selected_count"], 3)
        self.assertEqual(r["would_insert"], 3)
        self.assertEqual(len(r["samples"]), 3)

    # ② once 物化并流转状态
    def test_once_materialize_and_flow(self) -> None:
        _add_recipe(self.ok_key, source_type="lt_test_ok", agent_post="worker",
                    retry_max=2, batch_size=3)
        r = lt.run_once(self.ok_key)
        self.assertEqual(r["materialized"], 3)
        self.assertEqual(r["processed"], 3)
        self.assertEqual(r["dispatched"], 3)
        states = _job_states(self.ok_key)
        self.assertEqual(len(states), 3)
        for state, fail_code, stage, model in states:
            self.assertEqual(state, "review")
            self.assertEqual(stage, "dispatched")
            # 结果字段留空（output_ref 未写、model 来自 recipe=''→空）
            self.assertEqual(fail_code, "")

    # ③ 重复 once 不产生重复 job
    def test_repeat_once_idempotent(self) -> None:
        _add_recipe(self.ok_key, source_type="lt_test_ok", agent_post="worker",
                    retry_max=2, batch_size=3)
        first = lt.run_once(self.ok_key)
        second = lt.run_once(self.ok_key)
        self.assertEqual(first["materialized"], 3)
        self.assertEqual(second["materialized"], 0)
        self.assertEqual(second["processed"], 0)
        self.assertEqual(_count_jobs(self.ok_key), 3, "唯一键保证不重复物化")

    # ⑤ 失败达 retry_max 进 failed(needs_review) + 熔断停用 recipe
    def test_failure_and_breaker(self) -> None:
        # agent_post=None → 自动派单无岗位 → DispatchError
        _add_recipe(self.fail_key, source_type="lt_test_fail", agent_post=None,
                    retry_max=1, batch_size=3)
        r = lt.run_once(self.fail_key, breaker_threshold=2)
        self.assertTrue(r["breaker_tripped"])
        self.assertFalse(r["recipe_enabled_after"])
        self.assertFalse(_recipe_enabled(self.fail_key))
        states = _job_states(self.fail_key)
        failed = [s for s in states if s[0] == "failed"]
        self.assertGreaterEqual(len(failed), 2)
        for state, fail_code, _stage, _model in failed:
            self.assertEqual(state, "failed")
            self.assertEqual(fail_code, "needs_review")


class LiveTableTakeCompleteTest(unittest.TestCase):
    """R3 执行侧：take 原子认领 / complete 认领者校验 / 失败重试 / done 回填。"""

    @classmethod
    def setUpClass(cls) -> None:
        _cleanup()

    @classmethod
    def tearDownClass(cls) -> None:
        _cleanup()

    def setUp(self) -> None:
        _cleanup()
        self.key = PREFIX + "take"
        _add_recipe(self.key, source_type="lt_test_take", agent_post="worker",
                    retry_max=2, batch_size=3)

    def tearDown(self) -> None:
        _cleanup()

    # ① 并发 take：同一 recipe 的 1 条只能被一方认领
    def test_concurrent_take_only_once(self) -> None:
        job_id = PREFIX + "job-conc"
        _insert_review_job(job_id, self.key, "lt_test_take")
        barrier = threading.Barrier(2)
        results: list[list] = []
        lock = threading.Lock()

        def _worker() -> None:
            barrier.wait()
            got = lt.take(self.key, 1, by="ai-conc")
            with lock:
                results.append(got)

        threads = [threading.Thread(target=_worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        total = sum(len(r) for r in results)
        self.assertEqual(total, 1, "并发 take 只能有一方拿到该 job")
        self.assertEqual(len([r for r in results if r]), 1)
        # 被认领者 state=running，另一路拿空
        row = _job_row(job_id)
        self.assertEqual(row[0], "running")
        self.assertEqual(row[5]["stage"], "running")
        self.assertEqual(row[5]["by"], "ai-conc")

    # ② 越权 complete 被拒
    def test_complete_rejects_non_owner(self) -> None:
        job_id = PREFIX + "job-auth"
        _insert_review_job(job_id, self.key, "lt_test_take")
        taken = lt.take(self.key, 1, by="owner-ai")
        self.assertEqual(len(taken), 1)
        with self.assertRaises(lt.CompleteError):
            lt.complete(job_id, "done", by="intruder", output_ref="/tmp/x")
        row = _job_row(job_id)
        self.assertEqual(row[0], "running", "被拒后状态不得改变")

    # ③ 失败重试：retry_max=2，第一次回 review/dispatched，第二次 failed+needs_review
    def test_failed_retry_until_needs_review(self) -> None:
        job_id = PREFIX + "job-retry"
        _insert_review_job(job_id, self.key, "lt_test_take", attempts=0)

        lt.take(self.key, 1, by="ai-retry")
        r1 = lt.complete(job_id, "failed", by="ai-retry", note="boom-1")
        self.assertEqual(r1["state"], "review")
        row1 = _job_row(job_id)
        self.assertEqual(row1[0], "review")
        self.assertEqual(row1[1], 1)
        self.assertEqual(row1[5]["stage"], "dispatched")
        self.assertEqual(len(row1[5]["history"]), 1)

        lt.take(self.key, 1, by="ai-retry")
        r2 = lt.complete(job_id, "failed", by="ai-retry", note="boom-2")
        self.assertEqual(r2["state"], "failed")
        row2 = _job_row(job_id)
        self.assertEqual(row2[0], "failed")
        self.assertEqual(row2[1], 2)
        self.assertEqual(row2[2], "needs_review")
        self.assertEqual(row2[3], "boom-2")
        self.assertEqual(len(row2[5]["history"]), 2)
        self.assertEqual(row2[5]["stage"], "failed")

    # ④ done 后 output_ref 与 progress 正确
    def test_done_writes_output_ref_and_progress(self) -> None:
        job_id = PREFIX + "job-done"
        _insert_review_job(job_id, self.key, "lt_test_take")
        lt.take(self.key, 1, by="ai-done")
        r = lt.complete(job_id, "done", by="ai-done",
                        output_ref="artifacts/out.json", note="ok")
        self.assertEqual(r["state"], "done")
        row = _job_row(job_id)
        state, _attempts, fail_code, _fail_msg, output_ref, progress, finished_at = row
        self.assertEqual(state, "done")
        self.assertEqual(fail_code, "")
        self.assertEqual(output_ref, "artifacts/out.json")
        self.assertEqual(progress["stage"], "done")
        self.assertIsNotNone(finished_at)
        self.assertEqual(len(progress["history"]), 1)
        self.assertEqual(progress["history"][0]["state"], "done")


if __name__ == "__main__":
    unittest.main(verbosity=2)
