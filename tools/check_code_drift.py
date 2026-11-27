#!/usr/bin/env python
"""check_code_drift.py — 「跑着的代码 ≠ 已提交代码」自动可见。

 2026-11-27 批的新机制：每 5 分钟比一次
  ① 容器里跑着的代码指纹：`app.boot.code_fingerprint()`（docker exec 取活的，不读日志）
  ② git HEAD 里同一批文件（app/*.py + run.py）用**同一算法**算出的指纹
不一致就是 drift，并给出逐个差异文件。

为什么判据是 HEAD 而不是工作树：工作树是开发现场，天然是脏的；能不能从 git 重建
只取决于「已提交的东西」。工作树脏不脏，是另一个问题（由 code_sha 与工作树比可知）。

输出：单行 JSON 到 stdout，采集器负责加 ts 落盘（保持一个写者、一种格式）。

    {"status":"same|drift|unknown","container_sha":"…","git_sha":"…","head":"4959b20",
     "container":"zhishu-mem-app","image":"…","files":31,"diff_files":[…],"error":""}

退出码：0 = 检查执行成功（不论是否 drift）；2 = 检查本身跑不动（unknown）。
这样采集器不会把「查不动」误记成「一致」——否认性结论要先交观测面。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys

# 与 app/boot.py::code_fingerprint 保持完全一致的口径：
#   sorted(app/*.py 的 basename) 依次 update(name, len(bytes), bytes)，最后追加 run.py。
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


def head_fingerprint(repo: str, rev: str = "HEAD") -> tuple[str, dict[str, str]]:
    """返回 (指纹前16, {容器内相对路径: sha256hex})。"""
    names, has_run = head_basenames(repo, rev)
    digest = hashlib.sha256()
    files: dict[str, str] = {}
    for name in names:
        data = blob(repo, APP_PREFIX + name, rev)
        digest.update(name.encode())
        digest.update(str(len(data)).encode())
        digest.update(data)
        files[f"app/{name}"] = hashlib.sha256(data).hexdigest()
    if has_run:
        data = blob(repo, RUN_PY, rev)
        digest.update(RUN_PY.encode())
        digest.update(str(len(data)).encode())
        digest.update(data)
        files[RUN_PY] = hashlib.sha256(data).hexdigest()
    return digest.hexdigest()[:16], files


def container_fingerprint(container: str) -> str:
    out = subprocess.run(
        ["docker", "exec", container, "python", "-c",
         "from app.boot import code_fingerprint;print(code_fingerprint())"],
        capture_output=True,
        check=False,
    )
    if out.returncode != 0:
        raise RuntimeError(f"docker exec failed: {out.stderr.decode('utf-8', 'replace').strip()[-200:]}")
    lines = [ln.strip() for ln in out.stdout.decode("utf-8", "replace").splitlines() if ln.strip()]
    if not lines:
        raise RuntimeError("docker exec 无输出")
    return lines[-1]


def container_file_shas(container: str, rel_paths: list[str]) -> dict[str, str]:
    """一次 docker exec 取全部文件 sha256（路径相对 /app）。"""
    if not rel_paths:
        return {}
    out = subprocess.run(
        ["docker", "exec", container, "sha256sum", *rel_paths],
        capture_output=True,
        check=False,
    )
    if out.returncode != 0:
        raise RuntimeError(f"docker exec sha256sum failed: {out.stderr.decode('utf-8', 'replace').strip()[-200:]}")
    shas: dict[str, str] = {}
    for line in out.stdout.decode("utf-8", "replace").splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            shas[parts[1].strip()] = parts[0].strip()
    return shas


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
        "error": "",
    }
    try:
        record["head"] = _git(repo, "rev-parse", "--short", args.rev).decode().strip()
        record["image"] = container_image(args.container)
        record["container_sha"] = container_fingerprint(args.container)
        git_sha, git_files = head_fingerprint(repo, args.rev)
        record["git_sha"] = git_sha
        record["files"] = len(git_files)
        if git_sha == record["container_sha"]:
            record["status"] = "same"
        else:
            record["status"] = "drift"
            try:
                live = container_file_shas(args.container, sorted(git_files))
            except RuntimeError:
                live = {}
            diff = [p for p in sorted(git_files) if live.get(p) != git_files[p]]
            record["diff_files"] = diff or ["<指纹不同但逐文件相同：疑似文件集合不一致>"]
    except Exception as exc:  # noqa: BLE001 — 检查本身出错要如实报 unknown，不许当成 same
        record["error"] = str(exc)[:300]

    print(json.dumps(record, ensure_ascii=False, sort_keys=True))
    return 0 if record["status"] in ("same", "drift") else 2


if __name__ == "__main__":
    sys.exit(main())
