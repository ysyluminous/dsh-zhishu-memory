"""看板 10 分钟心跳：请示到期只挂起，AI 转做不需决策的事（用户 2026-11-29 定）。

口径（cloud/owner/20261129-f40a2440.md 时段与档位、cloud/owner/20261128-68345f4e.md 五段式请示）：
  - 时段外不催：上午 9:00-11:30 / 下午 14:30-17:30 / 晚上 19:00-22:00 之外整轮跳过，不动库。
  - 到期没人拍板 -> 只挂起（status=deferred，卡移「需要关注」，复提落到下一个时段起点），
    永不代替用户做动作：删数据 / 花钱 / 改行为这类高风险项不会因为挂起而自动执行。
  - 「answered_unread > 0」是 AI 的活：读五段式与答复，照答复执行，写回记忆后调用 ack 收尾。

用法：
    python tools/ask_tick.py             # 时段内：挂起到期请示 + 报告待接盘答复
    python tools/ask_tick.py --check     # 只读版（不写库），给自动化/巡检用
    python tools/ask_tick.py --minutes 20  # 挂起后再提的间隔（默认 10 分钟，落到时段内）

凭据：token 只从环境变量 MEM_REVIEW_TOKEN 或 docker/.env 读，本脚本永不打印。
输出：一行 `TICK ...` 机读结论 + 需要时逐条摘要，供 automation 直接收集。
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
BASE = os.environ.get("MEM_BASE", "http://127.0.0.1:41012")


def token() -> str:
    env = os.environ.get("MEM_REVIEW_TOKEN", "").strip()
    if env:
        return env
    for line in (REPO / "docker" / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("MEM_REVIEW_TOKEN="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("MEM_REVIEW_TOKEN 缺失（环境变量或 docker/.env）")


def call(method: str, path: str, body: dict | None = None, tok: str = "") -> tuple[int, dict[str, Any]]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "x-review-token": tok})
    try:
        with urllib.request.urlopen(req, timeout=40) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:  # 4xx/5xx 是结果，不是崩溃
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, {"ok": False, "error": raw[:200]}


def main(argv: list[str]) -> int:
    check_only = "--check" in argv
    minutes = 10
    if "--minutes" in argv:
        minutes = int(argv[argv.index("--minutes") + 1])
    tok = token()

    st, win = call("GET", "/console/api/asks/window", tok=tok)
    if st != 200:
        print("TICK fail window=%s %s" % (st, win.get("error", "")))
        return 1
    if not win.get("in_window"):
        print("TICK skip in_window=0 next=%s %s（时段外不催）" % (
            win.get("next_start"), win.get("next_window")))
        return 0

    st, ans = call("GET", "/console/api/asks/answers?limit=20", tok=tok)
    unread = (ans.get("rows") or []) if st == 200 else []

    st, pend = call("GET", "/console/api/asks?status=pending&limit=50", tok=tok)
    pend_rows = (pend.get("rows") or []) if st == 200 else []

    deferred = 0
    if not check_only:
        st, dfr = call("POST", "/console/api/asks/defer", {"minutes": minutes}, tok)
        if st == 200:
            deferred = int(dfr.get("deferred") or 0)
            if deferred:  # 挂起完重新数一遍，报告的是「本轮之后」还剩谁在等你
                st, pend = call("GET", "/console/api/asks?status=pending&limit=50", tok=tok)
                pend_rows = (pend.get("rows") or []) if st == 200 else []
        else:
            print("TICK warn defer=%s %s" % (st, dfr.get("error", "")))

    print("TICK ok now=%s in_window=1 window=%s pending=%d answered_unread=%d deferred=%d%s" % (
        win.get("now_local"), win.get("window"), len(pend_rows), len(unread), deferred,
        "（--check 未写库）" if check_only else ""))
    for x in unread:  # AI 接盘清单：一条一行，直接照此执行
        print("  待接盘 %s 选 %s｜%s｜批注：%s" % (
            x.get("ask_key"), x.get("answer_key"), (x.get("title") or "")[:40],
            (x.get("answer_note") or "无")[:40]))
    if deferred:
        print("  本轮挂起 %d 条：卡移「需要关注」，%s 复提（只挂起，不代替拍板）" % (
            deferred, win.get("next_start")))
    for x in pend_rows[:3]:
        print("  等拍板 %s 优先级%s｜%s" % (
            x.get("ask_key"), x.get("priority"), (x.get("title") or "")[:40]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
