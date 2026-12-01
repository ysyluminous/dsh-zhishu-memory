"""A 项验收：挂起的请示到期后能不能自己回到「等你处理」。

2026-11-29 卡 84 实测：defer 之后没有任何自动恢复路径，卡 77 / 卡 87 挂起后一直躺在
「需要关注」，事件表里那两次复提（id 86、99）是 OpenCode 手工补的。
本脚本走真实库（只动自己新建的探针请示，不碰用户既有数据）：

  建探针请示 → defer 挂起 1 分钟 → 等过 deferred_until → restore_due_asks 复提
  → 核 mem.ask 状态、看板卡回 waiting、task_event 出现 action='restore'
  → 时段闸门：restore_gate 在时段外必须返回 False（凌晨不催）

运行：PYTHONIOENCODING=utf-8 python scripts/accept_a_restore.py
凭据从 .env 读，不打印、不入库。
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import asks as ak          # noqa: E402
from app import work_window as ww   # noqa: E402
from app.task_board import _rows, _one  # noqa: E402

TZ8 = timezone(timedelta(hours=8))
CST9 = datetime(2026, 11, 30, 9, 0, tzinfo=TZ8)   # 上午时段起点（Asia/Shanghai）
CST3 = datetime(2026, 11, 30, 3, 0, tzinfo=TZ8)    # 时段外（凌晨）

FAILS: list[str] = []
PROBE_TITLE = "复提路径自测探针（A 项验收，1 分钟挂起）"


def ok(name: str, cond: bool) -> None:
    print(f"  [{'OK' if cond else 'NO'}] {name}")
    if not cond:
        FAILS.append(name)


def main() -> int:
    print("== 探针：建请示")
    res = ak.create_ask("owner", {
        "title": PROBE_TITLE,
        "body": "来龙去脉：A 项修 defer 有去无回；本条是验收探针，跑完自动作废。影响范围：只影响本次自测。",
        "options": '[{"key":"A","label":"探针自动作废","desc":"验收用","pros":"不打扰","cons":"多一条台账"},'
                   '{"key":"B","label":"保留作示例","desc":"留样","pros":"好看","cons":"台账变脏"}]',
        "recommend": "推荐 A：探针跑完就作废。",
        "priority": "低",
        "due_minutes": 1,
        "source": "scripts/accept_a_restore.py",
        "anchor": "app/asks.py:restore_due_asks",
    }, "accept")
    ok("探针请示建立", res.get("ok") is True or "已存在" in str(res.get("error")))
    if not res.get("ok"):
        if "已存在" not in str(res.get("error")):
            print("   ", res.get("error"))
            return 1
        # 重跑：沿用上一次的探针行，先把它重置到 pending
        exist = _one("select id, ask_key, card_id from mem.ask where title = %s", (PROBE_TITLE,))
        res = {"ok": True, "row": {"id": exist["id"]}, "ask_key": exist["ask_key"],
               "card": {"row": {"id": exist["card_id"]}}}
        ak._exec("update mem.ask set status='pending', deferred_until=null, updated_at=now() where id=%s",
                 (exist["id"],))
        print("    沿用已有探针:", exist)
    ask_key = res["ask_key"]
    card_id = (res.get("card") or {}).get("row", {}).get("id")

    print("== 探针：挂起 1 分钟")
    d = ak.defer_asks("owner", ask_key, 1, "accept")
    ok("挂起成功", d.get("ok") is True and d.get("deferred") == 1)
    row = _one("select status, to_char(deferred_until at time zone 'Asia/Shanghai','MM-DD HH24:MI') as du "
               "from mem.ask where ask_key = %s", (ask_key,))
    print("   ", row)
    ok("状态 deferred", row and row["status"] == "deferred")
    card = _one("select col, blocked_reason from mem.task_board where id = %s", (card_id,))
    ok("卡进「需要关注」", card and card["col"] == "attention")

    print("== 复提（注入时钟：2026-11-30 09:00 上午时段起点，相当于明早第一轮 tick）")
    # 此刻已出晚上时段（deferred_until 以被顺延到 11-30 09:00），所以用注入时钟跑同一支代码：
    # 时段闸门本身另有纯逻辑用例钉（下面），这里验的是写入路径。
    ids, stamp = ak.restore_due_asks("owner", "accept", at=CST9)
    print("    复提:", ids, "stamp=", stamp)
    ok("探针被复提", row_id_of(res) in [int(i) for i in ids])
    row2 = _one("select status, deferred_until from mem.ask where ask_key = %s", (ask_key,))
    ok("状态回 pending", row2 and row2["status"] == "pending")
    ok("deferred_until 清空", row2 and row2["deferred_until"] is None)
    card2 = _one("select col from mem.task_board where id = %s", (card_id,))
    ok("卡回「等你处理」", card2 and card2["col"] == "waiting")
    ev = _rows("select action, actor, from_col, to_col from mem.task_event where card_id = %s order by id", (card_id,))
    acts = [e["action"] for e in ev]
    print("   事件序列:", acts)
    ok("写了 restore 事件", "restore" in acts)
    ok("复提前写过 move（挂起）", "create" in acts and "move" in acts)

    print("== 时段闸门（纯逻辑，不连库）")
    for h, exp in ((3, False), (8, False), (9, True), (12, False), (15, True), (22, True), (23, False)):
        loc = datetime(2026, 11, 30, h, 0) - ww.TZ_OFFSET
        ok(f"{h:02d}:00 闸门={'放行' if exp else '静默'}", ak.restore_gate(ww.to_local(loc)) is exp)

    print("== 时段外复提必须静默（注入 03:00）")
    off_ids, off_stamp = ak.restore_due_asks("owner", "accept", at=CST3)
    ok("凌晨 03:00 一条不提", off_ids == [])
    print("    返回:", off_ids, off_stamp)

    print("== 探针收尾：作废")
    ak._exec("update mem.ask set status='cancelled', updated_at=now() where ask_key = %s", (ask_key,))
    ak._exec("update mem.task_board set closed=true, col='done', done_at=now(), updated_at=now() "
             "where id = %s", (card_id,))
    cancelled = _one("select status from mem.ask where ask_key = %s", (ask_key,))
    ok("探针已作废（不污染台账）", cancelled and cancelled["status"] == "cancelled")

    print(f"\n{'FAIL: ' + ', '.join(FAILS) if FAILS else '全部通过'}  探针 ask_key={ask_key}")
    return 1 if FAILS else 0


def row_id_of(res: dict) -> int:
    return int(res["row"]["id"])


if __name__ == "__main__":
    sys.exit(main())
