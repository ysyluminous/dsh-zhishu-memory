"""写回契约闸门测试（t-20261203-f68264）。

覆盖三道闸（改动都在 app/collab.py 的 dispatch/finish）：
  ① dispatch 前置检查：已有 finish 痕迹（任意时间）或近 24h progress/heartbeat
     → 拒绝并返回证据摘要（fail_code=duplicate_dispatch）；事故靶子 t-20261203-2154a0。
  ② finish 前置校验：run_log 缺 claim/progress → 拒绝（fail_code=missing_progress）；
     补 progress 后放行；force=True 人工代收口旁路。
  ③ 正常路径回归：create→dispatch→claim→progress→finish 全通。

运行：cd <repo> && python -m pytest tests/test_collab_writeback_gate.py -v
隔离：独立 user_id=qa-f68264 + 独立测试 AI，跑完自清；不触线上容器（41012 不重启）。
注意：连不上本地 41023/mem 时 FAIL（不静默 skip，单测不许假绿灯）。
"""
from __future__ import annotations

import pytest

from app.collab import (claim, dispatch, finish, progress, roster_delete,
                        roster_save, task_create)
from app.config import MEM_DSN

UID = "qa-f68264"
AI = "qa-ai-f68264"
AI2 = "qa-ai-f68264b"


def _db_up() -> bool:
    import psycopg
    try:
        with psycopg.connect(MEM_DSN, connect_timeout=5):
            return True
    except Exception:  # noqa: BLE001
        return False


@pytest.fixture(scope="module", autouse=True)
def _guard_and_cleanup():
    if not _db_up():
        pytest.fail(f"本地 mem 库不可达（MEM_DSN={MEM_DSN}），请确认 127.0.0.1:41023 已启动——"
                    "写回契约闸门必须真库验证，不做静默 skip")
    yield
    # 自清：qa 用户在本任务产生的四类行
    from app.task_board import _exec
    for sql in (
        "delete from mem.task_run_log where user_id=%s",
        "delete from mem.collab_event where user_id=%s",
        "delete from mem.collab_task where user_id=%s",
    ):
        _exec(sql, (UID,))
    roster_delete(AI, UID)
    roster_delete(AI2, UID)


def _mk_task(title: str) -> str:
    r = task_create(title, kind="task", requirement="闸门测试卡",
                    user_id=UID)
    assert r["ok"] is True
    return r["id"]


def test_setup_roster():
    r = roster_save(AI, name="闸门测试AI", enabled=True, preferred_order=900,
                    user_id=UID)
    assert r["ok"] is True
    # 第二个测试 AI：force 重派会排除原执行 AI，需要有人接盘
    r2 = roster_save(AI2, name="闸门测试AI·备", enabled=True, preferred_order=901,
                     user_id=UID)
    assert r2["ok"] is True
    # 派单修复（t-20261209-87167d）：_pick_ai 只派在线渠道——测试渠道
    # 标记为在线（last_seen_at=now），否则 dispatch 找不到候选。
    from app.task_board import _exec
    _exec("update mem.ai_roster set last_seen_at=now(), health_status='ok' "
          "where user_id=%s and id in (%s,%s)", (UID, AI, AI2))


def test_1_normal_path_dispatch_fresh_card():
    """回归：全新卡（无执行痕迹）dispatch 照常放行。"""
    tid = _mk_task("闸门回归·正常派单")
    r = dispatch(tid, user_id=UID)
    assert r["ok"] is True, r
    assert r["ai_id"] == AI


def test_2_duplicate_dispatch_blocked_after_progress():
    """2154a0 事故复现：claim→progress 交付痕迹已落，再 dispatch 必须被拦并给证据摘要。"""
    tid = _mk_task("闸门回归·重复派单拦截")
    assert dispatch(tid, user_id=UID)["ok"] is True
    assert claim(tid, AI, user_id=UID)["ok"] is True
    p1 = progress(tid, ai_id=AI, done_items=["交付报告 v1"], note="第一轮 progress",
                  user_id=UID)
    assert p1["ok"] is True
    p2 = progress(tid, ai_id=AI, done_items=["交付报告 v2"], note="第二轮 progress",
                  user_id=UID)
    r = dispatch(tid, user_id=UID)
    assert r["ok"] is False, r
    assert r.get("fail_code") == "duplicate_dispatch", r
    ev = r.get("evidence") or []
    assert any(e["event"] == "progress" for e in ev), ev
    print("\n[重复派单被拒回执]", {k: r[k] for k in ("ok", "fail_code")})
    for e in ev:
        print("  evidence:", e["seq"], e["event"], e["ai_id"], e["started_at"], e["note"])


