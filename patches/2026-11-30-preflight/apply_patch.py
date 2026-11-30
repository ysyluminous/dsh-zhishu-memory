"""apply_patch.py — preflight_41012.py 只改 x-client（2026-11-30，技术副总交审计线跑）。

目标：C:\\Users\\<user>\\.dsh\\bot\\workspace\\scripts\\preflight_41012.py（8341 B）
只改 **x-client**：`preflight` → `probe:preflight`（2 处）。**不动超时、不动取数逻辑、不动判定**。
理由（ 2026-11-30 第 4 条）：探针和真实调用方同名，翻 REQUIRE_KEY=1 时会把
「故意不带 key 的探针」误判成「漏带 key 的真实调用方」。preflight 是验收前置探针，
改坏了会把「环境不对」和「探针不对」混起来，所以这里只改身份字符串。

用法：
    python apply_patch.py --file C:\\...\\scripts\\preflight_41012.py --dry-run
    python apply_patch.py --file C:\\...\\scripts\\preflight_41012.py
"""
from __future__ import annotations

import argparse
import pathlib
import shutil
import sys
import time

EDITS = [
    (
        'headers = {"Content-Type": "application/json; charset=utf-8", "x-client": "preflight"}',
        'headers = {"Content-Type": "application/json; charset=utf-8", "x-client": "probe:preflight"}',
        "x-client (POST probe)",
    ),
    (
        'headers = {"x-client": "preflight"}',
        'headers = {"x-client": "probe:preflight"}',
        "x-client (GET probe)",
    ),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    p = pathlib.Path(args.file)
    if not p.exists():
        print(f"文件不存在：{p}", file=sys.stderr)
        return 2
    text = p.read_text(encoding="utf-8")

    planned = []
    for old, new, label in EDITS:
        n = text.count(old)
        if n == 0 and new in text:
            print(f"[SKIP] 已打过：{label}")
            continue
        if n != 1:
            print(f"[FAIL] {label}：匹配 {n} 次（要 1 次），整体不动", file=sys.stderr)
            return 3
        text = text.replace(old, new, 1)
        planned.append(label)
        print(f"[OK] {label}")

    if not planned:
        print("没有需要改的地方（补丁已全部到位）")
        return 0
    if args.dry_run:
        print(f"[dry-run] 会改动 {len(planned)} 处，未落盘")
        return 0

    backup = p.with_suffix(p.suffix + time.strftime(".bak-%Y%m%d-%H%M%S"))
    shutil.copy2(p, backup)
    p.write_text(text, encoding="utf-8")
    print(f"已写入 {p}（备份 {backup.name}），共 {len(planned)} 处")
    print("下一步：python scripts/preflight_41012.py  然后看 data/audit/preflight-41012.jsonl 末行的 x-client")
    return 0


if __name__ == "__main__":
    sys.exit(main())
