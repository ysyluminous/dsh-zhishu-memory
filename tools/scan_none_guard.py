"""None/类型隐患扫描器 v2（2026-11-30）。

v1 的教训：只扫「长得像」的行就报「真隐患」，把 task_board.py:343 这种
外层已有 try/except 的行也派了出去，浪费了两条线一轮时间。v2 加上下文校验层：

  真隐患（未捕获）        —— 无 try/except、无 `or 0` / `is not None` 守卫
  误报（有捕获或守卫）    —— 上方 10 行内有 try、下方 10 行内有 except；
                            或同行附近有 `or 0` / `is not None` / 显式 None 分支
  误报（len 作用于推导式）—— len({... for ...}) / len([... for ...])，不是 dict 取值

三种模式：
  int(<x>.get(...))      dict 取值直接转 int
  len(<x>.get(...))      dict 取值直接取 len
  <x>.get(...) > / <     直接拿 dict 取值比较大小

自检：先用 3 条注入样本验证分类器（--selftest），通过才扫全库。

用法：
  python tools/scan_none_guard.py --selftest
  python tools/scan_none_guard.py            # 扫 app/ + tools/ + dsh-plugin/
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import tokenize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PATTERNS = [
    ("int(get)", re.compile(r"\bint\(\s*[A-Za-z_][\w.]*\.get\s*\(")),
    ("len(get)", re.compile(r"\blen\(\s*[A-Za-z_][\w.]*\.get\s*\(")),
    ("get_compare", re.compile(r"\b[A-Za-z_][\w.]*\.get\s*\([^()]*\)\s*(?:>|<|>=|<=)")),
    # len({...}) / len([...])：只有带 for 的推导式才算「误报·推导式」
    ("len_literal", re.compile(r"\blen\(\s*[\{\[]")),
]
EXCEPT_RE = re.compile(r"^\s*except\b[^:]*:\s*$")
# 守卫：`or <字面量/默认>`、`is not None` / `is None`、`None if ...`。
# 只在**当前行**判定——v2 首版用 ±2 行窗口，结果 395 行的 `or 0` 把 394 行也盖上，
# 把 task_board 那三行标成了「有守卫」，实际是 393 的 try/except 在保护。
GUARD_RE = re.compile(r"\bor\s+\S|\bis\s+not\s+None\b|\bis\s+None\b|\bNone\s+if\b")
# 查询参数来源：HTTP query 参数永远是**字符串**，`or 500` 对 "abc" 无效，
# 所以这种上下文里的 `or N` 不算守卫（d36c012 修的就是这一类）。
STR_PARAM_RE = re.compile(r"query_params|request\.args|\.query\.get|\bargs\s*=\s*request")


def strip_strings_py(path: str) -> list[str] | None:
    """返回按行切好的源码，字符串与注释抹成等长空格（保留行号与缩进）。"""
    try:
        src = open(path, encoding="utf-8-sig").read()
    except Exception:
        return None
    lines = src.splitlines()
    out = [list(line) for line in lines]
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            # Python 3.12+ 的 f-string 会被拆成 FSTRING_START/MIDDLE/END，
            # 只抹 STRING 会漏掉 FSTRING_MIDDLE —— 字符串里的 `int(` 会混进扫描。
            if tok.type not in (tokenize.STRING, tokenize.COMMENT,
                                getattr(tokenize, "FSTRING_MIDDLE", -1)):
                continue
            (sr, sc), (er, ec) = tok.start, tok.end
            for r in range(sr, er + 1):
                if r - 1 >= len(out):
                    continue
                line = out[r - 1]
                a = sc if r == sr else 0
                b = ec if r == er else len(line)
                for i in range(a, min(b, len(line))):
                    line[i] = " "
    except (tokenize.TokenError, IndentationError):
        return lines
    return ["".join(x) for x in out]


def strip_strings_js(path: str) -> list[str] | None:
    """JS：粗糙但够用——把 "..." / '...' / `...` / // 注释抹掉。"""
    try:
        src = open(path, encoding="utf-8-sig").read()
    except Exception:
        return None
    src = re.sub(r"//[^\n]*", lambda m: " " * len(m.group(0)), src)
    src = re.sub(r"/\*[\s\S]*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), src)
    src = re.sub(r"\"(?:\\.|[^\"\\])*\"", lambda m: " " * len(m.group(0)), src)
    src = re.sub(r"'(?:\\.|[^'\\])*'", lambda m: " " * len(m.group(0)), src)
    src = re.sub(r"`(?:\\.|[^`\\])*`", lambda m: " " * len(m.group(0)), src)
    return src.splitlines()


def is_string_param_context(lines: list[str], idx: int) -> bool:
    """当前行往上 30 行内出现 request.query_params / request.args → 参数是字符串。"""
    blob = "\n".join(lines[max(0, idx - 30): idx + 1])
    return bool(STR_PARAM_RE.search(blob))


def classify(lines: list[str], idx: int) -> str:
    """idx 为 0-based 行号。优先级：推导式 → try/except → 守卫 → 真隐患。"""
    line = lines[idx]
    # 1) len 作用于推导式/字面量
    if re.search(r"\blen\(\s*[\{\[]", line) and re.search(r"\bfor\b", line):
        return "false_positive_comprehension"
    # 2) try/except 优先于守卫：有捕获就是最强证据
    before = lines[max(0, idx - 10): idx + 1]
    after = lines[idx: idx + 11]
    if any(re.match(r"^\s*try\s*:", x) for x in before) and any(EXCEPT_RE.match(x) for x in after):
        return "false_positive_try"
    # 3) 守卫只认当前行
    if GUARD_RE.search(line):
        # 字符串型 query 参数里的 `or N` 不是守卫（"abc" 仍是 "abc"）
        if is_string_param_context(lines, idx) and re.search(r"\bor\s+(\d+|0\.0)\b", line):
            return "real"
        return "false_positive_guard"
    return "real"


def scan_file(path: str) -> list[dict]:
    ext = os.path.splitext(path)[1].lower()
    lines = strip_strings_js(path) if ext in (".js", ".mjs", ".cjs") else strip_strings_py(path)
    if lines is None:
        return []
    hits = []
    for i, line in enumerate(lines):
        for label, pat in PATTERNS:
            if pat.search(line):
                cls = classify(lines, i)
                # len([...]) 不带推导式是正常写法，不算隐患，也不进报告
                if label == "len_literal" and cls != "false_positive_comprehension":
                    break
                hits.append({
                    "file": os.path.relpath(path, ROOT).replace("\\", "/"),
                    "line": i + 1,
                    "pattern": label,
                    "code": line.strip()[:160],
                    "class": cls,
                })
                break
    return hits


def iter_files():
    for base in ("app", "tools", "dsh-plugin"):
        d = os.path.join(ROOT, base)
        if not os.path.isdir(d):
            continue
        for dirpath, dirnames, filenames in os.walk(d):
            dirnames[:] = [x for x in dirnames if x not in (".git", "__pycache__", "node_modules", ".cache")]
            for fn in filenames:
                if fn.endswith((".py", ".js", ".mjs", ".cjs")):
                    yield os.path.join(dirpath, fn)


def selftest() -> bool:
    cases = [
        # 真隐患
        (["def f(b):", "    return int(b.get('id'))", ""], 1, "real"),
        # 有守卫
        (["def f(b):", "    return int(b.get('id') or 0)", ""], 1, "false_positive_guard"),
        # 有 try/except
        (["def f(b):", "    try:", "        return int(b.get('id'))",
          "    except (TypeError, ValueError):", "        return 0", ""], 2, "false_positive_try"),
        # 推导式
        (["def f(a):", "    return len({x.get('id') for x in a})", ""], 1, "false_positive_comprehension"),
        # 字符串型 query 参数：`or 500` 不是守卫，真隐患
        (["def f(request):", "    p = request.query_params",
          "    return int(p.get('limit') or 500)", ""], 2, "real"),
        # 同一处但被 try/except 包住：误报·有捕获
        (["def f(request):", "    p = request.query_params", "    try:",
          "        return int(p.get('limit') or 500)",
          "    except (TypeError, ValueError):", "        return 0", ""], 3, "false_positive_try"),
        # 跨行污染回归：394 行的 or 500，不能被 395 行的 or 0 盖上
        (["def f(request):", "    p = request.query_params", "    try:",
          "        limit = int(p.get('limit') or 500)",
          "        offset = int(p.get('offset') or 0)",
          "    except (TypeError, ValueError):", "        return 0", ""], 3, "false_positive_try"),
        # 字符串里的 int( 不该被扫到（由 strip 负责，这里测正则本身）
    ]
    ok = True
    for lines, idx, expect in cases:
        got = classify(lines, idx)
        flag = "OK " if got == expect else "FAIL"
        if got != expect:
            ok = False
        print(f"  [{flag}] expect={expect:32s} got={got:32s} | {lines[idx].strip()}")
    return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out", default="", help="把报告写成 UTF-8 文件（控制台中文乱码时用）")
    args = ap.parse_args()

    if args.selftest:
        print("== 分类器自检 ==")
        ok = selftest()
        print("selfcheck_pass =", ok)
        return 0 if ok else 1

    hits = []
    for p in iter_files():
        hits.extend(scan_file(p))

    buckets: dict[str, list[dict]] = {}
    for h in hits:
        buckets.setdefault(h["class"], []).append(h)

    names = {
        "real": "真隐患（未捕获）",
        "false_positive_guard": "误报（有守卫）",
        "false_positive_try": "误报（有捕获）",
        "false_positive_comprehension": "误报（len 作用于推导式）",
    }
    buf: list[str] = []
    buf.append("扫描文件集：app/ tools/ dsh-plugin/（py+js）")
    buf.append("命中 %d 处\n" % len(hits))
    for k in ("real", "false_positive_try", "false_positive_guard", "false_positive_comprehension"):
        rows = buckets.get(k, [])
        buf.append("== %s：%d 处 ==" % (names[k], len(rows)))
        for h in rows:
            buf.append("  %s:%d  [%s]  %s" % (h["file"], h["line"], h["pattern"], h["code"]))
        buf.append("")
    report = "\n".join(buf)
    print(report)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(report)
            f.write("\n")
            if args.json:
                f.write(json.dumps(hits, ensure_ascii=False, indent=1))
    elif args.json:
        print(json.dumps(hits, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
