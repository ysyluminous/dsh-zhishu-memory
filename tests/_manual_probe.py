"""线上验收：/growth/add 是否能收标准字段直接落库（不需要模型端点）。

临时建一把测试 Key，跑完把 Key、测试用户和账本行全部删掉。
运行：python memory-mcp/tests/_manual_probe.py
"""

from __future__ import annotations

import hashlib
import json
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402

from app.config import MEM_DSN, ZHISHU_DSN  # noqa: E402

BASE = "https://mem.mingzhang.cc"
USER = "qa-manual-probe-20261114"
NAME = "manual-probe"
checks: list[str] = []


def ok(name: str, cond: bool, detail: str = "") -> None:
    assert cond, f"FAIL {name} {detail}"
    checks.append(name)


def post(path: str, body: dict, key: str) -> tuple[int, dict]:
    req = urllib.request.Request(
        f"{BASE}{path}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-api-key": key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8") or "{}")


def get_day(day: str, key: str) -> dict:
    url = f"{BASE}/growth/day?{urllib.parse.urlencode({'date': day})}"
    req = urllib.request.Request(url, headers={"x-api-key": key})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def rows(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("select count(*) from growth.time_entry where user_id = %s", (USER,))
        return cur.fetchone()[0]


def main() -> None:
    key = "zm_" + secrets.token_urlsafe(24)
    digest = hashlib.sha256(key.encode()).hexdigest()
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute("insert into mem.app_user (id,name) values (%s,%s) "
                        "on conflict (id) do nothing", (USER, USER))
            cur.execute("insert into mem.api_key (key_hash,user_id,name) values (%s,%s,%s)",
                        (digest, USER, NAME))
        c.commit()

    try:
        status, draft = post("/growth/add", {
            "kind": "purchase", "title": "客户那顿饭", "amount": 260,
            "capital": "relation", "start": "2026-11-14T18:30:00+08:00",
        }, key)
        ok("草稿 200", status == 200 and draft.get("mode") == "draft", str(draft))
        ok("草稿金额/资本", draft["draft"]["amount"] == 260.0
           and draft["draft"]["capital"] == "relation", str(draft.get("draft")))

        status, saved = post("/growth/add", {
            "kind": "purchase", "title": "客户那顿饭", "amount": 260,
            "capital": "relation", "start": "2026-11-14T18:30:00+08:00",
            "confirm": True,
        }, key)
        ok("确认落库", status == 200 and saved.get("mode") == "saved", str(saved))
        ok("落库内容", saved["entry"]["amount"] == 260.0
           and saved["entry"]["source"] == "ai", str(saved.get("entry")))

        status, again = post("/growth/add", {
            "kind": "purchase", "title": "客户那顿饭", "amount": 260,
            "capital": "relation", "start": "2026-11-14T18:30:00+08:00",
            "confirm": True,
        }, key)
        ok("重复确认去重", again.get("deduped") is True, str(again))

        day = get_day("2026-11-14", key)
        ok("按日读回", day["count"] == 1, str(day))

        status, bad = post("/growth/add", {"kind": "oops", "title": "x"}, key)
        ok("非法 kind 被拒", status == 400 and bad.get("ok") is False, f"{status} {bad}")

        status, no_key = post("/growth/add", {"kind": "task", "title": "x"}, "")
        ok("无 Key 401", status == 401, str(status))
    finally:
        with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
            with c.cursor() as cur:
                cur.execute("delete from mem.api_key where key_hash = %s", (digest,))
            c.commit()
        with psycopg.connect(ZHISHU_DSN, connect_timeout=8) as c:
            with c.cursor() as cur:
                cur.execute("delete from growth.time_entry where user_id = %s", (USER,))
                cur.execute("delete from growth.ledger_identity where login_id = %s", (USER,))
            c.commit()
        with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
            with c.cursor() as cur:
                cur.execute("delete from mem.app_user where id = %s", (USER,))
            c.commit()
        with psycopg.connect(ZHISHU_DSN, connect_timeout=8) as c:
            ok("清理干净", rows(c) == 0)

    print(f"PASS {len(checks)} 项 · /growth/add 线上链路")


if __name__ == "__main__":
    main()
