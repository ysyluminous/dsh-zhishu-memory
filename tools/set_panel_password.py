"""配管理面登录的口令与会话密钥：`python tools/set_panel_password.py`（2026-11-28）。

规矩（2026-11-26 定的凭据口径）：口令**只在终端里输**，写进 `docker/.env` 的
是 PBKDF2 哈希，明文口令不进聊天、不进文档、不进代码、不进 git，终端也不回显。

它只动四个键，其它行原样保留：
  PANEL_AUTH_USER        登录账号（默认 owner）
  PANEL_AUTH_HASH        pbkdf2$迭代数$盐$哈希   ← 口令的存储形态
  PANEL_AUTH_SECRET      会话签名密钥（随机 32 字节，改一次全部会话失效）
  PANEL_SESSION_HOURS    会话时长（默认 12）

用法：
  python tools/set_panel_password.py                 交互式设口令（getpass 不回显）
  python tools/set_panel_password.py --check         只报「配没配 + 长度」，绝不打印值
  python tools/set_panel_password.py --rotate-secret 换会话密钥（等同把所有人踢下线）
  python tools/set_panel_password.py --user ops      改登录账号

改完要重启 41012 才生效：docker compose -f docker/compose.yml up -d --build app
"""
from __future__ import annotations

import argparse
import getpass
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.console_auth import make_hash  # noqa: E402  （哈希算法只有一处，工具与服务必须同一套）

ENV_PATH = Path(__file__).resolve().parents[1] / "docker" / ".env"
KEYS = ("PANEL_AUTH_USER", "PANEL_AUTH_HASH", "PANEL_AUTH_SECRET", "PANEL_SESSION_HOURS")


def read_lines(path: Path) -> tuple[list[str], str]:
    """按 utf-8-sig 读（BOM 是这台机器上真实踩过的坑），并记住原换行式写回去。"""
    text = path.read_text(encoding="utf-8-sig")
    nl = "\r\n" if "\r\n" in text else "\n"
    return text.splitlines(), nl


def upsert(lines: list[str], updates: dict[str, str]) -> list[str]:
    """键存在就替换那一行，不存在就追加到末尾；注释与别的键一律不动。"""
    out = list(lines)
    done = set()
    for i, line in enumerate(out):
        if "=" not in line or line.strip().startswith("#"):
            continue
        key = line.split("=", 1)[0].strip()
        if key in updates:
            out[i] = f"{key}={updates[key]}"
            done.add(key)
    for key, val in updates.items():
        if key not in done:
            out.append(f"{key}={val}")
    return out


def env_pairs(lines: list[str]) -> dict[str, str]:
    """把 env 文件读成键值对。只用于自报「配没配 + 长度」，值不参与打印。"""
    out: dict[str, str] = {}
    for line in lines:
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def report(path: Path, pairs: dict[str, str]) -> None:
    """自报只看 docker/.env 里的键，绝不打印值。运行时生效状态看容器 env 与页面自报。"""
    h, sec, tok = pairs.get("PANEL_AUTH_HASH", ""), pairs.get("PANEL_AUTH_SECRET", ""), pairs.get("MEM_REVIEW_TOKEN", "")
    print(f"[panel-auth] env 文件：{path}")
    print(
        "[panel-auth] 口令哈希 "
        f"{'已配' if h else '未配'}(len={len(h)}) / "
        f"会话密钥 {'已配' if sec else '未配'}(len={len(sec)}) / "
        f"写令牌 {'已配' if tok else '未配'}(len={len(tok)})"
    )
    print(
        f"[panel-auth] 账号 {pairs.get('PANEL_AUTH_USER') or 'owner（默认）'}；"
        f"会话 {pairs.get('PANEL_SESSION_HOURS') or '12（默认）'}h；"
        f"PANEL_ALLOW_REMOTE={pairs.get('PANEL_ALLOW_REMOTE') or '0（默认）'}；"
        f"PANEL_SECURE_COOKIE={pairs.get('PANEL_SECURE_COOKIE') or '0（默认）'}"
    )
    print("[panel-auth] 值只存在这个文件里，本命令永不打印。")


def main() -> int:
    ap = argparse.ArgumentParser(description="配 41013 管理面的登录口令与会话密钥")
    ap.add_argument("--check", action="store_true", help="只看配没配，不改文件")
    ap.add_argument("--rotate-secret", action="store_true", help="换会话签名密钥（全部会话立即失效）")
    ap.add_argument("--user", default="", help="改登录账号（默认 owner）")
    ap.add_argument("--hours", default="", help="改会话时长（小时）")
    args = ap.parse_args()

    if not ENV_PATH.exists():
        print(f"[panel-auth] 找不到 {ENV_PATH}；这个工具只配本机 docker 栈的 env 文件。")
        return 2

    lines, nl = read_lines(ENV_PATH)
    updates: dict[str, str] = {}

    if args.user.strip():
        updates["PANEL_AUTH_USER"] = args.user.strip()
    if args.hours.strip():
        if not args.hours.strip().isdigit():
            print("[panel-auth] --hours 要是整数（小时）")
            return 2
        updates["PANEL_SESSION_HOURS"] = args.hours.strip()
    if args.rotate_secret:
        updates["PANEL_AUTH_SECRET"] = secrets.token_hex(32)
        print("[panel-auth] 已换新会话密钥：所有人的登录会话立即失效（口令不变）。")

    if not args.check:
        try:
            pw1 = getpass.getpass("设管理面口令（不回显）: ")
            pw2 = getpass.getpass("再输一次确认: ")
        except EOFError:
            print("[panel-auth] 这个命令要真人终端输入口令（getpass）。非交互环境请手工把 PANEL_AUTH_HASH / PANEL_AUTH_SECRET 写进 docker/.env。")
            return 3
        if len(pw1) < 12:
            print("[panel-auth] 口令少于 12 位，拒绝写入——管理面以后可能出本机，短口令等于没锁。")
            return 2
        if pw1 != pw2:
            print("[panel-auth] 两次输入不一致，未改动任何文件。")
            return 2
        updates["PANEL_AUTH_HASH"] = make_hash(pw1)
        existing_secret = any(l.strip().startswith("PANEL_AUTH_SECRET=") and l.split("=", 1)[1].strip() for l in lines)
        if not existing_secret:
            updates["PANEL_AUTH_SECRET"] = secrets.token_hex(32)
            print("[panel-auth] 首次配置：已生成会话签名密钥。")

    if updates:
        ENV_PATH.write_text(nl.join(upsert(lines, updates)) + nl, encoding="utf-8")
        print(f"[panel-auth] 已写入 {ENV_PATH.name}：{', '.join(sorted(updates))}（值不打印）")
        print("[panel-auth] 生效要重建 app 容器：docker compose -f docker/compose.yml up -d --build app")

    fresh, _ = read_lines(ENV_PATH)
    report(ENV_PATH, env_pairs(fresh))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