def test_3_finish_missing_progress_rejected():
    """负例：有 claim 无 progress，finish 必须被拒并给出补写路径。"""
    tid = _mk_task("闸门负例·finish 缺 progress")
    assert dispatch(tid, user_id=UID)["ok"] is True
    assert claim(tid, AI, user_id=UID)["ok"] is True
    with pytest.raises(ValueError) as ei:
        finish(tid, ok=True, anchor="test://no-progress", ai_id=AI, user_id=UID)
    assert "missing_progress" in str(ei.value), ei.value
    assert "补写路径" in str(ei.value)
    print("\n[finish 负例被拒]", str(ei.value)[:160])


def test_4_finish_passes_after_progress_backfill():
    """回归：补 progress 后 finish 放行；done 卡再 dispatch 也被拦（finish 痕迹）。"""
    tid = _mk_task("闸门回归·补 progress 后收口")
    assert dispatch(tid, user_id=UID)["ok"] is True
    assert claim(tid, AI, user_id=UID)["ok"] is True
    with pytest.raises(ValueError) as ei:
        finish(tid, ok=True, ai_id=AI, user_id=UID)
    assert "missing_progress" in str(ei.value)
    assert progress(tid, ai_id=AI, done_items=["补写过程"], note="补写",
                    user_id=UID)["ok"] is True
    r = finish(tid, ok=True, anchor="test://with-progress", ai_id=UID and AI, user_id=UID)
    assert r["ok"] is True and r["state"] == "done", r
    # done 卡复派：finish 痕迹（任意时间）→ 拦
    r2 = dispatch(tid, user_id=UID)
    assert r2["ok"] is False and r2.get("fail_code") == "duplicate_dispatch", r2
    assert any(e["event"] == "finish" for e in (r2.get("evidence") or []))
    # force 应急旁路：留痕 dispatch_forced 后放行
    r3 = dispatch(tid, user_id=UID, force=True)
    assert r3["ok"] is True, r3


def test_5_finish_force_bypass_for_manual_close():
    """force 语义（t-20261209-87167d）：仅 owner 可用——非 owner 拒绝（not_owner）；
    owner force 旁路写回校验，finish 行 note 带标记。"""
    tid = _mk_task("闸门旁例·force 代收口")
    assert dispatch(tid, user_id=UID)["ok"] is True
    assert claim(tid, AI, user_id=UID)["ok"] is True
    # 非 owner force → not_owner（force 已收敛为主控强制收口权限）
    with pytest.raises(ValueError) as ei:
        finish(tid, ok=True, anchor="test://force", ai_id=AI, user_id=UID,
               msg="人工代收口", force=True)
    assert "not_owner" in str(ei.value), ei.value
    # owner force 旁路：任务须挂 owner 名下
    from app.collab import task_create, _one, _exec
    owner_tid = task_create("qa-f68264 owner force 探针", kind="task",
                            requirement="探针", user_id="owner")["id"]
    assert claim(owner_tid, "qa-probe-ai", user_id="owner")["ok"] is True
    r = finish(owner_tid, ok=True, anchor="test://force",
               user_id="owner", msg="人工代收口", force=True)
    assert r["ok"] is True, r
    row = _one("select note from mem.task_run_log where user_id='owner' and task_id=%s "
               "and event='finish' order by seq desc limit 1", (owner_tid,))
    assert "force 跳过写回校验" in str(row["note"]), row
    # 探针卡自清（owner 命名空间只删这一张探针卡）
    _exec("delete from mem.collab_task where user_id='owner' and id=%s", (owner_tid,))
    _exec("delete from mem.task_run_log where user_id='owner' and task_id=%s",
          (owner_tid,))
    _exec("delete from mem.collab_event where user_id='owner' and task_id=%s",
          (owner_tid,))
