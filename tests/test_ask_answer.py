"""请示拍板三条路径回归（t-20261202-404336）。

覆盖：① 仅批注（不拍板）② 选项+批注 ③ 换 option；
并钉住两个曾真实阻断的口径：options 字符串数组不再崩、空 options 有保底 keys。

连真实库（与其它用例同），用唯一标题建临时 ask，结束即清理。
运行：python -m pytest tests/test_ask_answer.py -q
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pytest

from app import asks  # noqa: E402

TAG = "【回归用例·可删】ask-answer-404336"


def _mk(options):
    r = asks.create_ask("owner", {"title": f"{TAG}-{id(options)}", "body": "b",
                                  "options": options, "recommend": "A", "priority": 2}, "pytest")
    assert r.get("ok"), r.get("error")
    return r["row"]["ask_key"], r


def _cleanup():
    keys = asks._rows("select id, card_id from mem.ask where user_id='owner' and title like %s",
                      (f"{TAG}%",))
    if not keys:
        return
    ids = [k["id"] for k in keys]
    asks._exec("delete from mem.task_event where card_id = any(%s)", (ids,))
    asks._exec("delete from mem.task_board where id = any(%s)", (ids,))
    asks._exec("delete from mem.ask where id = any(%s)", (ids,))


def test_note_only_object_options():
    k, _ = _mk([{"key": "A", "label": "甲", "pros": "p", "cons": "c"},
                                     {"key": "B", "label": "乙", "pros": "p", "cons": "c"}])
    try:
        r = asks.answer_ask("owner", k, "", "仅批注", "pytest")
        assert r["ok"] and r.get("note_only") is True
        row = r["row"]
        assert row["status"] == "pending" and not row["answer_key"]
        assert "仅批注" in (row.get("result") or {}).get("notes", [{}])[0].get("note", "")
    finally:
        _cleanup()


def test_option_with_note():
    k, _ = _mk([{"key": "A", "label": "甲", "pros": "p", "cons": "c"},
                                     {"key": "B", "label": "乙", "pros": "p", "cons": "c"}])
    try:
        r = asks.answer_ask("owner", k, "A", "选A+批注", "pytest")
        assert r["ok"] and r["row"]["status"] == "answered"
        assert r["row"]["answer_key"] == "A" and r["row"]["answer_note"] == "选A+批注"
    finally:
        _cleanup()


def test_reanswer_change_option():
    k, _ = _mk([{"key": "A", "label": "甲", "pros": "p", "cons": "c"},
                                     {"key": "B", "label": "乙", "pros": "p", "cons": "c"}])
    try:
        assert asks.answer_ask("owner", k, "A", "先A", "pytest")["ok"]
        r = asks.answer_ask("owner", k, "B", "改B", "pytest")
        assert r["ok"] and r.get("reanswer") is True
        assert r["row"]["answer_key"] == "B" and r["row"]["answer_note"] == "改B"
        # 完全相同重复提交仍拒（防抖）
        again = asks.answer_ask("owner", k, "B", "改B", "pytest")
        assert not again["ok"] and "不重复拍板" in again["error"]
    finally:
        _cleanup()


def test_string_array_options_no_crash():
    """字符串数组 options：过去 o.get('key') 直接 AttributeError → 500。

    这种形态过不了 create_ask 的五段式校验（早期/AI 直建才有），故直接落库构造。
    """
    asks._exec(
        """insert into mem.ask (user_id, ask_key, title, body, options, recommend, priority, status)
           values ('owner', %s, %s, 'b', %s::jsonb, 'A', 2, 'pending')""",
        (f"ask-{TAG}-str", f"{TAG}-str", '["甲方案","乙方案"]'),
    )
    k = f"ask-{TAG}-str"
    try:
        r = asks.answer_ask("owner", k, "", "字符串数组仅批注", "pytest")
        assert r["ok"] and r.get("note_only") is True
        r2 = asks.answer_ask("owner", k, "A", "映射成A", "pytest")
        assert r2["ok"] and r2["row"]["answer_key"] == "A"
    finally:
        _cleanup()


def test_empty_options_fallback_keys():
    assert asks._keys_of({"options": []}) == ["A", "B"]
    assert asks._keys_of({}) == ["A", "B"]
    assert asks._keys_of({"options": ["甲", "乙"]}) == ["A", "B"]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
