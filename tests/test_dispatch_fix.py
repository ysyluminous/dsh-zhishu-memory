"""派单修复测试（t-20261209-87167d）。

覆盖（验收口径）：
  ① _pick_ai 排除 manual_only=true（trae-cn 型手动通道）
  ② _pick_ai 排除离线渠道（health_status 非 ok / last_seen_at 为空 / >2h）
  ③ timeout_sweep 超时回收为 pending（ai_id 空、attempt 不变、事件 reclaim）
  ④ force_close 只有 owner 可用（非 owner 拒绝；owner force 置 done 并写 force_close）

运行：cd <repo> && MEM_DSN=postgresql://postgres:postgres@127.0.0.1:41023/mem python -m pytest tests/test_dispatch_fix.py -v
隔离：独立 user_id=qa-dispatchfix + 独立测试 AI，跑完自清；不触线上容器（41012 不重启）。
注意：连不上本地 41023/mem 时 FAIL（不静默 skip）。
"""
from __future__ import annotations

import pytest

from app.collab import (_fail_task, _pick_ai, claim, finish, heartbeat, progress,
                        roster_delete, roster_save, task_create, timeout_sweep,
                        _rows)
from app.config import MEM_DSN

UID = "qa-dispatchfix"
AI_OFFLINE_MANUAL = "qa-dispatchfix-manual"   # manual_only=true
AI_OFFLINE_STALE = "qa-dispatchfix-stale"    # last_seen_at > 2h 前
AI_OFFLINE_NULL = "qa-dispatchfix-nulls"     # last_seen_at 为空
AI_ONLINE = "qa-dispatchfix-online"          # 在线（刚 claim 过）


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
        pytest.fail(f"本地 mem 库不可达（MEM_DSN={MEM_DSN}），请确认 127.0.0.1:41023 已启动")
    yield
    from app.task_board import _exec
    for sql in (
        "delete from mem.task_run_log where user_id=%s",
        "delete from mem.collab_event where user_id=%s",
        "delete from mem.collab_task where user_id=%s",
    ):
        _exec(sql, (UID,))
    for ai in (AI_OFFLINE_MANUAL, AI_OFFLINE_STALE, AI_OFFLINE_NULL, AI_ONLINE):
        roster_delete(ai, UID)


def _save(ai: str, order: int, health: str = "unknown", **kw) -> dict:
    r = roster_save(ai, name=f"测试{ai}", enabled=True, preferred_order=order,
                    health_status=health, user_id=UID, **kw)
    assert r["ok"] is True, r
    return r


def _set_last_seen(ai: str, when) -> None:
    from app.task_board import _exec
    from datetime import datetime, timedelta, timezone
    if when is None:
        _exec("update mem.ai_roster set last_seen_at=null where user_id=%s and id=%s", (UID, ai))
    else:
        _exec("update mem.ai_roster set last_seen_at=%s where user_id=%s and id=%s",
              (when, UID, ai))


def _mk_task(title: str) -> str:
    r = task_create(title, kind="task", requirement="派单修复测试卡", user_id=UID)
    assert r["ok"] is True
    return r["id"]


def test_setup_roster():
    _save(AI_OFFLINE_MANUAL, 100)
    _save(AI_OFFLINE_STALE, 110)
    _save(AI_OFFLINE_NULL, 120)
    _save(AI_ONLINE, 130, health="ok")
    # manual_only 走 SQL（roster_save 不收该参数，列由迁移补上）
    from app.task_board import _exec
    _exec("update mem.ai_roster set manual_only=true where user_id=%s and id=%s",
          (UID, AI_OFFLINE_MANUAL))
    # stale：2.5 小时前（超出 2h 在线窗口）；nulls：从未心跳；manual：手动通道
    from datetime import datetime, timedelta, timezone
    _set_last_seen(AI_OFFLINE_STALE,
                   datetime.now(timezone.utc) - timedelta(hours=2, minutes=30))
    _set_last_seen(AI_OFFLINE_NULL, None)
    # online 的 last_seen_at 留空，由 test_3 通过真实 claim 刷新


def test_1_pick_ai_excludes_manual_offline():
    """①②：manual_only / 离线（stale / null）一律不选；在线渠道可选中。"""
    # 在线渠道补一个新鲜 last_seen（模拟刚心跳过）
    from app.task_board import _exec
    from datetime import datetime, timezone
    _exec("update mem.ai_roster set last_seen_at=now() where user_id=%s and id=%s",
          (UID, AI_ONLINE))
    picked = _pick_ai(user_id=UID)
    assert picked is not None, "应至少有一个在线候选"
    assert picked["id"] == AI_ONLINE, f"应选中在线渠道，实际 {picked['id']}"
    # 显式排除在线渠道后，无候选 → None
    assert _pick_ai(exclude={AI_ONLINE}, user_id=UID) is None


def test_2_pick_ai_health_not_ok_excluded():
    """②：health_status='degraded' 的渠道即使 last_seen 新鲜也不选。"""
    _save("qa-dispatchfix-degraded", 140)
    from app.task_board import _exec
    from datetime import datetime, timezone
    _exec("update mem.ai_roster set health_status='degraded' where user_id=%s and id=%s",
          (UID, "qa-dispatchfix-degraded"))
    _set_last_seen("qa-dispatchfix-degraded", datetime.now(timezone.utc))
    picked = _pick_ai(exclude={AI_ONLINE}, user_id=UID)
    assert picked is None, "degraded 渠道不应被选中"


