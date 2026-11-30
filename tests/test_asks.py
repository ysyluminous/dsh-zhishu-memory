"""请示台账的纯逻辑自测：不连数据库，只验五段式校验、卡片正文、稳定键。

运行：python tests/test_asks.py   （Windows 控制台加 PYTHONIOENCODING=utf-8）

五段式（决策标题/描述/选项/选项优缺点/客观推荐）是用户定的强制交付格式，
一旦校验放松，AI 就能发「只有优点的选项」或「没有推荐的请示」，看板变成按钮墙；
所以这几条必须有用例钉住。
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import asks as ak  # noqa: E402
from app import work_window as ww  # noqa: E402

FAILS: list[str] = []


def ok(name: str, cond: bool) -> None:
    if not cond:
        FAILS.append(name)
        print(f"  [NO] {name}")
    else:
        print(f"  [OK] {name}")


GOOD = {
    "title": "init.sql 公开范围：只放 kernel 脱敏预设",
    "body": "init.sql 现在是结构 + 32 条 kernel 脱敏预设。个人规则要不要一起公开没有结论。影响：定下以后所有分发包的默认口径。",
    "options": [
        {"key": "A", "label": "只放 kernel 脱敏预设", "pros": "零个人外泄", "cons": "新用户看不到实际用法"},
        {"key": "B", "label": "追加个人规则提示词", "pros": "新用户上手快", "cons": "脱敏面扩大到个人工作流"},
    ],
    "recommend": "推荐 A：B 的边际收益小于脱敏复审成本。",
}


def check_clean() -> None:
    fields, err = ak.clean_ask(GOOD)
    ok("五段齐全通过", fields is not None and err == "")
    # 2026-11-29 卡81批注：10 分钟实测全部超时零答复，默认改 60 分钟；断言跟随常量不再写死
    ok("默认 60 分钟超时", fields and fields["due_minutes"] == ak._DEFAULT_DUE_MINUTES == 60)
    ok("默认上看板卡", fields and fields["with_card"] is True)
    ok("缺省 priority=中15", fields and fields["priority"] == 15)

    base = dict(GOOD)
    cases = [
        ({**base, "title": ""}, "title 必填"),
        ({**base, "body": ""}, "body 必填"),
        ({**base, "recommend": ""}, "recommend 必填"),
        ({**base, "options": []}, "至少 2 个"),
        ({**base, "options": "not json"}, "非法 JSON"),
        ({**base, "options": [{"label": "只有优点", "pros": "好"}, {"label": "乙", "pros": "快"}]}, "缺代价"),
        ({**base, "options": [{"key": "A", "label": "甲", "cons": "贵"}, {"key": "A", "label": "乙", "cons": "慢"}]}, "key 重复"),
        ({**base, "options": [{"key": "Z", "label": "甲", "cons": "贵"}, {"key": "B", "label": "乙", "cons": "慢"}]}, "key 越界"),
        ({**base, "priority": "很高"}, "priority 非法档位"),
    ]
    for body, want in cases:
        _, err = ak.clean_ask(body)
        ok(f"{want} 被拒（{err}）", bool(err))

    # 缺 label / 选项写「方案一」这类无信息量标签：label 空才拒，标签本身由人判
    _, err = ak.clean_ask({**base, "options": [{"key": "A", "cons": "贵"}, {"key": "B", "label": "", "cons": "慢"}]})
    ok("label 空被拒", bool(err))

    # 字符串形态（MCP 工具传的 JSON 字符串）要能收
    import json as _json
    fields, err = ak.clean_ask({**base, "options": _json.dumps(base["options"], ensure_ascii=False)})
    ok("options 传 JSON 字符串可收", fields is not None and len(fields["options"]) == 2)

    # 只给 label 的简写形态：自动按 A/B/C 排键
    fields, err = ak.clean_ask({**base, "options": [{"label": "甲", "cons": "贵"}, {"label": "乙", "cons": "慢"}]})
    ok("缺 key 自动补 A/B", fields is not None and [o["key"] for o in fields["options"]] == ["A", "B"])

    # 越界的 due_minutes / priority 夹到范围
    fields, _ = ak.clean_ask({**base, "due_minutes": 99999, "priority": -5})
    ok("due_minutes 夹到 1440", fields and fields["due_minutes"] == 1440)
    ok("priority 夹到 0", fields and fields["priority"] == 0)


def check_card_detail() -> None:
    fields, _ = ak.clean_ask(GOOD)
    detail = ak.card_detail_of(fields)
    for seg in ("【决策描述】", "【决策选项 · 优缺点】", "【客观推荐】", "A｜", "收益：", "代价：", "确认入库"):
        ok(f"卡片正文含 {seg}", seg in detail)
    ok("卡片正文不超看板上限 4000", len(detail) <= 4000)


def check_key() -> None:
    k1 = ak.ask_key_of(GOOD["title"])
    k2 = ak.ask_key_of(GOOD["title"])
    ok("同标题同键（重复发不产生两条台账）", k1 == k2 and k1.startswith("ask-"))
    ok("不同标题不同键", ak.ask_key_of("另一条请示") != k1)


def check_option_keys() -> None:
    ok("选项键上限 A~F", ak._OPTION_KEYS == ("A", "B", "C", "D", "E", "F"))
    ok("状态白名单齐全", ak.STATUS == ("pending", "answered", "deferred", "cancelled", "expired"))
    ok("看板 kind 含 ask", "ask" in __import__("app.task_board", fromlist=["KINDS"]).KINDS)


def check_bands_window() -> None:
    """用户 2026-11-29 看板口径：优先级档位 + 三个时段。"""
    bands = ww.PRIORITY_BANDS
    ok("档位表按用户口径",
       bands == {"卡点": 11, "阻塞": 11, "紧急": 30, "高": 20, "中": 15, "低": 10})
    fields, _ = ak.clean_ask({**GOOD, "priority": "紧急"})
    ok("档位名「紧急」= 30", fields and fields["priority"] == 30)
    fields, _ = ak.clean_ask({**GOOD, "priority": "阻塞"})
    ok("档位名「阻塞」= 11", fields and fields["priority"] == 11)
    fields, _ = ak.clean_ask({**GOOD, "priority": "20"})
    ok("数字字符串 20 可收", fields and fields["priority"] == 20)

    ok("时段是三段且与用户一致",
       [(n, s.strftime("%H:%M"), e.strftime("%H:%M")) for n, s, e in ww.WINDOWS]
       == [("上午", "09:00", "11:30"), ("下午", "14:30", "17:30"), ("晚上", "19:00", "22:00")])

    def loc(h: int, m: int) -> datetime:
        return datetime(2026, 11, 29, h, m) - ww.TZ_OFFSET  # 传 UTC，函数内部换本地

    ok("09:30 在上午时段内", ww.window_of(ww.to_local(loc(9, 30))) == "上午")
    ok("12:00 不在任何时段", ww.in_window(ww.to_local(loc(12, 0))) is False)
    ok("22:00 端点算在晚上内", ww.in_window(ww.to_local(loc(22, 0))) is True)
    ok("11:40 空隙顺延到下午 14:30",
       ww.snap_into_window(ww.to_local(loc(11, 40)))[0].strftime("%H:%M") == "14:30")
    ok("10:00 时段内不挪",
       ww.snap_into_window(ww.to_local(loc(10, 0)))[1] is False)
    ok("23:10 顺延到次日上午 09:00",
       ww.snap_into_window(ww.to_local(loc(23, 10)))[0].strftime("%m-%d %H:%M") == "11-30 09:00")
    st = ww.window_status(loc(12, 0))
    ok("时段外给出下一段起点", st["in_window"] is False and st["next_start"].endswith("14:30"))


def check_restore_gate() -> None:
    """复提闸门（2026-11-29 实测 bug：defer 有去无回，卡永远停在「需要关注」）。"""
    def loc(h: int, m: int) -> datetime:
        return datetime(2026, 11, 30, h, m) - ww.TZ_OFFSET

    ok("上午 09:30 放行复提", ak.restore_gate(ww.to_local(loc(9, 30))) is True)
    ok("晚上 21:40 放行复提", ak.restore_gate(ww.to_local(loc(21, 40))) is True)
    ok("凌晨 03:00 不复提不催", ak.restore_gate(ww.to_local(loc(3, 0))) is False)
    ok("12:00 空隙不复提", ak.restore_gate(ww.to_local(loc(12, 0))) is False)
    ok("22:00 端点仍放行", ak.restore_gate(ww.to_local(loc(22, 0))) is True)


def main() -> int:
    for fn in (check_clean, check_card_detail, check_key, check_option_keys, check_bands_window,
               check_restore_gate):
        print(f"== {fn.__name__}")
        fn()
    print(f"\n{'FAIL ' + ', '.join(FAILS) if FAILS else 'ALL PASS'}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
