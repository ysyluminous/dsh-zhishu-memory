"""鉴权事件自测：client 字段、证据枚举、三种 kind 是否都落行。

只写临时文件 logs/auth-events.selftest.jsonl，用完删掉，不污染当天真日志。
用法：python tools/selftest_auth_events.py [--key <从 .secrets 读，不打印>]
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
os.chdir(REPO)

from app import service  # noqa: E402

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", default="")
    args = ap.parse_args()

    tmp = REPO / "logs" / "auth-events.selftest.jsonl"
    if tmp.exists():
        tmp.unlink()
    original = service._AUTH_LOG
    service._AUTH_LOG = tmp
    problems: list[str] = []
    try:
        # ① 不带 key（开关关着 → off）
        service.resolve_user(None, client="selftest-nokey")

        # ② 非枚举证据必须直接 FAIL
        try:
            service._auth_bump("no_key", evidence="bogus", client="selftest")
            problems.append("非枚举 auth_evidence 没有抛 ValueError")
        except ValueError:
            print("OK 非枚举 evidence → ValueError")

        # ③ 错 key（→ bad_key/unknown）
        service.resolve_user("not-a-real-key", client="selftest-badkey")

        # ④ 真 key（可选，有就给 with_key/key 一条实测）
        if args.key:
            user = service.resolve_user(args.key, client="selftest-withkey")
            print("with_key 解析:", "OK" if user else "FAIL 解析不到用户")

        rows = [json.loads(line) for line in tmp.read_text(encoding="utf-8").splitlines() if line.strip()]
        for row in rows:
            print(json.dumps({k: row.get(k) for k in ("kind", "auth_evidence", "client", "key_id")},
                             ensure_ascii=False))

        kinds = [row.get("kind") for row in rows]
        clients = {row.get("kind"): row.get("client") for row in rows}
        if "no_key" not in kinds:
            problems.append("没有 no_key 行")
        if clients.get("no_key") != "selftest-nokey":
            problems.append("no_key 行的 client 没带上")
        if "bad_key" not in kinds:
            problems.append("没有 bad_key 行")
        if clients.get("bad_key") != "selftest-badkey":
            problems.append("bad_key 行的 client 没带上")
        if args.key and "with_key" not in kinds:
            problems.append("没有 with_key 行")
        if args.key and clients.get("with_key") != "selftest-withkey":
            problems.append("with_key 行的 client 没带上")
        if any(row.get("auth_evidence") not in ("key", "off", "unknown") for row in rows):
            problems.append("出现了枚举外的 auth_evidence")
    finally:
        service._AUTH_LOG = original
        tmp.unlink(missing_ok=True)

    if problems:
        print("VERDICT FAIL " + "；".join(problems))
        return 1
    print("VERDICT PASS client/evidence 三态都对，临时文件已删")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
