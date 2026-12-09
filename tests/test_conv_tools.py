"""会话采集/摘要工具的解析层契约测试（不碰 PG、不调模型）。

覆盖用户 2026-12-09 拍板的口径：
- 妙手本地 SQLite 是唯一真源，采集器只读；
- 只入 user + assistant **自己的**可见文本，绝不把 extra.lastMessage 的
  工具输出/用户提示词当成助手正文；
- omni_id 用原生 seq，重跑幂等。
"""
from __future__ import annotations

import json
import sqlite3

import pytest

from app.session_sources import CATPAW_BAND, message_id, scan_catpaw


def _mk_db(path, convs, sessions, messages) -> str:
    """建一个最小可用的妙手库。messages: (cid, seq, role, payload_obj, ms)。"""
    con = sqlite3.connect(str(path))
    con.executescript(
        """
        create table sessions(conversation_id text, title text, status text,
            timestamp integer, updated_at integer, archived_at integer, extra text);
        create table conversations(conversation_id text, project_id text, runtime text,
            parent_conversation_id text, first_message_time integer,
            last_message_time integer, round_infos text);
        create table ui_sdk_messages(conversation_id text, seq integer,
            message_id text, role text, payload text, created_at_ms integer);
        """
    )
    con.executemany("insert into sessions values (?,?,?,?,?,?,?)", sessions)
    con.executemany("insert into conversations values (?,?,?,?,?,?,?)", convs)
    con.executemany("insert into ui_sdk_messages values (?,?,?,?,?,?)",
                    [(c, s, f"m{s}", r, json.dumps(p, ensure_ascii=False), ms)
                     for c, s, r, p, ms in messages])
    con.commit()
    con.close()
    return str(path)


def _user(text, ms=1000, created="2026-12-08T01:00:00Z"):
    return {"id": "u", "role": "user", "content": text,
            "meta": {"createdAt": created}, "_note": None}


def _asst(text=None, tool_last=True, ms=2000, created="2026-12-08T01:01:00Z"):
    payload = {"id": "a", "role": "assistant",
               "modelDisplayName": "LongCat-2.5",
               "content": text,
               "extra": {"lastMessage": {
                   "type": "tool" if tool_last else "user",
                   "content": [{"type": "text", "text": "LAST-MESSAGE-TEXT"}]}},
               "meta": {"createdAt": created}}
    return payload


def test_scan_catpaw_only_user_and_own_assistant_text(tmp_path):
    db = _mk_db(
        tmp_path / "catpaw-memory-x.db",
        convs=[("conv-1", "", "ui_sdk", "", 1000, 2000, "")],
        sessions=[("conv-1", "原标题", "idle", 1000, 2000, None,
                   json.dumps({"projectPath": "W:/proj"}))],
        messages=[
            ("conv-1", 1, "user", _user("帮我看下连接器"), 1000),
            # 工具调用轮：自己 content 为空，lastMessage 是工具输出 —— 不能入库
            ("conv-1", 2, "assistant", _asst(None), 1500),
            ("conv-1", 3, "assistant", _asst("修好了，是无状态没开"), 2000),
            ("conv-1", 4, "tool", {"role": "toolResult", "content": "x"}, 2100),
        ],
    )
    out = scan_catpaw(db)
    assert len(out) == 1
    conv = out[0]
    assert conv["source"] == "catpaw"
    assert conv["id"] == "catpaw:conv-1"
    roles = [m["role"] for m in conv["messages"]]
    assert roles == ["user", "assistant"]
    texts = [m["text"] for m in conv["messages"]]
    assert texts == ["帮我看下连接器", "修好了，是无状态没开"]
    assert all("LAST-MESSAGE-TEXT" not in t for t in texts), "不得借 lastMessage 当助手正文"
    # seq 沿用原生序号（1 和 3），重跑稳定 → omni_id 稳定
    assert [m["seq"] for m in conv["messages"]] == [1, 3]
    assert conv["title"] == "原标题"
    assert conv["model"] == "LongCat-2.5"


def test_scan_catpaw_snapshot_survives_rebuild(tmp_path):
    """同一个库连续扫两次结果一致（快照读，不受宿主并发写影响）。"""
    db = _mk_db(
        tmp_path / "catpaw-memory-y.db",
        convs=[("c", "", "ui_sdk", "", 0, 0, "")],
        sessions=[],
        messages=[("c", 1, "user", _user("hello"), 1000),
                  ("c", 2, "assistant", _asst("hi"), 2000)],
    )
    a, b = scan_catpaw(db), scan_catpaw(db)
    assert [(m["role"], m["text"], m["seq"]) for m in a[0]["messages"]] == \
           [(m["role"], m["text"], m["seq"]) for m in b[0]["messages"]]


def test_message_id_stable_in_catpaw_band():
    a = message_id(CATPAW_BAND, "catpaw", "conv-1", 3, "assistant")
    b = message_id(CATPAW_BAND, "catpaw", "conv-1", 3, "assistant")
    assert a == b
    assert a >= CATPAW_BAND
    # message_id = band + sha256(...)[:15] 位十六进制（最多 60 bit）
    assert a < CATPAW_BAND + 2 ** 60


def test_scan_catpaw_missing_db_returns_empty(tmp_path):
    assert scan_catpaw(tmp_path / "nope.db") == []
