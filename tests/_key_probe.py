"""线上验收：部署后的 /growth/parse 与 /growth/log 是否带 confidence / needs_review。

临时建一把测试 Key（mem 库 api_key），跑完把 Key、测试用户和测试账本行全部删掉。
运行：python memory-mcp/tests/_key_probe.py
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402

from app.config import MEM_DSN  # noqa: E402

BASE = "https://mem.mingzhang.cc"
USER = "qa-probe-20261114"
NAME = "nightly-probe"

# 任务书口径：连接串取 .env 的 MEM_DSN（同一实例），库名换成 zhishu。
ZHISHU_DSN = re.sub(r"/mem(\?|$)", r"/zhishu\1", MEM_DSN)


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


def make_key() -> str:
    key = "zm_" + secrets.token_urlsafe(24)
    digest = hashlib.sha256(key.encode()).hexdigest()
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute(
                "insert into mem.app_user (id,name) values (%s,%s) on conflict (id) do nothing",
                (USER, USER),
            )
            cur.execute(
                "insert into mem.api_key (key_hash,user_id,name) values (%s,%s,%s)",
                (digest, USER, NAME),
            )
        c.commit()
    return key


def cleanup(key_digest: str) -> tuple[int, int]:
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute("delete from mem.api_key where key_hash = %s", (key_digest,))
            keys = cur.rowcount
            cur.execute("delete from mem.app_user where id = %s", (USER,))
            users = cur.rowcount
        c.commit()
    with psycopg.connect(ZHISHU_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute("delete from growth.time_entry where user_id = %s", (USER,))
            cur.execute("delete from growth.ledger_identity where login_id = %s or ledger_user_id = %s",
                        (USER, USER))
        c.commit()
    return keys, users


def main() -> None:
    # 先清掉之前诊断脚本误留的行（它们的清理连到了本机旧库）
    with psycopg.connect(ZHISHU_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute("delete from growth.time_entry where user_id in (%s,%s)",
                        ("qa-diag-20261114", "qa-diag2-20261114"))
            stray = cur.rowcount
            cur.execute("select count(*) from growth.time_entry")
            total = cur.fetchone()[0]
        c.commit()
    if stray or total:
        print(f"pre-clean: 清掉诊断遗留 {stray} 行，全表现有 {total} 行")
    key = make_key()
    digest = hashlib.sha256(key.encode()).hexdigest()
    try:
        # 1) 无 Key 401（回归）
        req = urllib.request.Request(
            f"{BASE}/growth/parse", data=b'{"text":"x"}',
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            urllib.request.urlopen(req, timeout=15)
            raise AssertionError("无 Key 不该 200")
        except urllib.error.HTTPError as e:
            assert e.code == 401, e.code
        print("PASS  无 Key 访问 /growth/parse → 401")

        # 2) 线上高置信度：parser=rule, confidence=high
        code, r = post("/growth/parse", {"text": "今天上午9点到10点写方案"}, key)
        assert code == 200 and r["parser"] == "rule", (code, r)
        assert r["confidence"] == "high" and r["review"] == [], r
        print("PASS  线上高置信度：confidence=high、review 为空")

        # 3) 线上低置信度：confidence=low + 原因（线上没配模型端点，所以还是 rule）
        code, r = post("/growth/parse", {"text": "打车 35 块"}, key)
        assert code == 200 and r["parser"] == "rule", (code, r)
        assert r["confidence"] == "low" and r["review"], r
        assert "没认出时间" in r["review"][0], r
        assert "低置信度" in r["message"], r
        print(f"PASS  线上低置信度：confidence=low、review[0]={r['review'][0]}")

        # 4) 草稿：needs_review=true，且不落库
        code, d = post("/growth/log", {"text": "打车 35 块", "confirm": False}, key)
        assert code == 200 and d["mode"] == "draft", (code, d)
        assert d["needs_review"] is True and d["confidence"] == "low", d
        assert d["draft"]["confidence"] == "low", d
        print("PASS  线上草稿：needs_review=true、draft.confidence=low")

        # 5) 确认落库：source=ai、金额 35，DB 能查到
        code, s = post("/growth/log", {"text": "打车 35 块", "confirm": True}, key)
        assert code == 200 and s["mode"] == "saved", (code, s)
        with psycopg.connect(ZHISHU_DSN, connect_timeout=8) as c:
            with c.cursor() as cur:
                cur.execute(
                    "select kind, amount::float8, source from growth.time_entry where user_id = %s",
                    (USER,))
                rows = cur.fetchall()
        assert rows == [("purchase", 35.0, "ai")], rows
        print(f"PASS  线上确认落库：{rows[0]}")

        # 6) 同一句再确认：10 分钟内去重
        code, s2 = post("/growth/log", {"text": "打车 35 块", "confirm": True}, key)
        assert code == 200 and s2.get("deduped") is True, (code, s2)
        print("PASS  线上重复确认：deduped=true")
    finally:
        keys, users = cleanup(digest)
        print(f"cleanup: api_key {keys} 行、app_user {users} 行、growth 测试账本行已清")


if __name__ == "__main__":
    main()
