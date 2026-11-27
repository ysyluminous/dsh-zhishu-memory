from __future__ import annotations

import json
import os
import re
from pathlib import Path

from dotenv import load_dotenv

BASE = Path(__file__).resolve().parent.parent
# 多实例并存时用 MEM_ENV_FILE 指定各自的 env 文件，避免两个实例共用一份配置串库。
# 例：MEM_ENV_FILE=D:\code\dsh-zhishu-memory\.env.local-dev（本地开发实例）
# 注意：.env 现在是**可选**的；主配置在 DSH 面板（settings.json），见下面 _setting()。
#
# 2026-11-26（第三次编码事故后，定的规矩）：
#   1) 配置文件一律按 utf-8-sig 读。Windows 记事本/PowerShell 写出的 UTF-8 会带 BOM，
#      按 utf-8 读时第一行键名会变成 "\ufeffMEM_DSN"，于是 MEM_DSN 静默消失、悄悄回退。
#   2) 回退不许静默：文件里明明声明了核心键却没加载到，直接退出；确需回退要显式
#      MEM_ALLOW_FALLBACK=1。
_ENV_FILE = Path(os.getenv("MEM_ENV_FILE") or (BASE / ".env"))
ENV_FILE = _ENV_FILE
load_dotenv(_ENV_FILE, encoding="utf-8-sig")


def _declared_keys(path: Path) -> set[str]:
    """用同一套 utf-8-sig 口径把 env 文件读一遍，只取键名（不取也不打印值）。"""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except Exception:
        return set()
    keys = set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        keys.add(line.split("=", 1)[0].strip())
    return keys


_DECLARED_KEYS = _declared_keys(_ENV_FILE) if _ENV_FILE.exists() else set()
_CORE_KEYS = ("MEM_DSN", "ZHISHU_DSN", "HOST", "PORT")


def _check_no_silent_fallback() -> None:
    lost = sorted(k for k in _CORE_KEYS if k in _DECLARED_KEYS and not os.getenv(k))
    if not lost:
        return
    if os.getenv("MEM_ALLOW_FALLBACK", "").strip() == "1":
        print(f"[config] WARN 显式允许回退(MEM_ALLOW_FALLBACK=1)，未加载到：{','.join(lost)}", flush=True)
        return
    raise SystemExit(
        f"[config] 致命：{_ENV_FILE.name} 里声明了 {','.join(lost)}，但没加载进环境。"
        "最常见原因是文件带 UTF-8 BOM/键名有不可见字符；已拒绝静默回退到面板或默认值。"
        "确需回退请显式设 MEM_ALLOW_FALLBACK=1。"
    )


_check_no_silent_fallback()

# DSH 面板的设置文件（四行插件共用）。服务自己也能读它，这样即使启动它的宿主
# 没把变量传进来、或者 .env 已经不用了，配置依然只有一处真源。
PANEL_SETTINGS = Path(
    os.getenv("DSH_ZHISHU_SETTINGS")
    or (Path.home() / ".dsh" / "zhishu-memory" / "settings.json")
)


def _setting(key: str):
    """Read one panel value; missing / empty / unparsable settings count as absent."""
    try:
        data = json.loads(PANEL_SETTINGS.read_text(encoding="utf-8-sig"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    value = data.get(key)
    if isinstance(value, str):
        value = value.strip()
    return value if value not in (None, "") else None


def _value(env_name: str, setting_key: str, default: str) -> str:
    """优先级：进程环境（宿主显式传入）> 面板设置 > 默认值。"""
    return os.getenv(env_name) or str(_setting(setting_key) or default)


MEM_DSN = _value("MEM_DSN", "memDsn", "postgresql://postgres:postgres@127.0.0.1:5432/mem")
ZHISHU_DSN = _value("ZHISHU_DSN", "zhishuDsn", "postgresql://postgres:postgres@127.0.0.1:5432/zhishu")


def _dsn_password(dsn: str) -> str:
    m = re.match(r"postgresql://[^:]+:([^@]+)@", dsn or "")
    return m.group(1) if m else ""


def _is_placeholder(value: str) -> bool:
    """`<见 xxx>` 这种显式占位符是「故意不填」，不算解析失败。"""
    v = (value or "").strip()
    return v.startswith("<") and v.endswith(">")


def _check_credential_copies() -> None:
    """同一口令存在两处副本时，启动比对；**任一处解析失败也直接退出**。

    2026-11-26 指出前一版是 silent skip：只做"两处都解析成功才比对"，
    于是 BOM / 键名大小写 / 编码问题会让其中一处解析不出来，然后**跳过比对继续启动**——
    那正是我们要防的形态。现在改成：只要**声明了** ZHISHU_DSN / 面板 zhishuDsn
    却解析不出密码，立即 rc=1；显式占位符 `<...>` 例外（那是有意不填）。
    """
    env_raw = os.getenv("ZHISHU_DSN", "")
    panel_raw = str(_setting("zhishuDsn") or "")
    local = _dsn_password(env_raw)
    panel = _dsn_password(panel_raw)

    bad = []
    if "ZHISHU_DSN" in _DECLARED_KEYS and not local and not _is_placeholder(env_raw):
        bad.append(f"env 文件声明了 ZHISHU_DSN 但解析不出密码(len={len(env_raw)})")
    if panel_raw and not panel and not _is_placeholder(panel_raw):
        bad.append(f"面板 zhishuDsn 有值但解析不出密码(len={len(panel_raw)})")
    if bad:
        raise SystemExit(
            "[config] 致命：" + "；".join(bad)
            + "。常见原因：BOM、键名大小写、值是占位符但没写成 <...>。"
            "已拒绝启动——解析失败不许静默跳过比对。"
        )
    if local and panel and local != panel:
        raise SystemExit(
            "[config] 致命：.env 的 ZHISHU_DSN 与面板 settings.json 的 zhishuDsn 口令不一致 "
            f"(env_len={len(local)} panel_len={len(panel)})。同一凭据存在两份副本，"
            "改一处另一处会静默用旧值；请先收口到 .secrets 再启动。"
        )


_check_credential_copies()
HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "41012"))

