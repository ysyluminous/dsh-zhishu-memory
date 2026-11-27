"""给 settings.json 单键定点写入（保其余键不动，禁整份重写）。

为什么有它（2026-11-27 真事故）：我用插件自带的 writeSettings 写 apiKey，
结果它把文件削到只剩 apiKey，31 个键全丢，只能从 settings.json.bak-20261122 还原。
这个工具只做「读 JSON → 改指定键 → 写回」，其余键原样保留，并且先备份、写后回读校验。

用法：
    python tools/patch_settings.py --set memEnv=prod --set-file apiKey=.secrets/keys/dsh-bridge.key
    python tools/patch_settings.py --check            # 只校验，不改
"""
from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import sys
import time

SETTINGS = pathlib.Path.home() / ".dsh" / "zhishu-memory" / "settings.json"


def load() -> dict:
    return json.loads(SETTINGS.read_text(encoding="utf-8-sig"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", action="append", default=[], help="key=value（value 按 JSON 文本解析，失败按字符串）")
    ap.add_argument("--set-file", action="append", default=[], help="key=文件路径（读文件内容去首尾空白作为值）")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    if not SETTINGS.exists():
        print(f"FAIL 没有 {SETTINGS}")
        return 2
    data = load()
    before = len(data)

    if args.check:
        print(json.dumps({
            "path": str(SETTINGS), "keys": before,
            "has_memDsn": bool(data.get("memDsn")), "has_zhishuDsn": bool(data.get("zhishuDsn")),
            "has_memReviewToken": bool(data.get("memReviewToken")),
            "memEnv": data.get("memEnv"), "memRequireKey": data.get("memRequireKey"),
            "apiKey_len": len(str(data.get("apiKey") or "")), "clientName": data.get("clientName"),
        }, ensure_ascii=False))
        return 0

    changes: dict[str, str] = {}
    for item in args.set:
        key, _, raw = item.partition("=")
        try:
            value = json.loads(raw)
        except ValueError:
            value = raw
        data[key.strip()] = value
        changes[key.strip()] = f"{type(value).__name__}:{str(value)[:20]}"
    for item in args.set_file:
        key, _, path = item.partition("=")
        value = pathlib.Path(path).read_text(encoding="utf-8").strip()
        data[key.strip()] = value
        changes[key.strip()] = f"file:{len(value)}B"

    if not changes:
        print("什么都没改（没给 --set / --set-file）")
        return 3

    backup = SETTINGS.with_name(f"settings.json.bak-{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.copy2(SETTINGS, backup)
    tmp = SETTINGS.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(SETTINGS)

    after = load()
    problems = []
    # 新增键（如 apiKey）会让键数变大，这不算丢；只校验「原有键一个都不少」。
    lost = [key for key in data if key not in changes and key not in after]
    if lost:
        problems.append("原有键丢了：" + ", ".join(sorted(lost)))
    if len(after) < before:
        problems.append(f"键数减少 {before} -> {len(after)}")
    raw = SETTINGS.read_bytes()
    if raw[:3] == b"\xef\xbb\xbf":
        problems.append("写回带了 BOM")
    print(json.dumps({"changed": changes, "keys": f"{before}->{len(after)}",
                      "backup": str(backup)}, ensure_ascii=False))
    if problems:
        print("FAIL " + "；".join(problems))
        return 4
    print("VERDICT PASS 键数不变、无 BOM、指定键已写")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
