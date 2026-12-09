#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""app/pipeline_api.py 自测（t-20261208-3513f0，P1 后端）。

覆盖验收：① PUT 改 model 后 GET 回读一致 ② stats 数字与 SQL 一致（±0）
③ enabled=false 时 run 不取任务（不落 agent_job）④ run 一批落 agent_job（集成，真实调 8090）
⑤ 日志接口能返回 >=1 行。

集成用例需要本地 8090 Qwen4 可达；不可达时自动 skip（不是 skip 掩盖 bug：本机 8090 常驻）。
临时数据：doc 用 `__pipeline_test_` 前缀，tearDown 按前缀清理（doc 无外键，agent_job 按 source_id 删）。
运行：python tests/test_pipeline_api.py   （或 python -m pytest tests/test_pipeline_api.py -q）
"""
from __future__ import annotations

import json
import hashlib
import os
import shutil
import sys
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402

from app import pipeline_api as pa  # noqa: E402
from app.config import DATA_DIR, DEFAULT_USER, MEM_DSN  # noqa: E402

PREFIX = "__pipeline_test_"
KEY_SUM = "pipeline-summarize-doc"
KEY_EMB = "pipeline-embed-entity"


def _ensure_apikey_key() -> None:
    """conftest 把 MEM_DATA_DIR 指到临时目录，apikey.key 不在那里；
    从 .env 读回真实 MEM_DATA_DIR，把密钥文件复制过来，保证解密可用。
    不复制的话 apikey_crypto 会生成新密钥，decrypt 返回空串 → 401。"""
    env_file = ROOT / ".env"
    real_data_dir = None
    try:
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line.startswith("MEM_DATA_DIR="):
                real_data_dir = line.split("=", 1)[1].strip()
                break
    except Exception:
        pass
    if not real_data_dir:
        return
    src = Path(real_data_dir) / "secrets" / "apikey.key"
    if not src.exists():
        return
    dst = DATA_DIR / "secrets" / "apikey.key"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


_ensure_apikey_key()


def _sql(sql: str, params: tuple = ()) -> list[tuple]:
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute(sql, params)
            if cur.description is None:
                return []
            return cur.fetchall()


def _sqlone(sql: str, params: tuple = ()) -> tuple | None:
    rows = _sql(sql, params)
    return rows[0] if rows else None


def _qwen4_up() -> bool:
    """8090 可达性（Bearer zhishu-local，与 vendor_test 同口径，不回显密钥）。"""
    try:
        req = urllib.request.Request("http://127.0.0.1:8090/v1/models",
                                     headers={"Authorization": "Bearer zhishu-local"})
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def _emb_up() -> bool:
    """18081 embedding 可达性（embed 两段式集成用例前置）。"""
    try:
        with urllib.request.urlopen("http://127.0.0.1:18081/v1/models", timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def _qdrant_delete_point(entity_id: str) -> None:
    """只删指定 point（测试自产点清理；不动任何现有真实点）。"""
    pid = pa._point_id(entity_id)
    req = urllib.request.Request(
        f"http://127.0.0.1:41024/collections/mem_entities/points?wait=true",
        data=json.dumps({"ids": [pid]}).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        assert r.status == 200, r.read()[:200]


class TestPipelineConfig(unittest.TestCase):
    """① 配置读写回读一致。"""

    def test_defaults_seeded_and_readback(self):
        for key in (KEY_SUM, KEY_EMB):
            pa.put_config(key, {"model": pa.DEFAULTS[key]["model"],
                                "batch_size": pa.DEFAULTS[key]["batch_size"],
                                "enabled": pa.DEFAULTS[key]["enabled"]})
            pa._ensure_default(key)
            cfg = pa._config(key)
            self.assertTrue(cfg["model"])
            self.assertEqual(cfg["batch_size"], 20)
            self.assertEqual(cfg["concurrency"], 1)
            self.assertFalse(cfg["enabled"])  # 默认关
        self.assertEqual(pa._config(KEY_SUM)["output_target"], "summaries/")
        self.assertEqual(pa._config(KEY_EMB)["output_target"], "qdrant:mem_entities")
        # embed 模型行已登记（幂等）
        row = _sqlone("select 1 from mem.llm_model where id='mdl-local-embed-0001'")
        self.assertIsNotNone(row)

    def test_put_then_get_consistent(self):
        cfg = pa.put_config(KEY_SUM, {"model": "mdl-505752a69528", "batch_size": 5,
                                      "enabled": True})
        self.assertEqual(cfg["model"], "mdl-505752a69528")
        self.assertEqual(cfg["batch_size"], 5)
        self.assertTrue(cfg["enabled"])
        got = pa._config(KEY_SUM)
        self.assertEqual(got["model"], cfg["model"])
        self.assertEqual(got["batch_size"], cfg["batch_size"])
        self.assertEqual(got["enabled"], cfg["enabled"])
        self.assertEqual(got["template"], cfg["template"])
        # concurrency 强制 1（单槽模型）
        self.assertEqual(got["concurrency"], 1)
        # 回读 DB 原值：model 就地更新，不产生版本 churn
        ver = _sqlone("select version from mem.prompt_template where key=%s "
                      "order by version desc limit 1", (KEY_SUM,))[0]
        self.assertEqual(ver, 1)
        pa.put_config(KEY_SUM, {"model": pa.DEFAULTS[KEY_SUM]["model"],
                                "enabled": False})  # 还原默认
        self.assertFalse(pa._config(KEY_SUM)["enabled"])

    def test_put_rejects_bad_batch(self):
        with self.assertRaises(ValueError):
            pa.put_config(KEY_SUM, {"batch_size": 999})
        with self.assertRaises(ValueError):
            pa.put_config("no-such-key", {})


class TestPipelineStats(unittest.TestCase):
    """② stats 与 SQL 一致（±0）。"""

    def test_stats_matches_sql(self):
        pa._ensure_default(KEY_SUM)
        s = pa.stats(KEY_SUM)
        total = _sqlone("select count(*) from mem.doc where kind = any(%s) "
                        "and char_length(body) > 200",
                        ("{event,artifact,note}",))[0]
        self.assertEqual(s["total"], int(total))
        states = dict(_sql("select state, count(*) from mem.agent_job "
                           "where recipe_key=%s group by 1", (KEY_SUM,)))
        self.assertEqual(s["done"], int(states.get("done", 0)))
        self.assertEqual(s["failed"], int(states.get("failed", 0)))
        self.assertEqual(s["pending"], int(states.get("pending", 0)))
        self.assertEqual(s["running"], int(states.get("running", 0)))
        self.assertEqual(s["remaining"],
                        max(0, s["total"] - s["done"] - s["failed"] - s["pending"] - s["running"]))
        e = pa.stats(KEY_EMB)
        etotal = _sqlone("select count(*) from mem.entity where name <> ''")[0]
        self.assertEqual(e["total"], int(etotal))


class TestPipelineDisabled(unittest.TestCase):
    """③ enabled=false 时 run 不取任务。"""

    def test_disabled_run_no_tasks(self):
        pa.put_config(KEY_SUM, {"enabled": False})
        before = _sqlone("select count(*) from mem.agent_job where recipe_key=%s",
                         (KEY_SUM,))[0]
        res = pa.run_batch(KEY_SUM, limit=1)
        self.assertFalse(res["ok"])
        self.assertIn("未启用", res["error"])
        after = _sqlone("select count(*) from mem.agent_job where recipe_key=%s",
                       (KEY_SUM,))[0]
        self.assertEqual(before, after)
        res2 = pa.run_batch(KEY_EMB, limit=1)
        self.assertFalse(res2["ok"])  # embed 同样默认关


class TestPipelineRunBatch(unittest.TestCase):
    """④ run 一批落 agent_job（集成，真实调 8090）+ ⑤ 日志可读。"""

    @classmethod
    def setUpClass(cls):
        if not _qwen4_up():
            raise unittest.SkipTest("8090 Qwen4 不可达，跳过集成用例")
        # 诊断：确认 _vendor_base 在 pytest 环境下能正确解密密钥
        base, key, style = pa._vendor_base(pa._config(KEY_SUM)["model"])
        print(f"\n[_vendor_base] base={base} key_len={len(key)} style={style}")
        assert len(key) > 0, "api_key 为空——apikey.key 未复制到临时 DATA_DIR"
        pa.put_config(KEY_SUM, {"enabled": True, "batch_size": 1})
        cls.path = f"{PREFIX}{int(time.time())}"
        # updated_at 置过去：_pick_sources 按 updated_at asc 取，会先取到这条自测文档
        _sql(
            "insert into mem.doc (path,kind,title,body,hash,version,user_id,updated_at) "
            "values (%s,'note','流水线自测文档','流水线后端自测：' || repeat('甲',300),"
            "%s,1,'owner',now() - interval '10 years')",
            (cls.path, hashlib.sha1(cls.path.encode()).hexdigest()))

    @classmethod
    def tearDownClass(cls):
        _sql("delete from mem.doc where path like %s", (PREFIX + "%",))
        _sql("delete from mem.agent_job where recipe_key=%s and source_id like %s",
             (KEY_SUM, PREFIX + "%"))
        # 还原默认配置（batch_size/model 也还原，避免污染后续测试轮）
        pa.put_config(KEY_SUM, {"model": pa.DEFAULTS[KEY_SUM]["model"],
                                "batch_size": pa.DEFAULTS[KEY_SUM]["batch_size"],
                                "enabled": False})

    def test_01_run_batch_writes_job_and_summary(self):
        t0 = time.monotonic()
        res = pa.run_batch(KEY_SUM, limit=1)
        dur = time.monotonic() - t0
        self.assertTrue(res["ok"])
        self.assertEqual(res["picked"], 1)
        self.assertEqual(res["done"], 1)
        self.assertLess(res["duration_ms"], 120000)
        job = _sqlone("select state, model, output_ref, attempts, source_id from mem.agent_job "
                      "where recipe_key=%s and batch_id=%s",
                      (KEY_SUM, res["batch_id"]))
        self.assertIsNotNone(job)
        self.assertEqual(job[0], "done")
        self.assertEqual(job[1], pa._config(KEY_SUM)["model"])
        self.assertEqual(job[3], 1)  # 一次成功
        self.assertTrue(job[2])  # output_ref 指向 summaries jsonl
        self.assertEqual(job[4], self.path)  # 处理的就是自测文档
        line = Path(job[2]).read_text(encoding="utf-8").strip().splitlines()[-1]
        rec = json.loads(line)
        self.assertEqual(rec["id"], self.path)
        self.assertTrue(0 < len(rec["summary"]) <= 80)
        # stats 跟着走
        self.assertEqual(pa.stats(KEY_SUM)["done"],
                         int(_sqlone("select count(*) from mem.agent_job "
                                     "where recipe_key=%s and state='done'", (KEY_SUM,))[0]))

    def test_02_logs_readable(self):
        out = pa.logs(KEY_SUM, tail=200)
        self.assertTrue(out["total"] >= 1)
        self.assertGreaterEqual(len(out["lines"]), 1)
        events = {ln.get("event") for ln in out["lines"] if isinstance(ln, dict)}
        self.assertIn("batch_start", events)
        self.assertIn("batch_done", events)


def _qdrant_point_ids() -> set[str]:
    """scroll 全量 point id（embed 两段式测试按 id 断言，免疫夜间自动化并发写点）。"""
    ids: set[str] = set()
    offset = None
    while True:
        body: dict = {"limit": 1000, "with_payload": False, "with_vector": False}
        if offset:
            body["offset"] = offset
        req = urllib.request.Request(
            "http://127.0.0.1:41024/collections/mem_entities/points/scroll",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read())
        pts = data.get("result", {}).get("points", [])
        if not pts:
            break
        ids.update(str(p["id"]) for p in pts)
        nxt = data.get("result", {}).get("next_page_offset")
        if not nxt:
            break
        offset = nxt
    return ids


class TestEmbedTwoStages(unittest.TestCase):
    """t-20261208-227903 验收：① 只跑 produce 落文件不改 Qdrant ② 只跑 write points 增加
    ③ A 停掉后 B 仍写完剩余 ④ stats 三数与文件对账 ⑤ 失败条目下一轮 B 可重试。

    选样口径：取 Qdrant 里还没有 point 的实体（幂等 upsert 覆盖同一点，按 id 断言，
    不受夜间自动化并发写点影响）。
    """

    @classmethod
    def setUpClass(cls):
        if not _emb_up():
            raise unittest.SkipTest("18081 embedding 不可达，跳过 embed 两段式集成用例")
        pa.put_config(KEY_EMB, {"enabled": True, "batch_size": 5})
        have = _qdrant_point_ids()
        rows = _sql("select id from mem.entity where name <> '' "
                    "order by updated_at desc")
        cls.ids = []
        for (eid,) in rows:
            if pa._point_id(eid) not in have and eid not in cls.ids:
                cls.ids.append(eid)
            if len(cls.ids) == 2:
                break
        if len(cls.ids) < 2:
            raise unittest.SkipTest("Qdrant 几乎没有缺点实体，跳过（无法验证新增）")

    @classmethod
    def tearDownClass(cls):
        _sql("delete from mem.agent_job where recipe_key=%s and source_id = any(%s)",
             (KEY_EMB, cls.ids))
        pa.put_config(KEY_EMB, {"enabled": False})  # 还原默认关

    def test_01_produce_only_writes_queue_not_qdrant(self):
        before = _qdrant_point_ids()
        res = pa.run_batch(KEY_EMB, limit=2, stage="embed")
        self.assertTrue(res["ok"])
        self.assertEqual(res["stage"], "embed")
        self.assertEqual(res["done"], 2)
        queued = [str(r["id"]) for r in pa.vq.read_embedded(pa.DATA_DIR)]
        self.assertEqual(len(queued), 2)
        self.assertEqual(pa.vq.counts(pa.DATA_DIR)["embedded"], 2)
        # A 不写 Qdrant：produce 前后这些 point 的存在性不变（幂等覆盖也算「不改」）
        after = _qdrant_point_ids()
        for i in queued:
            self.assertEqual(pa._point_id(i) in before, pa._point_id(i) in after)

    def test_02_write_only_increases_points(self):
        queued = [str(r["id"]) for r in pa.vq.read_embedded(pa.DATA_DIR)]
        self.assertEqual(len(queued), 2)
        res = pa.run_batch(KEY_EMB, limit=2, stage="write")
        self.assertTrue(res["ok"])
        self.assertEqual(res["stage"], "write")
        self.assertEqual(res["done"], 2)
        # B 写库：这两条 point 出现（按 id 断言，不数总数——夜间自动化会并发加点）
        have = _qdrant_point_ids()
        self.assertTrue(all(pa._point_id(i) in have for i in queued))
        q = pa.vq.counts(pa.DATA_DIR)
        self.assertEqual(q["embedded"], 0)   # 待写库清零
        self.assertEqual(q["written"], 2)     # 移入 written

    def test_03_stats_three_numbers(self):
        s = pa.stats(KEY_EMB)
        q = pa.vq.counts(pa.DATA_DIR)
        self.assertEqual(s["embedded_done"], q["written"] + q["failed"] + q["embedded"])
        self.assertEqual(s["written_done"], q["written"])
        self.assertEqual(s["pending_write"], q["embedded"])

    def test_04_failed_retry_next_round(self):
        # 模拟 B 失败遗留：造一条 pending 队列行，先强制 upsert 失败，再放行重试
        rec = {"id": "__pipeline_test_embed_fail", "vector": [0.01] * 2560,
               "kind": "note", "name": "失败重试用"}
        pa.vq.append_embedded(pa.DATA_DIR, [rec])
        orig = pa._qdrant_upsert_points

        def boom(points):
            if any(str((p.get("payload") or {}).get("id")) == "__pipeline_test_embed_fail"
                   for p in points):
                raise RuntimeError("forced failure for retry test")
            return orig(points)

        pa._qdrant_upsert_points = boom
        try:
            res = pa.run_batch(KEY_EMB, limit=1, stage="write")
        finally:
            pa._qdrant_upsert_points = orig
        self.assertEqual(res["failed"], 1)
        q = pa.vq.counts(pa.DATA_DIR)
        self.assertEqual(q["failed"], 1)      # 失败移入 failed-*.jsonl（带 error）
        self.assertEqual(q["embedded"], 0)
        failed_rec = pa.vq.read_failed(pa.DATA_DIR)[0]
        self.assertIn("forced failure", failed_rec["error"])

        # 下一轮 B 再取：成功 → written，failed 清空（可重试验收）
        res2 = pa.run_batch(KEY_EMB, limit=1, stage="write")
        self.assertEqual(res2["done"], 1)
        q = pa.vq.counts(pa.DATA_DIR)
        self.assertEqual(q["failed"], 0)
        self.assertEqual(q["written"], 3)
        # 清理本测试自产点（不动任何现有真实点）
        _qdrant_delete_point("__pipeline_test_embed_fail")

    def test_05_unknown_stage_rejected(self):
        with self.assertRaises(ValueError):
            pa.run_batch(KEY_EMB, limit=1, stage="bogus")


if __name__ == "__main__":
    unittest.main(verbosity=2)
