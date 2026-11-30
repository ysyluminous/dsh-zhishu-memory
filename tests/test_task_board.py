"""任务看板的纯逻辑自测：不连数据库，只验白名单、令牌、留痕、灌库卡片的合法性。

运行：python tests/test_task_board.py   （Windows 控制台加 PYTHONIOENCODING=utf-8）

看板是「审计整改的状态写回 memory」的那一层：栏位、卡片键、令牌口径一放开口径，
状态就写歪、令牌就写进日志，所以这些都得有用例钉住。
"""

from __future__ import annotations

import json
import base64
import hashlib
import hmac
import time
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from app import task_board as tb  # noqa: E402
from app import console_auth as ca  # noqa: E402
from seed_task_board import ALL_CARDS  # noqa: E402

FAILS: list[str] = []


def ok(name: str, cond: bool) -> None:
    if not cond:
        FAILS.append(name)
        print(f"  [NO] {name}")
    else:
        print(f"  [OK] {name}")


def _expired_cookie(user: str = "owner") -> str:
    """按 app/console_auth.py 的格式造一条「签名正确但已过期」的会话（make_session 时效下限 1 小时）。"""
    body = f"{user}.{int(time.time()) - 3600}".encode("utf-8")
    token = base64.urlsafe_b64encode(body).decode("ascii")
    sig = hmac.new(ca.PANEL_SECRET.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"{token}.{sig}"


class FakeRequest:
    """够用就行的 Request 替身：看板鉴权只看 cookies 和两个 header。"""

    def __init__(self, token: str = "", cookie: str = "", bearer: str = "") -> None:
        self.headers: dict[str, str] = {}
        if token:
            self.headers["x-review-token"] = token
        if bearer:
            self.headers["authorization"] = f"Bearer {bearer}"
        self.cookies = {ca.COOKIE: cookie} if cookie else {}


# ── 写端点鉴权（2026-11-29 去审核令牌）：登录会话优先，其次令牌，都没有就拒 ──
def check_token() -> None:
    saved_board, saved_console = tb.REVIEW_TOKEN, ca.REVIEW_TOKEN
    saved_secret = ca.PANEL_SECRET
    # 会话签验要 PANEL_AUTH_SECRET；宿主 .env 没配（生产在 docker/.env），测试自备一个
    ca.PANEL_SECRET = "test-session-secret"
    tb.REVIEW_TOKEN = ca.REVIEW_TOKEN = "secret-review-token"
    try:
        good_cookie = ca.make_session("owner")

        ok("登录会话 cookie 通过（记 via=session）",
           tb.write_auth(FakeRequest(cookie=good_cookie)) == (True, "session"))
        ok("带对令牌通过（记 via=token，给 MCP 和脚本用）",
           tb.write_auth(FakeRequest(token="secret-review-token")) == (True, "token"))
        ok("Authorization: Bearer 也算令牌",
           tb.write_auth(FakeRequest(bearer="secret-review-token")) == (True, "token"))
        ok("带错令牌拒", tb.write_auth(FakeRequest(token="nope")) == (False, "none"))
        ok("无 cookie 无令牌 → 拒（页面没登录就不能写）",
           tb.write_auth(FakeRequest()) == (False, "none"))
        ok("过期会话 cookie 拒（签名对但时效过）",
           tb.write_auth(FakeRequest(cookie=_expired_cookie())) == (False, "none"))
        ok("伪造签名 cookie 拒",
           tb.write_auth(FakeRequest(cookie="owner.伪造")) == (False, "none"))
        ok("会话优先于令牌（两条都带时记 session）",
           tb.write_auth(FakeRequest(cookie=good_cookie, token="secret-review-token")) == (True, "session"))

        # fail-closed：服务端没配令牌 → 令牌路线一律拒；会话路线不受影响
        tb.REVIEW_TOKEN = ca.REVIEW_TOKEN = ""
        ok("服务端没配令牌时令牌路线一律拒",
           tb.write_auth(FakeRequest(token="secret-review-token")) == (False, "none"))
        ok("服务端没配令牌时登录会话照样通过",
           tb.write_auth(FakeRequest(cookie=good_cookie)) == (True, "session"))
    finally:
        tb.REVIEW_TOKEN, ca.REVIEW_TOKEN = saved_board, saved_console
        ca.PANEL_SECRET = saved_secret

    # 旧口径函数留着给老调用方，口径不变
    tb.REVIEW_TOKEN = "secret-review-token"
    try:
        ok("旧 token_ok 仍只认令牌（带对通过）", tb.token_ok(FakeRequest("secret-review-token")) is True)
        ok("旧 token_ok 不带令牌拒", tb.token_ok(FakeRequest()) is False)
    finally:
        tb.REVIEW_TOKEN = ""
    ok("旧 token_ok 在服务端没配令牌时一律拒", tb.token_ok(FakeRequest("secret-review-token")) is False)
    tb.REVIEW_TOKEN = saved_board

    ca.PANEL_SECRET = "test-session-secret"
    tb.REVIEW_TOKEN = ca.REVIEW_TOKEN = "secret-review-token"
    try:
        probe = tb.token_probe(FakeRequest("secret-review-token"))
        ok("留痕探针记形状（has_token/token_len/via）",
           probe["has_token"] is True and probe["token_len"] == 19 and probe["via"] == "token")
        ok("留痕探针不回显令牌", "secret-review-token" not in json.dumps(probe))
        sess = tb.token_probe(FakeRequest(cookie=ca.make_session("owner")))
        ok("留痕探针记会话（has_session/via=session）",
           sess["has_session"] is True and sess["via"] == "session")
        ok("留痕探针不回显 cookie 值", ca.COOKIE not in json.dumps(sess)
           and "zhishu_session" not in json.dumps(sess))
        empty = tb.token_probe(FakeRequest())
        ok("空请求探针记 has_token=False / via=none",
           empty["has_token"] is False and empty["token_len"] == 0 and empty["via"] == "none")
    finally:
        tb.REVIEW_TOKEN, ca.REVIEW_TOKEN = saved_board, saved_console
        ca.PANEL_SECRET = saved_secret


# ── 卡片键 ────────────────────────────────────────────────────────────────
def check_slug_key() -> None:
    k = tb.slug_key("确认 dev 栈端口", "WO-A1")
    ok("键带工单前缀", k.startswith("WO-A1-"))
    ok("键可重复生成（幂等）", tb.slug_key("确认 dev 栈端口", "WO-A1") == k)
    ok("同标题不同前缀不撞键", tb.slug_key("确认 dev 栈端口", "WO-B2") != k)
    ok("中文标题不被清空", tb.slug_key("整改面板") != "card")
    ok("空标题回落到 card", tb.slug_key("").startswith("card"))
    ok("键不吞符号成空串", tb.slug_key("!!! ?? ??").startswith("card"))


# ── 入参清洗：白名单与上限 ────────────────────────────────────────────────
def check_clean_card() -> None:
    good, err = tb.clean_card({"title": "确认某件最小点", "col": "waiting", "kind": "task"},
                              require_title=True)
    ok("合法入参通过", err == "" and good is not None)
    ok("缺 title 被拦", tb.clean_card({"col": "running"}, require_title=True)[1] == "title 必填")
    ok("超长 title 被拦", tb.clean_card({"title": "长" * 300}, require_title=True)[1].startswith("title 超过"))
    ok("col 白名单", tb.clean_card({"title": "t", "col": "运行中"}, require_title=True)[1].startswith("col 只允许")
       and tb.clean_card({"title": "t", "col": "plan"}, require_title=True)[1] == "")
    ok("kind 白名单", tb.clean_card({"title": "t", "kind": "bug"}, require_title=True)[1].startswith("kind 只允许")
       and tb.clean_card({"title": "t", "kind": "plan"}, require_title=True)[1] == "")
    ok("batch 白名单（大写归一）", tb.clean_card({"title": "t", "batch": "f"}, require_title=True)[0]["batch"] == "F"
       and tb.clean_card({"title": "t", "batch": "Z"}, require_title=True)[1].startswith("batch 只允许"))
    ok("wo 形如 WO-A1", tb.clean_card({"title": "t", "wo": "wo-f12"}, require_title=True)[0]["wo"] == "WO-F12"
       and tb.clean_card({"title": "t", "wo": "A1"}, require_title=True)[1].startswith("wo 形如")
       and tb.clean_card({"title": "t", "wo": "WO-G1"}, require_title=True)[1].startswith("wo 形如"))
    ok("owner 白名单", tb.clean_card({"title": "t", "owner": "boss"}, require_title=True)[1].startswith("owner 只允许"))
    ok("order_idx 必须整数", tb.clean_card({"title": "t", "order_idx": "abc"}, require_title=True)[1].startswith("order_idx"))
    fields, _ = tb.clean_card({"title": "t", "detail": "详" * 9000, "source": "s" * 400,
                               "anchor": "a" * 900, "blocked_reason": "b" * 900,
                               "payload": "not-a-dict"}, require_title=True)
    ok("detail 截到上限", len(fields["detail"]) == tb._DETAIL_MAX)
    ok("anchor 截上限", len(fields["anchor"]) == 400)
    ok("payload 非 dict 回落空", fields["payload"] == {})
    ok("空 body 不抛", tb.clean_card(None, require_title=False)[1] == ""
       and tb.clean_card(None, require_title=False)[0]["title"] == "")
    ok("看板批次保持小写 board", tb.clean_card({"title": "t", "batch": "board"}, require_title=True)[0]["batch"] == "board"
       and tb.clean_card({"title": "t", "batch": "BOARD"}, require_title=True)[0]["batch"] == "board")
    # M1 新字段：gate / ask_key / accept_criteria
    ok("gate 白名单（缺省 none）",
       tb.clean_card({"title": "t"}, require_title=True)[0]["gate"] == "none"
       and tb.clean_card({"title": "t", "gate": "approve"}, require_title=True)[0]["gate"] == "approve"
       and tb.clean_card({"title": "t", "gate": "wait"}, require_title=True)[1].startswith("gate 只允许"))
    ok("accept_criteria 收成数组且去空",
       tb.clean_card({"title": "t", "accept_criteria": [" 甲 ", "", "乙"]}, require_title=True)[0]["accept_criteria"]
       == ["甲", "乙"])
    ok("accept_criteria 非数组被拦",
       tb.clean_card({"title": "t", "accept_criteria": "甲"}, require_title=True)[1].startswith("accept_criteria"))
    ok("accept_criteria 超 20 条被拦",
       tb.clean_card({"title": "t", "accept_criteria": ["x"] * 21}, require_title=True)[1].startswith("accept_criteria 最多"))
    ok("ask_key 透传",
       tb.clean_card({"title": "t", "ask_key": "ask-9"}, require_title=True)[0]["ask_key"] == "ask-9")


# ── M1 分类铁律：AI 不把自家活塞进等人栏 / 工单进 running 要有验收标准 ──
def check_gate_rule() -> None:
    ok("AI 的 none 卡不得进等你处理",
       tb.gate_error("task", "none", "ai", "waiting", None) != "")
    ok("AI 的 none 卡不得进需要关注",
       tb.gate_error("task", "none", "ai", "attention", None) != "")
    ok("人的 none 卡可进等你处理（存量例外）",
       tb.gate_error("task", "none", "owner", "waiting", None) == "")
    ok("有 gate 的卡可进等你处理",
       tb.gate_error("ask", "decide", "owner", "waiting", None) == "")
    ok("AI 工单进运行中必须有验收标准",
       tb.gate_error("task", "none", "ai", "running", None) != "")
    ok("写了验收标准就放行 running",
       tb.gate_error("task", "none", "ai", "running", ["能连库"]) == "")
    ok("待验收同样要有验收标准",
       tb.gate_error("task", "accept", "ai", "review", None) != "")
    ok("计划卡不受验收标准约束",
       tb.gate_error("plan", "none", "ai", "running", None) == "")
    ok("完成栏不拦（存量归档不受影响）",
       tb.gate_error("task", "none", "ai", "done", None) == "")


def check_done_expr() -> None:
    ok("进 done 落时间", "now()" in tb.done_expr("done") and "coalesce(done_at" in tb.done_expr("done"))
    ok("离开 done 清空", tb.done_expr("waiting") == "null" and tb.done_expr("running") == "null")


def check_col_set() -> None:
    # 2026-11-30 M1：加 review「待验收」，COLS 六栏、看板五栏（plan 仍是横条不算栏）
    ok("六栏口径（含 review + plan）",
       tb.COLS == ("running", "waiting", "attention", "review", "done", "plan"))
    ok("看板展示五栏（含待验收）",
       tb.BOARD_COLS == ("running", "waiting", "attention", "review", "done"))
    ok("栏位标签齐全", set(tb.COL_LABELS) == set(tb.COLS))
    ok("栏位标签是中文", all(v for v in tb.COL_LABELS.values()))
    ok("kind 只有 task/plan/ask", tb.KINDS == ("task", "plan", "ask"))
    ok("gate 五档含 none", tb.GATES == ("none", "decide", "approve", "accept", "info"))
    ok("gate 标签齐全", set(tb.GATE_LABELS) == set(tb.GATES))


# ── 留痕：写不进去不许影响业务 ────────────────────────────────────────────
def check_audit_never_breaks() -> None:
    saved = tb._exec
    tb._exec = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("库连不上"))
    try:
        ok("留痕失败只返回 False 不抛", tb.audit(action="move", card_key="wo-a1") is False)
    finally:
        tb._exec = saved


