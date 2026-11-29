"""单键定点修改 env 配置文件——禁止整份覆盖式重写。

为什么有这个脚本（2026-11-26 事故）：为了改 DSN，用「读全文→改一处→写回全文」把
`.env` 整份重写了，顺手把 `HOST` 写成了 `0.0.0.0`，服务因此在全网段裸奔 19 小时 34 分。
整份重写的风险差一个数量级：任何一次手滑都会同时改掉你不看的键。

本脚本的硬约束：
  1. 只改 --key 指定的那一个键；文件里其它字节原样保留（含注释、顺序、空行）。
  2. 写前写后各做一次逐键比对，打印「改了哪些键」，多改一个键就拒绝写入。
  3. 校验首字节无 BOM（`EF BB BF`），并强制以 utf-8 无 BOM 写回。
  4. 默认干跑；要真写必须显式 --apply。

用法：
    python tools/edit_env_key.py --file .env --key HOST --value 127.0.0.1          # 干跑
    python tools/edit_env_key.py --file .env --key HOST --value 127.0.0.1 --apply  # 真写
    python tools/edit_env_key.py --file .env --audit                               # 只逐键体检，不写
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

BOM = b"\xef\xbb\xbf"


def parse(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        out[k.strip()] = v.strip()
    return out


def fingerprint(text: str) -> str:
    """只对「键=值」行做指纹，注释与空行变动不算——那些不影响行为。"""
    pairs = parse(text)
    joined = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--key", default="")
    ap.add_argument("--value", default=None)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--audit", action="store_true", help="只逐键体检：BOM、键名、能否解析")
    args = ap.parse_args()

    path = Path(args.file)
    if not path.exists():
        print(f"FATAL 文件不存在：{path}")
        return 2
    raw = path.read_bytes()
    had_bom = raw.startswith(BOM)
    print(f"FILE {path.name} bytes={len(raw)} bom={had_bom}")
    if had_bom:
        print("FATAL 文件带 UTF-8 BOM：先修 BOM（本次不改），拒绝在带 BOM 的文件上改键")
        return 3

    text = raw.decode("utf-8")
    keys = parse(text)
    print(f"KEYS {len(keys)}: {','.join(sorted(keys))}")
    if args.audit:
        print("AUDIT_OK 可解析，无 BOM")
        return 0
    if not args.key:
        print("FATAL 需要 --key（或用 --audit）")
        return 2
    if args.value is None:
        print(f"FATAL 需要 --value（现值长度={len(keys.get(args.key, ''))}）")
        return 2

    lines = text.splitlines(keepends=True)
    hits = 0
    new_lines = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k = stripped.split("=", 1)[0].strip()
            if k == args.key:
                hits += 1
                new_lines.append(f"{args.key}={args.value}\n" if line.endswith("\n") else f"{args.key}={args.value}")
                continue
        new_lines.append(line)
    if hits == 0:
        print(f"FATAL 文件里没有 {args.key} 这一行——不新建键（新建等于又一次改变文件形状）")
        return 4
    if hits > 1:
        print(f"FATAL {args.key} 出现 {hits} 次，歧义，拒绝改")
        return 5

    new_text = "".join(new_lines)
    before = parse(text)
    after = parse(new_text)
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    print(f"CHANGED_KEYS {changed}")
    extra = [k for k in changed if k != args.key]
    if extra:
        print(f"FATAL 除了 {args.key} 还改动了 {extra} —— 拒绝写入（这正是 11-26 事故的形状）")
        return 6
    print(f"TARGET {args.key} old_len={len(before.get(args.key, ''))} new_len={len(args.value)}")
    print(f"FINGERPRINT {fingerprint(text)[:12]} -> {fingerprint(new_text)[:12]}")

    if not args.apply:
        print("DRY_RUN 未写入（加 --apply 才写）")
        return 0

    data = new_text.encode("utf-8")
    if data.startswith(BOM):
        print("FATAL 写回内容带 BOM，拒绝")
        return 7
    path.write_bytes(data)
    check = path.read_bytes()
    ok = (not check.startswith(BOM)) and (parse(check.decode("utf-8")).get(args.key) == args.value) and len(parse(check.decode("utf-8"))) == len(after)
    print(f"APPLIED bytes={len(check)} bom={check.startswith(BOM)} verify={ok}")
    return 0 if ok else 8


if __name__ == "__main__":
    sys.exit(main())
