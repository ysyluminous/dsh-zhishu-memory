"""L6 连接池（2026-12-09 P0-C t-20261209-69e2e9）。

断言：并发 20 次 `with _conn(...)` 不泄漏、并发被 max_size=8 封顶（借出/归还成对）；
psycopg_pool 缺失时回退直连（旧行为）。

宿主机没装 psycopg_pool → monkeypatch 假连接池（任务卡允许）；镜像内走真池。
运行：python -m pytest tests/test_conn_pool.py -q
"""

from __future__ import annotations

import contextlib
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg

from app import service  # noqa: E402


class _FakeCursor:
    def __init__(self, conn: "_FakeConn") -> None:
        self.conn = conn

    def execute(self, sql: str, params=None) -> None:
        self.conn.executed += 1

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FakeConn:
    def __init__(self, pool: "_FakePool") -> None:
        self.pool = pool
        self.executed = 0

    def cursor(self):
        return _FakeCursor(self)


class _FakePool:
    """假连接池：证明借出/归还成对、并发被 max_size 封顶（不是 20 条真连接）。"""

    def __init__(self, max_size: int) -> None:
        self.max_size = max_size
        self.in_use = 0
        self.checkouts = 0
        self.max_seen = 0

    @contextlib.contextmanager
    def connection(self):
        while self.in_use >= self.max_size:      # 池满就等（模拟池等待语义）
            time.sleep(0.001)
        self.in_use += 1
        self.checkouts += 1
        self.max_seen = max(self.max_seen, self.in_use)
        try:
            yield _FakeConn(self)
        finally:
            self.in_use -= 1                     # 归还：不泄漏


def test_concurrent_20_no_leak(monkeypatch):
    pool = _FakePool(max_size=service._POOL_MAX_SIZE)
    monkeypatch.setattr(service, "_build_pool", lambda dsn: pool)
    monkeypatch.setattr(service, "_POOLS", {})

    errors: list[Exception] = []

    def worker(i: int) -> None:
        try:
            with service._conn("postgresql://fake/db") as c:
                with c.cursor() as cur:
                    cur.execute("select 1", (i,))
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors, errors
    assert pool.checkouts == 20, "20 次 with 各借出一次"
    assert pool.max_seen <= service._POOL_MAX_SIZE, \
        f"并发被 max_size={service._POOL_MAX_SIZE} 封顶，实际峰值 {pool.max_seen}"
    assert pool.in_use == 0, "全部归还，无泄漏"


def test_fallback_direct_connect_when_pool_unavailable(monkeypatch):
    """psycopg_pool 缺失（_build_pool 返回 None）→ 回退 psycopg.connect 直连。"""
    monkeypatch.setattr(service, "_build_pool", lambda dsn: None)
    monkeypatch.setattr(service, "_POOLS", {})

    class _DirectConn:
        executed = 0

        def cursor(self):
            return _FakeCursor(self)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_connect(dsn, connect_timeout=None):
        assert connect_timeout == 3
        return _DirectConn()

    monkeypatch.setattr(psycopg, "connect", fake_connect)
    with service._conn("postgresql://fake/db") as c:
        with c.cursor() as cur:
            cur.execute("select 1")
