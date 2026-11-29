"""清 JSONL 语料里的非 UTF-8 坏字节（WO-F1）。2026-11-28。

背景：`data/issues/issues.jsonl` 末尾有 293 字节并发写入插进来的非 UTF-8 数据
（pos 3486273 = 0x9a），`read_text(encoding="utf-8")` 直接抛 UnicodeDecodeError，
后果是 remember 的 issue.ok=false。

做法：整本逐行验「能按 UTF-8 解码 + 能 json.loads」；不合格的行不丢，原样搬进
`<file>.corrupt-<ts>.bin` 隔离文件（取证用），语料本体只留合法行；原文件整本先备份
`<file>.bak-<ts>`，再原子替换。默认 dry-run，`--apply` 才动文件。

    python tools/fix_jsonl_encoding.py            # 扫语料 issues 目录
    python tools/fix_jsonl_encoding.py --apply
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import DATA_DIR  # 语料真源随 MEM_DATA_DIR / settings 走

DEFAULT_TARGETS = [DATA_DIR / "issues"]


def scan(path: pathlib.Path) -> dict:
    """逐行检查：返回合法行字节 + 不合格行（行号, 原始字节）。"""
    raw = path.read_bytes()
    good: list[bytes] = []
    bad: list[tuple[int, bytes]] = []
    for idx, line in enumerate(raw.split(b"\n"), 1):
        if not line.strip():
            continue
        try:
            json.loads(line.decode("utf-8"))
            good.append(line)
        except Exception:
            bad.append((idx, line))
    return {"path": path, "size": len(raw), "good": good, "bad": bad}


def fix(path: pathlib.Path, apply_changes: bool) -> dict:
    info = scan(path)
    out = {"file": str(path), "size": info["size"], "good_lines": len(info["good"]),
           "bad_lines": len(info["bad"]), "applied": False}
    if not info["bad"]:
        return out

    ts = time.strftime("%Y%m%d-%H%M%S")
    quarantine = path.with_name(f"{path.name}.corrupt-{ts}.bin")
    cleaned = b"\n".join(info["good"]) + b"\n"
    out.update({"quarantine": quarantine.name, "cleaned_size": len(cleaned),
                "first_bad_line": info["bad"][0][0]})

    if not apply_changes:
        return out

    backup = path.with_name(f"{path.name}.bak-{ts}")
    backup.write_bytes(path.read_bytes())
    quarantine.write_bytes(b"".join(line + b"\n" for _, line in info["bad"]))
    tmp = path.with_name(f"{path.name}.tmp-{ts}")
    tmp.write_bytes(cleaned)
    tmp.replace(path)
    out.update({"applied": True, "backup": backup.name})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("dirs", nargs="*", help="要扫描的目录，默认语料 issues 目录")
    args = ap.parse_args()
    dirs = [pathlib.Path(d) for d in args.dirs] if args.dirs else DEFAULT_TARGETS

    report = [fix(p, args.apply) for d in dirs for p in sorted(d.glob("*.jsonl"))]
    print(json.dumps({"apply": args.apply, "files": report}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