# ── 路由挂载：四个端点、GET 无鉴权、写端点带令牌 ──────────────────────────
def check_routes() -> None:
    seen: list[tuple[str, tuple[str, ...]]] = []

    class FakeMcp:
        def custom_route(self, path: str, *, methods: list[str]):
            def deco(fn):  # noqa: ANN001
                seen.append((path, tuple(methods)))
                return fn
            return deco

    tb.register_task_board(FakeMcp())
    paths = {(p, m) for p, ms in seen for m in ms}
    ok("GET 看板挂上", ("/console/api/tasks", "GET") in paths)
    ok("POST 建卡挂上", ("/console/api/tasks", "POST") in paths)
    ok("POST 移卡挂上", ("/console/api/tasks/move", "POST") in paths)
    ok("GET 留痕挂上", ("/console/api/tasks/events", "GET") in paths)
    ok("留痕端点不开放写", ("/console/api/tasks/events", "POST") not in paths)
    ok("只挂这四条", len(seen) == 4)


# ── 灌库卡片：76 张、键唯一、字段全过白名单 ───────────────────────────────
def check_seed_cards() -> None:
    keys = [c["key"] for c in ALL_CARDS]
    ok("卡片数 76", len(ALL_CARDS) == 76)
    ok("卡片键唯一", len(set(keys)) == len(keys))
    ok("每张卡都过 clean_card", all(tb.clean_card({
        "card_key": c["key"], "title": c["title"], "detail": c["detail"], "col": c["col"],
        "batch": c["batch"], "wo": c["wo"], "owner": c["owner"], "source": c["source"],
        "anchor": c["anchor"], "kind": c["kind"],
    }, require_title=True)[1] == "" for c in ALL_CARDS))
    ok("栏位全在白名单", all(c["col"] in tb.COLS for c in ALL_CARDS))
    ok("批次全在白名单", all(c["batch"] in tb.BATCHES for c in ALL_CARDS))
    ok("工单号形如 WO-A1", all(c["wo"] == "" or re.fullmatch(r"WO-[A-F]\d{1,3}", c["wo"]) for c in ALL_CARDS))
    ok("标题都有内容且不超长", all(0 < len(c["title"].strip()) <= tb._TITLE_MAX for c in ALL_CARDS))
    ok("正文都有内容且不超长", all(0 < len(c["detail"].strip()) <= tb._DETAIL_MAX for c in ALL_CARDS))
    wo_cards = [c for c in ALL_CARDS if c["wo"]]
    paired = [c["key"] for c in ALL_CARDS if c["key"].endswith(("-confirm", "-exec"))]
    ok("工单拆成确认+执行两张（50 张）", len(paired) == 50)
    ok("工单卡都带 WO 号", all(c["wo"] for c in ALL_CARDS if c["key"] in set(paired)))
    ok("其余卡可引用 WO 号（不超总数）", len(wo_cards) >= 50)
    ok("25 张工单齐（A1..F5）", len({c["wo"] for c in wo_cards}) == 25)
    ok("执行卡都标着等你处理", all(c["col"] == "waiting" for c in ALL_CARDS if c["key"].endswith("-exec")))
    ok("执行卡都写了卡点", all(c["blocked"].strip() for c in ALL_CARDS if c["key"].endswith("-exec")))
    ok("执行卡要人拍板（owner）", all(c["owner"] == "owner" for c in ALL_CARDS if c["key"].endswith("-exec")))
    ok("卡片带出处", all(c["source"].strip() for c in ALL_CARDS))
    ok("卡片键不含凭据样式", not any(re.search(r"(dsn|token|passw|secret)", k, re.I) for k in keys))


def main() -> int:
    print("[task_board 自测]")
    check_token()
    check_slug_key()
    check_clean_card()
    check_gate_rule()
    check_done_expr()
    check_col_set()
    check_audit_never_breaks()
    check_routes()
    check_seed_cards()
    if FAILS:
        print(f"\n未通过 {len(FAILS)} 项：{', '.join(FAILS)}")
        return 1
    print("\n全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
