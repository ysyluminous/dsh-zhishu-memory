"""重载 DSH 宿主后 5 分钟内要跑的四条复测（2026-11-27 定）。

判据（全部真打 HTTP，不读配置文件推断）：
  1. 带 key 打 /gate        → 200
  2. 带 key 打 /remember    → 200（写一条 selftest，标题带时间戳，可事后查）
  3. 带 key 打 /context/plan → 200
  4. 不带 key               → 期望值（开关 0 时 200；翻成 1 后必须 401，用 --expect-no-key 指定）
  5. 带错 key               → 401
  6. client 字段：最近 N 分钟 auth-events 里出现 client=dsh-bridge（证明是桥在带 key，不是别的脚本）

key 来源：默认读 ~/.dsh/zhishu-memory/settings.json 的 apiKey（重载后桥用的就是它）；
也可以用 --key-file 指定 .secrets 下的文件。**值永不打印，只打长度。**

用法：
    python tools/post_reload_check.py                     # 开关仍 0
    python tools/post_reload_check.py --expect-no-key 401 # 翻开关后
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time
import urllib.error
import urllib.request

BASE_URL = "http://127.0.0.1:41012"
SETTINGS = pathlib.Path.home() / ".dsh" / "zhishu-memory" / "settings.json"
AUTH_EVENTS = pathlib.Path(__file__).resolve().parents[1] / "logs" / "auth-events.jsonl"


def http(method: str, path: str, body: dict | None = None, key: str = "", client: str = "post-reload-check") -> tuple[int, str]:
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(f"{BASE_URL}{path}", data=data, method=method)
    req.add_header("content-type", "application/json; charset=utf-8")
    req.add_header("x-client", client)
    if key:
        req.add_header("x-api-key", key)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, resp.read(400).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(400).decode("utf-8", "replace")
    except Exception as exc:  # 连接失败也要给出状态，不吞
        return 0, f"connect error: {exc}"


def load_key(args) -> tuple[str, str]:
    if args.key_file:
        return pathlib.Path(args.key_file).read_text(encoding="utf-8").strip(), args.key_file
    if SETTINGS.exists():
        data = json.loads(SETTINGS.read_text(encoding="utf-8-sig"))
        return str(data.get("apiKey") or "").strip(), f"{SETTINGS}#apiKey"
    return "", "none"


def recent_bridge_client(minutes: int, after_ts: str = "") -> tuple[int, str]:
    """最近窗口内 client=dsh-bridge 的鉴权行数，以及其中最新一条的时间。

    ⚠ 只认 client=dsh-bridge：本脚本自己的所有请求都带 x-client=post-reload-check，
    所以不会被算进来。但**别人**用同一把 key、同一 client 名做过的测试会算进来——
    正式验收时请用 --after-ts 传重载时刻，把范围锁死在「重载之后」。
    """
    if not AUTH_EVENTS.exists():
        return -1, ""
    cutoff = time.time() - minutes * 60
    if after_ts:
        try:
            cutoff = time.mktime(time.strptime(after_ts, "%Y-%m-%dT%H:%M:%S"))
        except ValueError:
            pass
    hits = 0
    newest = ""
    with AUTH_EVENTS.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"client": "dsh-bridge"' not in line:
                continue
            try:
                ts = json.loads(line)["ts"]
                when = time.mktime(time.strptime(ts, "%Y-%m-%dT%H:%M:%S"))
            except Exception:
                continue
            if when >= cutoff:
                hits += 1
                newest = ts
    return hits, newest


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--key-file", default="")
    ap.add_argument("--expect-no-key", type=int, default=200)
    ap.add_argument("--client-window-min", type=int, default=10)
    ap.add_argument("--after-ts", default="", help="只看这个时刻之后（形如 2026-11-27T21:30:00）")
    ap.add_argument("--skip-write", action="store_true", help="不写 remember（只读复测）")
    args = ap.parse_args()

    key, source = load_key(args)
    print(f"[key] source={source} len={len(key)}（值不打印）")
    problems: list[str] = []
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S")

    code, body = http("POST", "/gate", {"query": "post-reload selftest gate"}, key)
    print(f"[1/6 gate]        {code} {body[:120]}")
    if code != 200:
        problems.append(f"gate 期望 200，实际 {code}")

    if args.skip_write:
        print("[2/6 remember]    SKIP（--skip-write）")
    else:
        code, body = http("POST", "/remember", {
            "text": f"重载后复测：带 key 的 /remember 通了（{stamp}）",
            "kind": "note", "title": f"post-reload selftest {stamp}", "topics": "selfcheck",
        }, key)
        print(f"[2/6 remember]    {code} {body[:120]}")
        if code != 200:
            problems.append(f"remember 期望 200，实际 {code}")

    code, body = http("POST", "/context/plan", {
        "messages": [{"role": "user", "content": "post-reload selftest context"}],
        "budget_tokens": 8000,
    }, key)
    print(f"[3/6 ctx/plan]    {code} {body[:120]}")
    if code != 200:
        problems.append(f"context/plan 期望 200，实际 {code}")

    code, body = http("POST", "/gate", {"query": "post-reload selftest no key"}, "")
    print(f"[4/6 不带 key]    {code}（期望 {args.expect_no_key}）")
    if code != args.expect_no_key:
        problems.append(f"不带 key 期望 {args.expect_no_key}，实际 {code}")

    code, body = http("POST", "/gate", {"query": "post-reload selftest bad key"}, "zm_definitely_wrong_key")
    print(f"[5/6 错 key]      {code}（期望 401）")
    if code != 401:
        problems.append(f"错 key 期望 401，实际 {code}")

    hits, newest = recent_bridge_client(args.client_window_min, args.after_ts)
    print(f"[6/6 client]      client=dsh-bridge 行数 = {hits}（窗口={args.after_ts or str(args.client_window_min)+" 分钟"}，最新={newest or "-"}）")
    if hits <= 0:
        problems.append("最近窗口内没有 client=dsh-bridge 的鉴权行（桥可能没带 x-client/没重载）")

    if problems:
        print("VERDICT FAIL " + "；".join(problems))
        return 1
    print("VERDICT PASS 五向都符合预期，且桥的 client 已落库")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