def test_3_claim_refreshes_last_seen_and_pick_works():
    """claim 刷新 last_seen_at：claim 后该渠道可被 _pick_ai 选中（heartbeat 同口径）。"""
    tid = _mk_task("认领刷新在线窗口")
    claim(tid, AI_ONLINE, user_id=UID)
    row = _rows("select last_seen_at from mem.ai_roster where user_id=%s and id=%s",
                (UID, AI_ONLINE))
    assert row and row[0]["last_seen_at"] is not None, "claim 应刷新 last_seen_at"
    picked = _pick_ai(user_id=UID)
    assert picked and picked["id"] == AI_ONLINE


def test_4_timeout_reclaims_to_pending():
    """③：超时任务回收为 pending、ai_id 空、attempt 不变，事件 reclaim。"""
    tid = _mk_task("超时回收测试")
    claim(tid, AI_OFFLINE_NULL, user_id=UID)   # claimed
    heartbeat(tid, AI_OFFLINE_NULL, user_id=UID)  # running + heartbeat_at=now
    # 手工把心跳回拨 25 分钟（超过 HEARTBEAT_TIMEOUT_MIN=20）
    from app.task_board import _exec
    from datetime import datetime, timedelta, timezone
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=25)
    _exec("update mem.collab_task set heartbeat_at=%s where user_id=%s and id=%s",
          (cutoff, UID, tid))
    # 让所有候选离线（AI_ONLINE 的新鲜 last_seen 回拨 3h）→ 无在线候选 → 留 pending
    _exec("update mem.ai_roster set last_seen_at=now()-interval '3 hours' "
          "where user_id=%s", (UID,))
    before = _rows("select attempt from mem.collab_task where user_id=%s and id=%s",
                   (UID, tid))
    res = timeout_sweep(user_id=UID)
    assert res["timed_out"] >= 1, res
    t = _rows("select state, ai_id, attempt from mem.collab_task where user_id=%s and id=%s",
              (UID, tid))
    assert t[0]["state"] == "pending", t
    assert t[0]["ai_id"] == "", t
    assert int(t[0]["attempt"]) == int(before[0]["attempt"]), "attempt 不应变"
    evs = _rows("select type from mem.collab_event where user_id=%s and task_id=%s "
                "and type in ('reclaim','timeout') order by ts desc limit 2",
                (UID, tid))
    assert any(e["type"] == "reclaim" for e in evs), evs
    # 恢复一个在线候选后再回收 → 应自动改派给在线渠道（直接调 _fail_task reclaim 路径）
    _exec("update mem.ai_roster set last_seen_at=now() where user_id=%s and id=%s",
          (UID, AI_ONLINE))
    t_before = _rows("select * from mem.collab_task where user_id=%s and id=%s",
                     (UID, tid))
    r = _fail_task(t_before[0], "timeout", "心跳超时", UID, reclaim=True)
    assert r.get("state") == "dispatched" and r.get("ai_id") == AI_ONLINE, r
    t2 = _rows("select state, ai_id from mem.collab_task where user_id=%s and id=%s",
               (UID, tid))
    assert t2[0]["state"] == "dispatched" and t2[0]["ai_id"] == AI_ONLINE, t2


def test_5_force_close_owner_only():
    """④：force_close 仅 owner；非 owner（任务存在的用户）拒绝；owner force 置 done + force_close。"""
    tid = _mk_task("强制收口测试")
    # 构造执行方失联卡：dispatched 状态（owner 未认领的卡）
    from app.task_board import _exec
    _exec("update mem.collab_task set state='dispatched', ai_id=%s where user_id=%s and id=%s",
          (AI_OFFLINE_NULL, UID, tid))
    # 非 owner force → 拒绝（任务存在但 uid 不是 owner）
    with pytest.raises(ValueError, match="not_owner"):
        finish(tid, ok=True, anchor="tests/test_dispatch_fix.py:1",
               user_id=UID, force=True)
    # owner 视角：任务须挂在 owner 名下——造一张 owner 的失联卡再 force
    owner_tid = task_create("qa-dispatchfix owner 强制收口探针", kind="task",
                            requirement="探针", user_id="owner")["id"]
    _exec("update mem.collab_task set state='dispatched', ai_id='qa-probe-offline' "
          "where user_id='owner' and id=%s", (owner_tid,))
    r = finish(owner_tid, ok=True, anchor="tests/test_dispatch_fix.py:1",
               msg="执行方失联但工作已完成", user_id="owner", force=True)
    assert r["ok"] is True and r.get("forced") is True, r
    t = _rows("select state from mem.collab_task where user_id='owner' and id=%s",
              (owner_tid,))
    assert t[0]["state"] == "done", t
    evs = _rows("select event from mem.task_run_log where user_id='owner' and task_id=%s "
                "and event='force_close'", (owner_tid,))
    assert evs, "owner force 收口应写 force_close run_log"
    ev2 = _rows("select type from mem.collab_event where user_id='owner' and task_id=%s "
                "and type='force_close'", (owner_tid,))
    assert ev2, "owner force 收口应写 force_close 事件"
    # 探针卡自清（owner 命名空间只删这一张探针卡）
    _exec("delete from mem.collab_task where user_id='owner' and id=%s", (owner_tid,))
    _exec("delete from mem.task_run_log where user_id='owner' and task_id=%s", (owner_tid,))
    _exec("delete from mem.collab_event where user_id='owner' and task_id=%s", (owner_tid,))
