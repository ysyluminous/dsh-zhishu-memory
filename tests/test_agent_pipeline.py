"""A2 Agentic 管线核心单测：planner 校验 / 去重 / guard / 实体目录白名单。

运行（容器内，连本地库）：
    docker exec zhishu-mem-app python -m pytest tests/test_agent_pipeline.py -q
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import agent_pipeline as ap  # noqa: E402
from app import pipeline_config as pc  # noqa: E402
from app.config import MEM_DSN  # noqa: E402


def _cleanup_job(job_id: str) -> None:
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute("delete from mem.extract where coverage->>'job_id'=%s", (job_id,))
            cur.execute("delete from mem.edge where user_id='owner' and src like 't-%%' and dst like 't-%%'")
            cur.execute("delete from mem.agent_job where id=%s", (job_id,))
        c.commit()


def _make_job(source_type="conversation", source_id="t-test-1", content="测试内容") -> str:
    r = ap.enqueue("owner", source_type, source_id, "queue_item", content)
    assert r["created"], "测试 job 应创建成功"
    rows = ap._rows("select id from mem.agent_job where user_id='owner' and source_id=%s",
                    (source_id,))
    return rows[0]["id"]


# ── planner 校验 ────────────────────────────────────────────────
def test_clean_steps_whitelist():
    obj = {"steps": [
        {"tool": "write_extract", "params": {"kind": "fact", "body": "x", "entity_key": "doc.fact"}},
        {"tool": "rm_rf_everything", "params": {}},          # 白名单外 → 丢弃
        {"tool": "link_graph", "params": {"src": "a", "dst": "b", "relation": "refs"}},
        "not-a-dict",                                        # 形状错 → 丢弃
    ]}
    steps = ap.clean_steps(obj)
    assert [s["tool"] for s in steps] == ["write_extract", "link_graph"]


def test_clean_steps_non_dict():
    assert ap.clean_steps({}) == []
    assert ap.clean_steps({"steps": "nope"}) == []


# ── 实体目录 ────────────────────────────────────────────────────
def test_entity_key_exists():
    assert ap.entity_key_exists("doc.fact") is True
    assert ap.entity_key_exists("extract.fact") is True
    assert ap.entity_key_exists("not.registered") is False
    assert ap.entity_key_exists("") is False


def test_allowed_relations_subset():
    rels = ap.allowed_relations()
    assert rels, "关系白名单不应为空"
    used = {r["relation"] for r in ap._rows("select distinct relation from mem.edge")}
    assert rels <= used
    # 复合关系词取箭头前主词
    assert all("->" not in r for r in rels)


def test_registry_candidates_bounded():
    c = ap.registry_candidates("conversation", limit=20)
    assert 0 < len(c) <= 20
    assert all("entity_key" in x for x in c)


# ── 去重 ────────────────────────────────────────────────────────
def test_enqueue_dedup():
    content = "去重测试内容 " + "x" * 32
    r1 = ap.enqueue("owner", "conversation", "t-dedup-1", "queue_item", content)
    r2 = ap.enqueue("owner", "conversation", "t-dedup-1", "queue_item", content)
    assert r1["created"] is True
    assert r2["created"] is False
    rows = ap._rows("select id from mem.agent_job where user_id='owner' and source_id='t-dedup-1'")
    assert len(rows) == 1
    for r in rows:
        _cleanup_job(r["id"])


# ── executor / guard ────────────────────────────────────────────
def test_unregistered_entity_rejected():
    job = {"id": "aj-test-unreg", "user_id": "owner", "source_type": "conversation",
           "source_id": "t-x"}
    plan_obj = {"steps": [{"tool": "write_extract",
                           "params": {"kind": "fact", "body": "b", "confidence": 0.9,
                                      "entity_key": "not.registered"}}]}
    exe = ap.execute_plan(job, "content", plan_obj)
    assert exe["review"] is True
    assert any("未登记 entity_key" in str(e.get("rejected", "")) for e in exe["evidence"])


def test_low_confidence_goes_review():
    jid = _make_job("conversation", "t-review-1", "低置信样本")
    try:
        plan_obj = {"steps": [{"tool": "write_extract",
                               "params": {"kind": "fact", "body": "b", "confidence": 0.3,
                                          "entity_key": "doc.fact"}}]}
        r = ap.run_job(jid, plan_obj=plan_obj)
        assert r["state"] == "review"
        row = ap._rows("select state, fail_code from mem.agent_job where id=%s", (jid,))[0]
        assert row["state"] == "review"
        assert row["fail_code"] == "low_confidence"
    finally:
        _cleanup_job(jid)


def test_run_job_done_with_high_confidence():
    jid = _make_job("conversation", "t-done-1", "高置信样本")
    try:
        plan_obj = {"steps": [{"tool": "write_extract",
                               "params": {"kind": "fact", "body": "事实", "confidence": 0.9,
                                          "entity_key": "doc.fact"}}]}
        r = ap.run_job(jid, plan_obj=plan_obj)
        assert r["state"] == "done"
        ex = ap._rows("select kind, coverage from mem.extract where coverage->>'job_id'=%s", (jid,))
        assert ex and ex[0]["kind"] == "fact"
        assert ex[0]["coverage"]["entity_key"] == "doc.fact"
    finally:
        _cleanup_job(jid)


def test_attempts_exceeded(monkeypatch):
    jid = _make_job("conversation", "t-attempt-1", "会失败的样本")
    try:
        monkeypatch.setattr(ap, "plan", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
        monkeypatch.setattr(ap.pipeline_config, "get", lambda k, d=None: 1 if k == "max_attempts" else pc.get(k, d))
        r = ap.run_job(jid)
        assert r["state"] == "failed"
        row = ap._rows("select state, fail_code from mem.agent_job where id=%s", (jid,))[0]
        assert row["fail_code"] == "attempts_exceeded"
    finally:
        _cleanup_job(jid)


def test_register_suggestion_created_for_unknown_entity():
    job = {"id": "aj-test-sug", "user_id": "owner", "source_type": "conversation",
           "source_id": "t-x"}
    plan_obj = {"steps": [{"tool": "write_extract",
                           "params": {"kind": "fact", "body": "b", "confidence": 0.9,
                                      "entity_key": "xnew.type"}}]}
    exe = ap.execute_plan(job, "c", plan_obj)
    assert exe["review"] is True
    # 未擅自扩类型：没有 extract 写出；但产出一条登记建议
    ex = ap._rows("select id from mem.extract where coverage->>'job_id'=%s", (job["id"],))
    assert ex == []
    sug = ap._rows("select proposed_key, state from mem.entity_register_suggestion "
                   "where user_id='owner' and proposed_key='xnew.type'")
    assert sug and sug[0]["state"] == "pending"
    # 幂等：再跑一次不重复建
    ap.execute_plan(job, "c", plan_obj)
    sug2 = ap._rows("select count(*) as c from mem.entity_register_suggestion "
                    "where user_id='owner' and proposed_key='xnew.type'")
    assert int(sug2[0]["c"]) == 1


def test_link_graph_cross_l1_blocked():
    job = {"id": "aj-test-cross", "user_id": "owner", "source_type": "conversation",
           "source_id": "t-x"}
    # 用不在白名单的关系词 → 拒绝
    plan_obj = {"steps": [{"tool": "link_graph",
                           "params": {"src": "t-a", "dst": "t-b", "relation": "not-a-relation",
                                      "entity_key": "doc.fact"}}]}
    exe = ap.execute_plan(job, "c", plan_obj)
    assert exe["review"] is True
    assert any("关系词不在白名单" in str(e.get("rejected", "")) for e in exe["evidence"])


# ── 开关 ────────────────────────────────────────────────────────
def test_pipeline_mode_switch():
    before = pc.mode()
    try:
        pc.set_mode("event")
        assert pc.mode() == "event"
        pc.set_mode("nightly")
        assert pc.mode() == "nightly"
    finally:
        pc.set_mode(before)
