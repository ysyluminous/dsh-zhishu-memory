#!/usr/bin/env python
"""check_code_drift.py — 「跑着的代码 ≠ 已提交代码」自动可见。

 2026-11-27 批的新机制：每 5 分钟比一次
  ① 容器里跑着的代码指纹：`app.boot.code_fingerprint()`（docker exec 取活的，不读日志）；
  ② git HEAD 里同一批文件（app/*.py + run.py）用**同一算法**算出的指纹；
不一致就是 drift，并给出逐个差异文件。
为什么判据是 HEAD 而不是工作树：工作树是开发现场，天然是脏的；能不能从 git 重建
只取决于「已提交的东西」。工作树脏不脏，是另一个问题（用 code_sha 与工作树比可知）。

2026-12-01 修正（定）：**比较前两侧都做行尾归一（CRLF/CR → LF）**。
病根：工作树文件是 CRLF、git blob 是 LF，把工作树 cp 进容器后逐字节 sha256 必然不同——
当天报的 19 个 diff 里 12 个是换行假阳性，真内容差异只有 7 个。
现在输出两栏：`diff_files`（真内容差异）进 drift 事件，`eol_only_files`（只有行尾不同）
只记录、不算 drift。

输出：单行 JSON 到 stdout，采集器负责加 ts 落盘（保持一个写者、一种格式）。
    {"status":"same|drift|unknown","container_sha":"…","git_sha":"…","head":"4959b20",
     "container":"zhishu-mem-app","image":"…","files":31,"diff_files":[…],"eol_only_files":[…],"error":""}

退出码：0 = 检查执行成功（不论是 same 还是 drift）；2 = 检查本身跑不动（unknown）。
这样采集器不会把「查不动」误记成「一致」——否认性结论要先交观测面。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys

# 与 app/boot.py::code_fingerprint 保持完全一致的**文件集合**口径：
#   sorted(app/*.py 的 basename) 依次 update(name, len(bytes), bytes)，最后追加 run.py。
# 区别只在 2026-12-01 起比较前做行尾归一，见模块 docstring。
APP_PREFIX = "app/"
RUN_PY = "run.py"


def _git(repo: str, *args: str) -> bytes:
    out = subprocess.run(
        ["git", "-C", repo, *args],
        capture_output=True,
        check=False,
    )
    if out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {out.stderr.decode('utf-8', 'replace').strip()}")
    return out.stdout


def _norm_eol(data: bytes) -> bytes:
    """行尾归一：CRLF / CR → LF。两侧用同一函数，换行风格不再影响指纹。"""
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def head_basenames(repo: str, rev: str = "HEAD") -> tuple[list[str], bool]:
    """指定版本里 app/ 下的一级 *.py（按文件名排序）+ 是否存在 run.py。"""
    names: list[str] = []
    for line in _git(repo, "ls-tree", "--name-only", rev, APP_PREFIX).decode("utf-8", "replace").splitlines():
        line = line.strip()
        if not line.startswith(APP_PREFIX):
            continue
        rest = line[len(APP_PREFIX):]
        if not rest or "/" in rest or not rest.endswith(".py"):
            continue
        names.append(rest)
    names.sort()
    has_run = bool(_git(repo, "ls-tree", "--name-only", rev, RUN_PY).decode("utf-8", "replace").strip())
    return names, has_run


def blob(repo: str, path: str, rev: str = "HEAD") -> bytes:
    return _git(repo, "cat-file", "blob", f"{rev}:{path}")


def head_fingerprint(repo: str, rev: str = "HEAD") -> tuple[str, dict[str, str], dict[str, str]]:
    """返回 (归一后总指纹前16, {路径: 归一 sha256}, {路径: 原始 sha256})。"""
    names, has_run = head_basenames(repo, rev)
    digest = hashlib.sha256()
    norm_files: dict[str, str] = {}
    raw_files: dict[str, str] = {}
    for name in names:
        data = blob(repo, APP_PREFIX + name, rev)
        raw_files[f"app/{name}"] = _sha(data)
        nd = _norm_eol(data)
        norm_files[f"app/{name}"] = _sha(nd)
        digest.update(name.encode())
        digest.update(str(len(nd)).encode())
        digest.update(nd)
    if has_run:
        data = blob(repo, RUN_PY, rev)
        raw_files[RUN_PY] = _sha(data)
        nd = _norm_eol(data)
        norm_files[RUN_PY] = _sha(nd)
        digest.update(RUN_PY.encode())
        digest.update(str(len(nd)).encode())
        digest.update(nd)
    return digest.hexdigest()[:16], norm_files, raw_files


_CONTAINER_SCRIPT = r"""
import hashlib, json, sys

