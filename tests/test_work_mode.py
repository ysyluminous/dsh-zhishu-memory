"""work_mode 单测（t-20261207-63bca4）：自由模式/决策模式单一真源 + ask 分支。

运行：
    cd D:\\code\\dsh-zhishu-memory
    $env:MEM_DSN="postgresql://postgres:<pwd>@127.0.0.1:41023/mem?sslmode=disable"
    python -m pytest tests/test_work_mode.py -q

覆盖（acceptance 对应）：
1) get 默认值：无行 → decision
2) set free → get 一致，changed_by/changed_at 落库（mock + 真库各一组）
3) 非法 state 直接报错，不写库
4) until 过期 → 读路径自动回落 decision 并注明
5) free 下 ask 返回 blocking=false + notify=pending；decision 下保持阻塞
6) 每次 set 都写 collab_event(type='note') 留痕
真库用例会先快照 mem.item_state 里 work_mode 行，跑完原样还原（不留测试残留）；
连不上库直接 skip，不把单测卡死。
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import work_mode as wm  # noqa: E402


# ── mock 库（只模拟 work_mode 用到的几条 SQL，不碰真库）────────────────────
class FakeDB:
    def __init__(self, row: dict | None = None):
        self.row = row
        self.execs: list[tuple[str, tuple]] = []
        self.ones: list[tuple[str, tuple]] = []

    def one(self, sql: str, params: tuple = ()):
        self.ones.append((sql, params))
        low = " ".join(sql.lower().split())
        if "update mem.item_state" in low:
            old = (self.row or {}).get("state", "")
            self.row = {**(self.row or {}), "state": params[0], "reason": params[1],
                        "changed_by": "auto:until", "until_at": None,
                        "changed_at": datetime.now(timezone.utc)}
            return {**self.row, "expired": True, "expired_from": old}
        if low.startswith("select state from mem.item_state"):
            return {"state": (self.row or {})["state"]} if self.row else None
        if "from mem.item_state" in low:
            if not self.row:
                return None
            until = self.row.get("until_at")
            expired = bool(until and until <= datetime.now(timezone.utc))
            return {**self.row, "expired": expired}
        return None

    def exec(self, sql: str, params: tuple = ()):
        self.execs.append((sql, params))
        low = " ".join(sql.lower().split())
        if low.startswith("insert into mem.item_state"):
            _, _, state, reason, by, until = params
            self.row = {"state": state, "reason": reason, "changed_by": by,
                        "changed_at": datetime.now(timezone.utc), "until_at": until}
        return 1


def _install(monkeypatch, db: FakeDB) -> FakeDB:
    monkeypatch.setattr(wm, "ensure_schema", lambda: True)
    monkeypatch.setattr(wm, "_one", db.one)
    monkeypatch.setattr(wm, "_exec", db.exec)
    return db


def _row(state="free", reason="夜间无人值守", by="opencode",
         until=None, changed_at=None) -> dict:
    return {"state": state, "reason": reason, "changed_by": by,
            "changed_at": changed_at or datetime.now(timezone.utc),
            "until_at": until}


# ── 纯逻辑 ────────────────────────────────────────────────────────────────
def test_validate_state_only_free_or_decision():
    assert wm.validate_state("free") == ("free", "")
    assert wm.validate_state(" DECISION ") == ("decision", "")
    for bad in ("", None, "auto", "自由"):
        state, err = wm.validate_state(bad)
        assert state == "" and "free/decision" in err


def test_parse_until_variants():
    dt, err = wm.parse_until("")
    assert dt is None and err == ""
    dt, err = wm.parse_until("2026-12-08T08:00:00+08:00")
    assert err == "" and dt.utcoffset() == timedelta(hours=8) and dt.hour == 8
    dt, err = wm.parse_until("2026-12-08")
    assert err == "" and (dt.hour, dt.minute) == (23, 59)      # 纯日期=当日 23:59
    dt, err = wm.parse_until("2026-12-08T08:00")               # 无时区按 +08:00
    assert err == "" and dt.utcoffset() == timedelta(hours=8)
    dt, err = wm.parse_until("明早八点")
    assert dt is None and "until 不是合法时间" in err


def test_shape_default_is_decision():
    out = wm.shape(None)
    assert out["mode"] == "decision" and out["default"] is True and out["expired"] is False


def test_shape_row_keeps_local_and_iso():
    out = wm.shape(_row(until=datetime(2026, 12, 8, 0, 0, tzinfo=timezone.utc)))
    assert out["mode"] == "free"
    assert out["until"] == "2026-12-08 08:00"        # 本地墙钟
    assert out["until_iso"].startswith("2026-12-08T00:00:00")
    assert out["source"] == "mem.item_state:work_mode/owner"


# ── get 默认 / set→get 往返 / 非法入参 / 过期回落（mock 库）────────────────
def test_get_default_when_no_row(monkeypatch):
    _install(monkeypatch, FakeDB(None))
    out = wm.get_mode()
    assert out["ok"] is True and out["mode"] == "decision" and out["default"] is True


def test_set_free_then_get_roundtrip(monkeypatch):
    db = _install(monkeypatch, FakeDB(None))
    res = wm.set_mode("free", "夜间无人值守", "2026-12-08T08:00:00+08:00", by="opencode")
    assert res["ok"] is True and res["mode"] == "free" and res["changed"] is True
    assert res["changed_by"] == "opencode" and res["changed_at"]
    assert res["until"] == "2026-12-08 08:00"
    # 真源行已落库（subject_type/subject_id 固定）
    ins = [p for s, p in db.execs if s.strip().lower().startswith("insert into mem.item_state")]
    assert ins and ins[0][0] == "work_mode" and ins[0][1] == "owner" and ins[0][2] == "free"
    # 留痕：collab_event note 一条
    events = [p for s, p in db.execs if "collab_event" in s]
    assert events and '"to": "free"' in events[0][2]
    # 再读一致
    again = wm.get_mode()
    assert again["mode"] == "free" and again["reason"] == "夜间无人值守"


def test_set_rejects_bad_state_without_writing(monkeypatch):
    db = _install(monkeypatch, FakeDB(None))
    res = wm.set_mode("auto")
    assert res["ok"] is False and "free/decision" in res["error"]
    assert db.execs == []          # 一条 SQL 都没发


def test_set_rejects_bad_until_without_writing(monkeypatch):
    db = _install(monkeypatch, FakeDB(None))
    res = wm.set_mode("free", until="明早")
    assert res["ok"] is False and "until 不是合法时间" in res["error"]
    assert db.execs == []


def test_expired_until_falls_back_to_decision(monkeypatch):
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    _install(monkeypatch, FakeDB(_row(until=past)))
    out = wm.get_mode()
    assert out["mode"] == "decision" and out["expired"] is True
    assert out["expired_from"] == "free"
    assert "自动回落" in out["reason"]


# ── ask 分支（mock 库）────────────────────────────────────────────────────
def _ask_res(ok=True) -> dict:
    res = {"ok": True, "row": {"id": 9, "ask_key": "ask-test"}, "ask_key": "ask-test",
           "card": {"ok": True}}
    if not ok:
        res = {"ok": False, "error": "ask_key 已存在"}
    return res


def test_free_mode_ask_not_blocking(monkeypatch):
    db = _install(monkeypatch, FakeDB(_row(state="free")))
    res = wm.annotate_ask(_ask_res())
    assert res["mode"] == "free"
    assert res["blocking"] is False and res["notify"] == "pending"
    # 既有字段原样保留（不改名、不改值）
    assert res["ask_key"] == "ask-test" and res["row"]["id"] == 9 and res["card"]["ok"] is True
    # 待通知已落 mem.ask.result.notify（M3 扫这条推送）
    assert any("mem.ask" in s and "notify" in s for s, _ in db.execs)
    assert res["notify_persisted"] is True


def test_decision_mode_ask_keeps_blocking(monkeypatch):
    _install(monkeypatch, FakeDB(_row(state="decision")))
    res = wm.annotate_ask(_ask_res())
    assert res["mode"] == "decision" and res["blocking"] is True and res["notify"] == "none"


def test_failed_ask_gets_mode_but_no_blocking(monkeypatch):
    _install(monkeypatch, FakeDB(_row(state="free")))
    res = wm.annotate_ask(_ask_res(ok=False))
    assert res["mode"] == "free" and "blocking" not in res
    assert res["error"] == "ask_key 已存在"


def test_create_ask_wires_mode_branch(monkeypatch):
    """接线测试：真实 create_ask 走完，返回体必须带 mode/blocking（不改既有字段）。"""
    from app import asks as ak

    row = {"id": 7, "title": "接线用例", "priority": 15,
           "status": "pending", "due_at": None}
    monkeypatch.setattr(ak, "_one", lambda sql, params=(): row if "insert into mem.ask" in sql else None)
    monkeypatch.setattr(ak, "_exec", lambda sql, params=(): 1)
    monkeypatch.setattr(ak, "_due_at", lambda m: (datetime.now(timezone.utc), False, ""))
    monkeypatch.setattr(ak, "create_card", lambda *a, **k: {"ok": False, "error": "skip"})
    monkeypatch.setattr(wm, "get_mode", lambda: {"mode": "free", "reason": "夜间无人值守"})
    monkeypatch.setattr(wm, "_exec", lambda sql, params=(): 1)   # 拦 notify 落库，不碰真库

    res = ak.create_ask("owner", {
        "title": "接线用例", "body": "验证 create_ask 的返回体带模式分支",
        "options": '[{"key":"A","label":"方案A","pros":"快","cons":"贵"},'
                   '{"key":"B","label":"方案B","pros":"省","cons":"慢"}]',
        "recommend": "推荐 A", "with_card": False,
    }, "test")

    assert res["ok"] is True
    assert res["mode"] == "free" and res["blocking"] is False and res["notify"] == "pending"
    # 既有字段原样
    assert res["ask_key"].startswith("ask-") and res["row"]["id"] == 7
    assert set(["ok", "row", "ask_key", "card"]) <= set(res)


# ── 真库用例（有 MEM_DSN 且连得上才跑；跑完整行还原）──────────────────────
@pytest.fixture
def pg():
    psycopg = pytest.importorskip("psycopg")
    from app.config import MEM_DSN

    try:
        conn = psycopg.connect(MEM_DSN, connect_timeout=5)
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"pg 不可达，跳过真库用例：{exc}")
    yield conn
    conn.close()


def _snapshot(conn) -> dict:
    cur = conn.execute(
        """select state, reason, changed_by, changed_at, until_at
             from mem.item_state where subject_type = 'work_mode' and subject_id = 'owner'""")
    row = cur.fetchone()
    before = None if not row else {
        "state": row[0], "reason": row[1], "changed_by": row[2],
        "changed_at": row[3], "until_at": row[4],
    }
    ev = conn.execute("select coalesce(max(id), 0) from mem.collab_event").fetchone()
    return {"row": before, "max_event_id": ev[0]}


def _restore(conn, snap: dict) -> None:
    before = snap["row"]
    with conn.cursor() as cur:
        if before is None:
            cur.execute("""delete from mem.item_state
                            where subject_type = 'work_mode' and subject_id = 'owner'""")
        else:
            cur.execute(
                """insert into mem.item_state
                       (subject_type, subject_id, state, reason, changed_by, changed_at, until_at)
                   values ('work_mode', 'owner', %s, %s, %s, %s, %s)
                   on conflict (subject_type, subject_id) do update
                      set state = excluded.state, reason = excluded.reason,
                          changed_by = excluded.changed_by, changed_at = excluded.changed_at,
                          until_at = excluded.until_at""",
                (before["state"], before["reason"], before["changed_by"],
                 before["changed_at"], before["until_at"]))
        # 只删本用例新写的事件（按快照水位），不碰真实留痕
        cur.execute("delete from mem.collab_event where id > %s and task_id = 'work_mode'",
                    (snap["max_event_id"],))
    conn.commit()


def test_db_until_column_ready(pg):
    assert wm.ensure_schema() is True
    row = pg.execute("""select 1 from information_schema.columns
                         where table_schema = 'mem' and table_name = 'item_state'
                           and column_name = 'until_at'""").fetchone()
    assert row, "until_at 列缺失：先跑 migrations/2026-12-07-work-mode.sql"


def test_db_set_free_roundtrip_and_restore(pg):
    from app.config import MEM_DSN
    import psycopg

    snap = _snapshot(pg)
    try:
        res = wm.set_mode("free", "自测：free 往返（t-20261207-63bca4）",
                          (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat(),
                          by="test:opencode")
        assert res["ok"] is True and res["mode"] == "free"
        assert res["changed_by"] == "test:opencode" and res["changed_at"]
        with psycopg.connect(MEM_DSN) as c:
            row = c.execute(
                """select state, reason, changed_by, changed_at, until_at
                     from mem.item_state
                    where subject_type = 'work_mode' and subject_id = 'owner'""").fetchone()
            assert row and row[0] == "free" and row[2] == "test:opencode"
            assert row[3] is not None and row[4] is not None
            ev = c.execute(
                """select payload from mem.collab_event
                    where task_id = 'work_mode' order by id desc limit 1""").fetchone()
            assert ev and ev[0].get("action") == "set" and ev[0].get("to") == "free"
        again = wm.get_mode()
        assert again["mode"] == "free" and "自测：free 往返" in again["reason"]
    finally:
        _restore(pg, snap)


def test_db_expired_until_falls_back(pg):
    snap = _snapshot(pg)
    try:
        # set 自身返回 get 结果：until 已过期 → 当场回落 decision 并注明
        res = wm.set_mode("free", "自测：until 过期回落", "2000-01-01", by="test:opencode")
        assert res["ok"] is True and res["mode"] == "decision"
        assert res["expired"] is True and res["expired_from"] == "free"
        assert "自动回落" in res["reason"]
        # 回落只发生一次：再读不再标 expired，且 until 已清空
        out = wm.get_mode()
        assert out["mode"] == "decision" and out["expired"] is False and out["until"] == ""
    finally:
        _restore(pg, snap)


def test_db_free_mode_ask_not_blocking(pg):
    snap = _snapshot(pg)
    try:
        wm.set_mode("free", "自测：free 下 ask 不阻塞", by="test:opencode")
        res = wm.annotate_ask({"ok": True, "row": {"id": 12345}, "ask_key": "ask-selftest"})
        assert res["mode"] == "free" and res["blocking"] is False and res["notify"] == "pending"
        wm.set_mode("decision", "自测：切回决策模式", by="test:opencode")
        res2 = wm.annotate_ask({"ok": True, "row": {"id": 12345}, "ask_key": "ask-selftest"})
        assert res2["mode"] == "decision" and res2["blocking"] is True
    finally:
        _restore(pg, snap)


# pytest 在 tests/ 下收集时，rootdir 不一定在 sys.path；上面已手动插 ROOT。
