"""apply_patch.py — 把 flywheel_eval.py 的三处改动打上去（按精确字符串替换，逐处校验）。

为什么不用 patch(1)：Windows 上不一定有 patch，且行尾 CRLF/LF 混用时补丁易失败。
这里每一处都是「找到原串 → 换成新串 → 校验替换次数 = 1」，任何一处失败就整体不动文件。

用法：
    python apply_patch.py --file C:\\Users\\<user>\\.dsh\\bot\\workspace\\scripts\\flywheel_eval.py
    python apply_patch.py --file ... --dry-run     # 只看会改什么，不落盘
"""
from __future__ import annotations

import argparse
import pathlib
import shutil
import sys
import time

EDITS = [
    (
        'h = {"x-client": "flywheel"}',
        'h = {"x-client": "probe:flywheel"}',
        "探针身份（_auth_headers）",
    ),
    (
        'headers = {"content-type": "application/json; charset=utf-8", "x-client": "flywheel"}',
        'headers = {"content-type": "application/json; charset=utf-8", "x-client": "probe:flywheel"}',
        "探针身份（_gate_probe）",
    ),
    (
        '''        "ms": round(gms, 1),
    })
''',
        '''        "ms": round(gms, 1),
    })
    # 2026-11-30 补：空召回要能原样复现，query 字段截断过不能拿来复现
    if not ids:
        gate_rows[-1]["full_query"] = text
''',
        "空召回保留原始 query",
    ),
    (
        '''_write({"summary": summary, "gate_rows": gate_rows, "stability": stab})''',
        '''# 2026-11-30 补：空召回抽 ≤5 条复现 + 当轮索引快照（技术副总交，审计线落地）
try:
    from flywheel_repro import attach_repro
    summary["empty_repro"] = attach_repro(gate_rows, BASE)
except Exception as _e:
    summary["empty_repro"] = {"error": "%s: %s" % (type(_e).__name__, _e)}

_write({"summary": summary, "gate_rows": gate_rows, "stability": stab})''',
        "收尾挂复现",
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
        if n == 0 and new.strip() and new in text:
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
    print("下一步：python scripts/flywheel_eval.py --probe-only  验证 x-client=probe:flywheel")
    return 0


if __name__ == "__main__":
    sys.exit(main())