def norm(data):
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")

names = sys.argv[1:]
digest = hashlib.sha256()
norm_files, raw_files = {}, {}
for name in names:
    try:
        data = open("/app/" + name, "rb").read()
    except OSError:
        continue
    raw_files[name] = hashlib.sha256(data).hexdigest()
    nd = norm(data)
    norm_files[name] = hashlib.sha256(nd).hexdigest()
    digest.update(name.encode())
    digest.update(str(len(nd)).encode())
    digest.update(nd)
print(json.dumps({"fp": digest.hexdigest()[:16], "norm": norm_files, "raw": raw_files}))
"""


def container_norm_fingerprint(container: str, names: list[str]) -> dict:
    """一次 docker exec 拿容器内「归一后总指纹 + 逐文件归一/原始 sha」。"""
    args = ["docker", "exec", container, "python", "-c", _CONTAINER_SCRIPT, *names]
    out = subprocess.run(args, capture_output=True, check=False)
    if out.returncode != 0:
        raise RuntimeError(f"docker exec failed: {out.stderr.decode('utf-8', 'replace').strip()[-200:]}")
    text = out.stdout.decode("utf-8", "replace").strip()
    if not text:
        raise RuntimeError("docker exec 无输出")
    return json.loads(text.splitlines()[-1])


def container_image(container: str) -> str:
    out = subprocess.run(
        ["docker", "inspect", container, "--format", "{{.Config.Image}}"],
        capture_output=True,
        check=False,
    )
    return out.stdout.decode("utf-8", "replace").strip() if out.returncode == 0 else ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default="", help="仓库根目录，默认本文件上一级")
    ap.add_argument("--container", default="zhishu-mem-app")
    ap.add_argument("--rev", default="HEAD", help="比对的 git 版本，默认 HEAD；负向测试用 HEAD~1")
    args = ap.parse_args()

    import pathlib

    repo = args.repo or str(pathlib.Path(__file__).resolve().parents[1])
    record: dict = {
        "status": "unknown",
        "container": args.container,
        "image": "",
        "head": "",
        "container_sha": "",
        "git_sha": "",
        "files": 0,
        "diff_files": [],
        "eol_only_files": [],
        "error": "",
    }
    try:
        record["head"] = _git(repo, "rev-parse", "--short", args.rev).decode().strip()
        record["image"] = container_image(args.container)
        names, has_run = head_basenames(repo, args.rev)
        wanted = [APP_PREFIX + n for n in names] + ([RUN_PY] if has_run else [])
        git_sha, git_norm, git_raw = head_fingerprint(repo, args.rev)
        live = container_norm_fingerprint(args.container, wanted)
        record["git_sha"] = git_sha
        record["container_sha"] = live["fp"]
        record["files"] = len(git_norm)

        diff: list[str] = []
        eol_only: list[str] = []
        for path in sorted(git_norm):
            c_norm = live["norm"].get(path)
            c_raw = live["raw"].get(path)
            if c_norm is None:
                diff.append(f"{path} (missing-in-container)")
                continue
            if c_norm != git_norm[path]:
                diff.append(path)
            elif c_raw != git_raw[path]:
                eol_only.append(path)
        # 容器里多出来的文件（HEAD 没有）也要报，否则「多塞了文件」看不见
        extra = sorted(set(live["norm"]) - set(git_norm))
        for path in extra:
            diff.append(f"{path} (new-in-container)")

        record["diff_files"] = diff
        record["eol_only_files"] = eol_only
        # 只有真内容差异进 drift；纯行尾差异算 same（换行风格不影响「能否从 git 重建」）
        record["status"] = "drift" if diff else "same"
    except Exception as exc:  # noqa: BLE001 — 检查本身出错要如实报 unknown，不许当成 same
        record["error"] = str(exc)[:300]

    print(json.dumps(record, ensure_ascii=False, sort_keys=True))
    return 0 if record["status"] in ("same", "drift") else 2


if __name__ == "__main__":
    sys.exit(main())