# 「悄悄回退到别的库」这类事故的前提是没人看得出它从哪来——所以启动就报一行，永不含值。
MEM_DSN_SOURCE = (
    "env-file" if ("MEM_DSN" in _DECLARED_KEYS and os.getenv("MEM_DSN"))
    else "process-env" if os.getenv("MEM_DSN")
    else "panel" if _setting("memDsn")
    else "default"
)
print(f"[config] MEM_DSN source={MEM_DSN_SOURCE} env_file={_ENV_FILE.name}", flush=True)
DEFAULT_USER = _value("MEM_DEFAULT_USER", "memDefaultUser", "owner")
_KEY_FLAG = os.getenv("MEM_REQUIRE_KEY")
if _KEY_FLAG is None:
    _panel_require = _setting("memRequireKey")
    _KEY_FLAG = "1" if _panel_require is True else "0"
REQUIRE_KEY = _KEY_FLAG == "1"

# 2026-11-26 定（当天真事故：.env 被写成 HOST=0.0.0.0 且 MEM_REQUIRE_KEY=0，
# 同网段任何机器都能无鉴权读整个记忆库）。fail-closed：默认只绑本机；
# 要绑非本机地址，必须「MEM_ALLOW_REMOTE_BIND=1」和「REQUIRE_KEY 打开」两条同时满足，
# 否则直接退出——宁可服务起不来，也不能悄悄把库暴露出去。
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "localhost.localdomain"}
# 容器场景（2026-11-26 起）：容器内必须听 0.0.0.0，才能被同一 compose 网络的
# nginx / 宿主发布端口访问；此时 127.0.0.1 只是容器自己的回环，不是宿主回环。
# 真正的暴露面在 compose 的 ports（只绑 127.0.0.1），所以这里要求
# MEM_ALLOW_REMOTE_BIND=1 与 MEM_BIND_IN_CONTAINER=1 两条同时成立才放行，
# 且照样打 WARN —— 放行不等于悄悄放行。
_IN_CONTAINER = os.getenv("MEM_BIND_IN_CONTAINER", "").strip() == "1"
if HOST not in _LOCAL_HOSTS:
    _allow_remote = os.getenv("MEM_ALLOW_REMOTE_BIND", "").strip() == "1"
    if not (_allow_remote and (REQUIRE_KEY or _IN_CONTAINER)):
        raise SystemExit(
            f"[config] 致命：HOST={HOST} 不是本机地址。对外绑定必须同时满足 "
            f"MEM_ALLOW_REMOTE_BIND=1 且 MEM_REQUIRE_KEY=1"
            f"（容器内可改用 MEM_BIND_IN_CONTAINER=1，暴露面由 compose 的 ports 收口）"
            f"（当前 allow_remote={_allow_remote} require_key={REQUIRE_KEY} "
            f"in_container={_IN_CONTAINER}）。"
            "已拒绝启动：不要把记忆库裸暴露到网络。"
        )
    print(
        f"[config] WARN 非回环绑定 HOST={HOST} 已显式放行"
        f"（require_key={REQUIRE_KEY} in_container={_IN_CONTAINER}）",
        flush=True,
    )
# 对外可见的运行形态（2026-11-27 定）：容器内 0.0.0.0 不等于对外裸绑，
# 真正的暴露面由 compose 的 ports 决定（这里只发布到 127.0.0.1）。
# /health 必须把「听在哪」和「露在哪」分开报，否则按 bind 判死的监控会把
# healthy 的容器误报成裸绑（11-26 事故后那条红线只针对宿主直绑）。
BIND_IN_CONTAINER = _IN_CONTAINER
CONTAINER_NAME = os.getenv("MEM_CONTAINER_NAME", "").strip()
IMAGE_TAG = os.getenv("MEM_IMAGE_TAG", "").strip()
# 实例身份：prod（线上库）/ local-dev（本地库）。出现在 /health、启动日志、控制台页头，
# 为的是两个实例并存时一眼能看出「我现在连的是哪个库」。
SERVICE_ENV = _value("DSH_ENV", "memEnv", "prod")
# 库标识（不含密码），只用来显示，例：127.0.0.1:41023/mem
DB_LABEL = _value("MEM_DB_LABEL", "memDbLabel", "")

# 文件型存储（audit / observations / issues）的根目录：默认 <repo>/data。
# 面板里的「文件型存储目录」对应 MEM_DATA_DIR；两个实例可以指到同一份数据。
_DATA_DIR = os.getenv("MEM_DATA_DIR") or str(_setting("memDataDir") or "")
DATA_DIR = Path(_DATA_DIR) if _DATA_DIR else BASE / "data"

# 审核令牌：/admin/review、/admin/supersede 用（原 .env 的 MEM_REVIEW_TOKEN）。
REVIEW_TOKEN = os.getenv("MEM_REVIEW_TOKEN") or str(_setting("memReviewToken") or "")
