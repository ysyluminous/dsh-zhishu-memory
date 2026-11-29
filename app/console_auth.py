"""给管理面加账号密码登录：`/console/api/*` 全部要登录（2026-11-28 用户定）。

拍板原话：**先加登录，暴露面保持本机**；以后要外网访问走 DDNS + 登录，
现在只允许本机打开。所以本版：
- 只加登录，`docker/compose.yml` 的宿主映射一行不动，仍只 `127.0.0.1:41012 / :41013`；
- 「以后打开外网」的开关先留着（`PANEL_ALLOW_REMOTE`），置 1 时启动横幅自报，
  且要求 HTTPS（`PANEL_SECURE_COOKIE=1`），不给「明文账号密码出本机」留默认路径。

门只管管理面：
- 拦：`/console/api/*`（面板 7 页 + 任务看板 + 旧控制台取数全在这下面）；
- 不拦：`/mcp`、`/api/*`（AI 连接口，已有 api key 门）、`/embed/*`（41014 兼容入口，走 key）、
  `/healthz`、`/health`（容器健康检查要能跑）、`/console` 与 `/panel/*` 静态壳（里面没有数据）。

两条合法凭据，互不替代：
1. 浏览器：登录后发签名 cookie（`HttpOnly` + `SameSite=Lax`），12 小时。
   cookie 按 host 走、不带端口，所以在 41013 登录一次，41012 旧控制台同样算登录。
2. 脚本/AI 工具：`x-review-token`（沿用看板那套 `MEM_REVIEW_TOKEN`）。

fail-closed：没配 `PANEL_AUTH_HASH` / `PANEL_AUTH_SECRET` 时管理面一律 503 并说明怎么配，
**绝不退化成「没登录也能用」**。

口令存储 PBKDF2-HMAC-SHA256（stdlib，requirements.txt 四条依赖不扩），
格式 `pbkdf2$<iterations>$<salt_hex>$<hash_hex>`，比对走 `hmac.compare_digest`。
会话是 `base64(user.exp).hmac_sha256` 签名串，不是 JWT：换 `PANEL_AUTH_SECRET` 即全部失效，
一刀切断比自包含 token 干净，也不用引第三方依赖。

审计：登录成功/失败、被拒的管理面请求写 `logs/console-auth.jsonl`（append-only，
与 MCP 的 auth-events.jsonl 同一目录同一套路），**永不记录口令**，
只记 user / IP / 成败 / 失败计数 / 有没有带 cookie 与 token。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

# 管理面配置全走环境变量（容器由 docker/.env 注入）。缺省即 fail-closed。
PANEL_USER = (os.getenv("PANEL_AUTH_USER") or "owner").strip()
PANEL_HASH = (os.getenv("PANEL_AUTH_HASH") or "").strip()
PANEL_SECRET = (os.getenv("PANEL_AUTH_SECRET") or "").strip()
PANEL_SESSION_HOURS = max(1, int(os.getenv("PANEL_SESSION_HOURS") or "12"))
PANEL_ALLOW_REMOTE = (os.getenv("PANEL_ALLOW_REMOTE") or "0").strip()
PANEL_SECURE_COOKIE = (os.getenv("PANEL_SECURE_COOKIE") or "0").strip()

# 写端点令牌沿用看板那套：脚本没有 cookie，走这条。
REVIEW_TOKEN = (os.getenv("MEM_REVIEW_TOKEN") or "").strip()

COOKIE = "zhishu_session"
GUARD_PREFIX = "/console/api/"
# 精确放行：登录三件 + 健康检查。登录口不能被自己的门挡死。
EXEMPT = ("/console/api/login", "/console/api/logout", "/console/api/auth-status", "/healthz")

_ITERATIONS = 240_000
_MAX_FAILS = 8
_LOCK_SECONDS = 600
_AUTH_LOG = "logs/console-auth.jsonl"

# 进程内失败计数：本机管理面够用，不为此建表；重启即清零（重启本身也拉长爆破时间）。
_FAILS: dict[str, dict[str, Any]] = {}


# ── 纯逻辑：口令哈希 / 会话签名 / 范围判定（tests 直接测这些）──────────────
def make_hash(password: str, *, iterations: int = _ITERATIONS) -> str:
    """生成存储串。只由 tools/set_panel_password.py 调用，值只写进 docker/.env。"""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), iterations).hex()
    return f"pbkdf2${iterations}${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    """常量时间比对；格式不对、口令为空一律 False，不抛异常。"""
    try:
        scheme, iters, salt, digest = (p.strip() for p in (stored or "").split("$"))
        if scheme != "pbkdf2" or not password:
            return False
        got = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iters)).hex()
        return hmac.compare_digest(got, digest)
    except (ValueError, TypeError):
        return False


def _sign(payload: bytes) -> str:
    return hmac.new(PANEL_SECRET.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def make_session(user: str, *, hours: int = PANEL_SESSION_HOURS) -> str:
    """会话串 `base64(user.exp).hmac`。改 PANEL_AUTH_SECRET 即全部会话失效。"""
    exp = int(time.time()) + max(1, hours) * 3600
    body = f"{user}.{exp}".encode("utf-8")
    return f"{base64.urlsafe_b64encode(body).decode('ascii')}.{_sign(body)}"


def parse_session(value: str) -> dict[str, Any] | None:
    """验签 + 验时效；无效/过期/密钥未配都回 None。"""
    if not PANEL_SECRET or not value:
        return None
    try:
        token, sig = value.rsplit(".", 1)
        body = base64.urlsafe_b64decode(token.encode("ascii"))
        if not hmac.compare_digest(sig, _sign(body)):
            return None
        user, exp = body.decode("utf-8").rsplit(".", 1)
        if int(exp) <= int(time.time()):
            return None
        return {"user": user, "exp": int(exp)}
    except (ValueError, TypeError):
        return None


def cookie_value(request: Request) -> str:
    return (request.cookies.get(COOKIE) or "").strip()


def session_from_request(request: Request) -> dict[str, Any] | None:
    return parse_session(cookie_value(request))


def bearer_token(request: Request) -> str:
    """脚本路线令牌：`x-review-token` 优先，兼容 `Authorization: Bearer`。"""
    got = (request.headers.get("x-review-token") or "").strip()
    if got:
        return got
    auth = (request.headers.get("authorization") or "").strip()
    return auth[7:].strip() if auth.lower().startswith("bearer ") else ""


def token_ok(request: Request) -> bool:
    got = bearer_token(request)
    if not REVIEW_TOKEN or not got:
        return False
    return hmac.compare_digest(got, REVIEW_TOKEN)


def allowed_path(path: str) -> bool:
    """门的范围：只有管理面；其它面各自有 key 门，不在这里重复。"""
    if not path.startswith(GUARD_PREFIX):
        return True
    return any(path == p for p in EXEMPT)


def auth_configured() -> bool:
    return bool(PANEL_HASH and PANEL_SECRET)


def key_shape() -> dict[str, Any]:
    """页面自报状态：只说配没配、长度多少，绝不回显值。"""
    return {
        "hash_configured": bool(PANEL_HASH),
        "hash_len": len(PANEL_HASH),
        "secret_configured": bool(PANEL_SECRET),
        "secret_len": len(PANEL_SECRET),
        "token_configured": bool(REVIEW_TOKEN),
        "session_hours": PANEL_SESSION_HOURS,
        "allow_remote": PANEL_ALLOW_REMOTE,
        "secure_cookie": PANEL_SECURE_COOKIE,
    }


def lock_state(key: str) -> dict[str, Any]:
    rec = _FAILS.get(key)
    if not rec:
        return {"fails": 0, "lock_seconds": 0}
    return {"fails": int(rec.get("fails", 0)), "lock_seconds": max(0, int(rec.get("lock_until", 0)) - int(time.time()))}


def register_fail(key: str) -> dict[str, Any]:
    rec = _FAILS.setdefault(key, {"fails": 0, "lock_until": 0})
    rec["fails"] = int(rec["fails"]) + 1
    if rec["fails"] >= _MAX_FAILS:
        rec["lock_until"] = int(time.time()) + _LOCK_SECONDS
        rec["fails"] = 0
    return lock_state(key)


def cookie_headers(token: str, *, max_age: int) -> dict[str, str]:
    """Starlette 的 JSONResponse(headers=...) 收 dict，这里就给 dict（返回 list 会在响应头处 500）。"""
    parts = [f"{COOKIE}={token}", "Path=/", "HttpOnly", "SameSite=Lax", f"Max-Age={max_age}"]
    if PANEL_SECURE_COOKIE == "1":
        parts.append("Secure")
    return {"set-cookie": "; ".join(parts)}


def audit(**kw: Any) -> None:
    """登录事件落盘；写失败不许影响登录本身。"""
    try:
        os.makedirs(os.path.dirname(_AUTH_LOG) or ".", exist_ok=True)
        with open(_AUTH_LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": int(time.time()), "source": "console_auth", **kw},
                                ensure_ascii=False, default=str) + "\n")
    except Exception:  # noqa: BLE001
        pass


# ── 端点 ───────────────────────────────────────────────────────────────────
async def login(request: Request) -> JSONResponse:
    if not auth_configured():
        return JSONResponse(
            {"ok": False, "error": "登录未配置",
             "hint": "跑 tools/set_panel_password.py 把 PANEL_AUTH_HASH / PANEL_AUTH_SECRET 写进 docker/.env"},
            status_code=503,
        )
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse({"ok": False, "error": "body 必须是 JSON"}, status_code=400)
    user = str((body or {}).get("user") or "").strip()
    password = str((body or {}).get("password") or "")
    ip = request.client.host if request.client else "?"
    lock = lock_state(f"{ip}|{user}")
    if lock["lock_seconds"] > 0:
        audit(event="login", user=user, ip=ip, ok=False, reason="locked", lock_seconds=lock["lock_seconds"])
        return JSONResponse({"ok": False, "error": f"失败次数过多，{lock['lock_seconds']} 秒后重试",
                             "retry_seconds": lock["lock_seconds"]}, status_code=429)
    ok = bool(user) and user == PANEL_USER and verify_password(password, PANEL_HASH)
    if not ok:
        state = register_fail(f"{ip}|{user}")
        audit(event="login", user=user, ip=ip, ok=False, reason="bad_credentials",
              fails=state["fails"], ua_len=len(request.headers.get("user-agent") or ""))
        return JSONResponse({"ok": False, "error": "账号或密码不对"}, status_code=401)
    audit(event="login", user=user, ip=ip, ok=True, hours=PANEL_SESSION_HOURS)
    return JSONResponse(
        {"ok": True, "user": user, "session_hours": PANEL_SESSION_HOURS},
        status_code=200,
        headers=cookie_headers(make_session(user), max_age=PANEL_SESSION_HOURS * 3600),
    )


def logout(request: Request) -> JSONResponse:  # noqa: ARG001
    audit(event="logout", user=PANEL_USER, ip=(request.client.host if request.client else "?"), ok=True)
    return JSONResponse({"ok": True}, headers=cookie_headers("", max_age=0))


def auth_status(request: Request) -> JSONResponse:
    sess = session_from_request(request)
    ip = request.client.host if request.client else "?"
    return JSONResponse({
        "ok": True,
        "auth_required": True,
        "configured": auth_configured(),
        "signed_in": bool(sess),
        "user": (sess or {}).get("user") or "",
        "expires": (sess or {}).get("exp") or 0,
        "by_token": token_ok(request),
        "lock": lock_state(f"{ip}|{PANEL_USER}"),
        "config": key_shape(),
    })


class ConsoleAuthMiddleware(BaseHTTPMiddleware):
    """只拦管理面：未登录 401；未配置 503。`/mcp`、`/api/*`、`/embed/*` 不动。"""

    async def dispatch(self, request: Request, call_next):  # noqa: ANN001
        path = request.url.path
        if allowed_path(path):
            return await call_next(request)
        if not auth_configured():
            return JSONResponse(
                {"ok": False, "error": "登录未配置",
                 "hint": "跑 tools/set_panel_password.py 写 PANEL_AUTH_HASH / PANEL_AUTH_SECRET 进 docker/.env"},
                status_code=503,
            )
        if session_from_request(request) or token_ok(request):
            return await call_next(request)
        audit(event="api_denied", path=path, ip=request.client.host if request.client else "?",
              has_cookie=bool(cookie_value(request)), has_token=bool(bearer_token(request)))
        return JSONResponse({"ok": False, "error": "unauthorized", "login": "/console/api/login"},
                            status_code=401)


def register_console_auth(mcp) -> None:  # noqa: ANN001
    """挂到服务本体的同源路径（和 register_console / register_task_board 同一处）。"""
    mcp.custom_route("/console/api/login", methods=["POST"])(login)
    mcp.custom_route("/console/api/logout", methods=["POST"])(logout)
    mcp.custom_route("/console/api/auth-status", methods=["GET"])(auth_status)


def startup_note() -> str:
    """启动横幅一行：门开没开、暴露面在哪，一眼看出有没有离开本机。"""
    if not auth_configured():
        return "console_auth=未配置(管理面 503 fail-closed)"
    remote = "外网/局域网开关=1(必须 HTTPS)" if PANEL_ALLOW_REMOTE == "1" else "本机 only"
    return f"console_auth=开 user={PANEL_USER} 会话={PANEL_SESSION_HOURS}h 暴露面={remote}"
