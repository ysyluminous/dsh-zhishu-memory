"""管理面登录的自测：纯逻辑 + 用 Starlette TestClient 打真实的门，不连数据库。

运行：python tests/test_console_auth.py

为什么这么测：登录门写错只有两种表现——「进不去」和「谁都进得去」，
两边都得有用例钉住；尤其 fail-closed（没配登录时管理面必须 503，不能退化成敞开）。
凭据口径：测试里用的口令是本文件内的假口令，只跑本机内存，与生产 docker/.env 无关。
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# 模块在 import 时读环境变量，所以先把测试用环境摆好再导入。
FAKE_PW = "test-only-password-not-real"
FAKE_TOKEN = "test-review-token"
os.environ.setdefault("PANEL_AUTH_USER", "owner")
os.environ.setdefault("PANEL_AUTH_SECRET", "test-session-secret")
os.environ.setdefault("MEM_REVIEW_TOKEN", FAKE_TOKEN)
os.environ.setdefault("PANEL_SESSION_HOURS", "12")
os.environ.setdefault("PANEL_ALLOW_REMOTE", "0")
os.environ.setdefault("PANEL_SECURE_COOKIE", "0")

from starlette.applications import Starlette  # noqa: E402
from starlette.middleware import Middleware  # noqa: E402
from starlette.responses import JSONResponse  # noqa: E402
from starlette.routing import Route  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

from app import console_auth  # noqa: E402

FAILS: list[str] = []


def ok(name: str, cond: bool) -> None:
    if not cond:
        FAILS.append(name)
        print(f"  [NO] {name}")
    else:
        print(f"  [OK] {name}")


# ── 纯逻辑：口令哈希 ──────────────────────────────────────────────────────
def check_hash() -> None:
    h = console_auth.make_hash(FAKE_PW)
    ok("哈希形态 pbkdf2$迭代$盐$哈希", h.startswith("pbkdf2$") and h.count("$") == 3)
    ok("存储串不含明文口令", FAKE_PW not in h)
    ok("同口令通过", console_auth.verify_password(FAKE_PW, h) is True)
    ok("错口令不通过", console_auth.verify_password("wrong-password", h) is False)
    ok("空口令不通过", console_auth.verify_password("", h) is False)
    ok("脏哈希不抛异常", console_auth.verify_password("x", "pbkdf2$abc") is False)
    ok("缺段哈希不抛异常", console_auth.verify_password("x", "pbkdf2$60000$onlysalt") is False)
    ok("非 pbkdf2 前缀不抛异常", console_auth.verify_password("x", "sha1$a$b") is False)
    ok("盐随机（同口令两次不同）", console_auth.make_hash(FAKE_PW) != h)


# ── 纯逻辑：会话签名 ──────────────────────────────────────────────────────
def check_session() -> None:
    tok = console_auth.make_session("owner")
    sess = console_auth.parse_session(tok)
    ok("会话可解出账号", bool(sess) and sess["user"] == "owner")
    ok("会话带到期时间", bool(sess) and sess["exp"] > int(time.time()))
    body, sig = tok.rsplit(".", 1)
    ok("改内容即失效", console_auth.parse_session(f"{body}x.{sig}") is None)
    ok("改签名即失效", console_auth.parse_session(f"{body}.{sig[:-1]}{'0' if sig[-1] != '0' else '1'}") is None)
    stale = base64.urlsafe_b64encode(f"owner.{int(time.time()) - 10}".encode()).decode()
    ok("过期会话失效", console_auth.parse_session(f"{stale}.{console_auth._sign(stale.encode())}") is None)
    ok("空会话失效", console_auth.parse_session("") is None)
    ok("垃圾会话失效", console_auth.parse_session("a.b") is None)


def _signed_token_past(user: str) -> str:
    body = f"{user}.{int(time.time()) - 60}".encode()
    return f"{base64.urlsafe_b64encode(body).decode('ascii')}.{console_auth._sign(body)}"


# ── 纯逻辑：门的范围 ──────────────────────────────────────────────────────
def check_scope() -> None:
    guarded = ["/console/api/tasks", "/console/api/overview", "/console/api/docs",
               "/console/api/rules", "/console/api/convs", "/console/api/search"]
    ok("管理面取数全在门内", all(console_auth.allowed_path(p) is False for p in guarded))
    ok("登录三件不被自己挡死", all(console_auth.allowed_path(p) is True for p in
                                    ["/console/api/login", "/console/api/logout", "/console/api/auth-status"]))
    ok("AI 连接口不由这道门管", console_auth.allowed_path("/mcp") is True)
    ok("开放 API 不由这道门管", console_auth.allowed_path("/api/v1/memories") is True)
    ok("embed 入口不由这道门管", console_auth.allowed_path("/embed/overview") is True)
    ok("健康检查放行", console_auth.allowed_path("/healthz") is True)
    ok("静态壳放行", console_auth.allowed_path("/console") is True)


# ── 纯逻辑：自报与限流 ────────────────────────────────────────────────────
def check_key_shape() -> None:
    h = console_auth.make_hash(FAKE_PW)
    console_auth.PANEL_HASH = h
    shape = console_auth.key_shape()
    dump = json.dumps(shape, ensure_ascii=False)
    ok("自报只给配没配与长度", shape["hash_configured"] is True and shape["hash_len"] == len(h))
    ok("自报不回显哈希", h not in dump)
    ok("自报不回显会话密钥", console_auth.PANEL_SECRET not in dump)
    ok("自报不回显写令牌", FAKE_TOKEN not in dump)
    ok("自报带暴露面开关", shape["allow_remote"] == "0" and shape["secure_cookie"] == "0")


def check_lockout() -> None:
    key = "127.0.0.1|owner"
    console_auth._FAILS.clear()
    ok("初始不锁定", console_auth.lock_state(key)["lock_seconds"] == 0)
    for _ in range(console_auth._MAX_FAILS - 1):
        console_auth.register_fail(key)
    ok("差一次未锁定", console_auth.lock_state(key)["lock_seconds"] == 0)
    console_auth.register_fail(key)
    st = console_auth.lock_state(key)
    ok("连错到位后锁定", st["lock_seconds"] > 0)
    ok("锁定按 IP+账号 记录", console_auth.lock_state("10.0.0.9|owner")["lock_seconds"] == 0)
    console_auth._FAILS[key]["lock_until"] = int(time.time()) - 1
    ok("锁定到期自动解除", console_auth.lock_state(key)["lock_seconds"] == 0)
    console_auth._FAILS.clear()


def check_cookie_headers() -> None:
    hdrs = dict(console_auth.cookie_headers("tok", max_age=3600))
    c = hdrs.get("set-cookie", "")
    ok("cookie HttpOnly", "HttpOnly" in c)
    ok("cookie SameSite=Lax", "SameSite=Lax" in c)
    ok("cookie Path=/", "Path=/" in c)
    ok("cookie 带 Max-Age", "Max-Age=3600" in c)
    ok("明文期不加 Secure", "Secure" not in c)
    console_auth.PANEL_SECURE_COOKIE = "1"
    try:
        c2 = dict(console_auth.cookie_headers("tok", max_age=3600)).get("set-cookie", "")
        ok("开关置 1 后加 Secure", "Secure" in c2)
    finally:
        console_auth.PANEL_SECURE_COOKIE = "0"
    ok("登出 cookie 立刻过期", "Max-Age=0" in dict(console_auth.cookie_headers("", max_age=0))["set-cookie"])


def check_audit_no_password() -> None:
    tmp = Path(os.environ.get("TEMP", ".")) / "console_auth_audit_check.jsonl"
    saved = console_auth._AUTH_LOG
    console_auth._AUTH_LOG = str(tmp)
    try:
        console_auth.audit(event="login", user="owner", ip="127.0.0.1", ok=False,
                           reason="bad_credentials")
        text = tmp.read_text(encoding="utf-8")
    finally:
        console_auth._AUTH_LOG = saved
        tmp.unlink(missing_ok=True)
    row = json.loads(text.strip().splitlines()[-1])
    ok("审计落盘带来源", row.get("source") == "console_auth")
    ok("审计不落口令字段", not any("pass" in k.lower() for k in row))
    ok("审计记成败与原因", row["ok"] is False and row["reason"] == "bad_credentials")


# ── 端点 + 中间件（Starlette TestClient 真打）──────────────────────────────
async def _ping(request):  # noqa: ANN001
    return JSONResponse({"ok": True, "data": "管理面数据"})


async def _mcpish(request):
    return JSONResponse({"ok": True, "data": "mcp 面"}, status_code=406)


def _build_client() -> TestClient:
    routes = [
        Route("/console/api/ping", _ping, methods=["GET"]),
        Route("/console/api/login", console_auth.login, methods=["POST"]),
        Route("/console/api/logout", console_auth.logout, methods=["POST"]),
        Route("/console/api/auth-status", console_auth.auth_status, methods=["GET"]),
        Route("/mcp", _mcpish, methods=["GET"]),
        Route("/healthz", _ping, methods=["GET"]),
    ]
    app = Starlette(routes=routes, middleware=[Middleware(console_auth.ConsoleAuthMiddleware)])
    return TestClient(app)


def check_endpoint_gate() -> None:
    console_auth.PANEL_HASH = console_auth.make_hash(FAKE_PW)
    console_auth.PANEL_SECRET = "test-session-secret"
    console_auth._FAILS.clear()
    c = _build_client()

    ok("未登录取数 401", c.get("/console/api/ping").status_code == 401)
    ok("401 指向登录口", c.get("/console/api/ping").json().get("login") == "/console/api/login")

    bad = c.post("/console/api/login", json={"user": "owner", "password": "wrong-password"})
    ok("错口令 401", bad.status_code == 401)
    ok("错口令不回显口令", FAKE_PW not in bad.text)

    good = c.post("/console/api/login", json={"user": "owner", "password": FAKE_PW})
    ok("对口令登录 200", good.status_code == 200)
    cookie = c.cookies.get("zhishu_session") or ""
    ok("登录发会话 cookie", bool(cookie))
    ok("登录后取数 200", c.get("/console/api/ping").status_code == 200)
    ok("登录后 auth-status 说已登录", c.get("/console/api/auth-status").json()["signed_in"] is True)

    # 令牌这条线单独测：清掉 cookie，免得会话 cookie 已经放行、测不出令牌的作用
    c.cookies.clear()
    ok("x-review-token 也算登录",
       c.get("/console/api/ping", headers={"x-review-token": FAKE_TOKEN}).status_code == 200)
    ok("错令牌 401", c.get("/console/api/ping", headers={"x-review-token": "nope"}).status_code == 401)
    ok("Bearer 也认",
       c.get("/console/api/ping", headers={"authorization": f"Bearer {FAKE_TOKEN}"}).status_code == 200)

    ok("/mcp 不被这道门拦", c.get("/mcp").status_code == 406)
    ok("/healthz 不被拦", c.get("/healthz").status_code == 200)

    c.cookies.clear()
    c.cookies.set("zhishu_session", _signed_token_past("owner"))
    ok("过期 cookie 401", c.get("/console/api/ping").status_code == 401)
    c.cookies.clear()
    c.cookies.set("zhishu_session", "garbage-value")
    ok("伪造 cookie 401", c.get("/console/api/ping").status_code == 401)
    c.cookies.clear()

    out = c.post("/console/api/logout")
    ok("登出 200 并清 cookie", out.status_code == 200 and "Max-Age=0" in out.headers.get("set-cookie", ""))


def check_fail_closed() -> None:
    saved_hash, saved_secret = console_auth.PANEL_HASH, console_auth.PANEL_SECRET
    console_auth.PANEL_HASH, console_auth.PANEL_SECRET = "", ""
    try:
        c = _build_client()
        r = c.get("/console/api/ping")
        ok("没配登录时管理面 503", r.status_code == 503)
        ok("503 说明怎么配", "set_panel_password" in r.json().get("hint", ""))
        ok("没配登录时登录口也 503",
           c.post("/console/api/login", json={"user": "owner", "password": FAKE_PW}).status_code == 503)
        ok("没配登录时 auth-status 仍自报", c.get("/console/api/auth-status").json()["configured"] is False)
        ok("没配登录不牵连 /mcp", c.get("/mcp").status_code == 406)
        ok("没配登录不牵连 /healthz", c.get("/healthz").status_code == 200)
    finally:
        console_auth.PANEL_HASH, console_auth.PANEL_SECRET = saved_hash, saved_secret


def check_startup_note() -> None:
    console_auth.PANEL_HASH = console_auth.make_hash(FAKE_PW)
    console_auth.PANEL_SECRET = "test-session-secret"
    note = console_auth.startup_note()
    ok("横幅说门开着", "console_auth=开" in note)
    ok("横幅说暴露面在本机", "本机 only" in note)
    console_auth.PANEL_ALLOW_REMOTE = "1"
    try:
        ok("开关置 1 时横幅自报要 HTTPS", "必须 HTTPS" in console_auth.startup_note())
    finally:
        console_auth.PANEL_ALLOW_REMOTE = "0"
    saved = console_auth.PANEL_HASH
    console_auth.PANEL_HASH = ""
    try:
        ok("没配时横幅直说 fail-closed", "503" in console_auth.startup_note())
    finally:
        console_auth.PANEL_HASH = saved


def main() -> int:
    print("[console_auth 自测]")
    check_hash()
    check_session()
    check_scope()
    check_key_shape()
    check_lockout()
    check_cookie_headers()
    check_audit_no_password()
    check_endpoint_gate()
    check_fail_closed()
    check_startup_note()
    if FAILS:
        print(f"\n未通过 {len(FAILS)} 项：{', '.join(FAILS)}")
        return 1
    print("\n全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
