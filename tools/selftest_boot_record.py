"""启动台账自测：容器形态写一行、宿主形态不写、代码指纹稳定。

用法（两种形态各跑一次，不写真实 lifecycle）：
    python tools/selftest_boot_record.py --form container
    python tools/selftest_boot_record.py --form host
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
os.chdir(REPO)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--form", choices=["container", "host"], default="container")
    args = ap.parse_args()

    if args.form == "container":
        os.environ["MEM_BIND_IN_CONTAINER"] = "1"
        os.environ["MEM_CONTAINER_NAME"] = "selftest-container"
        os.environ["MEM_IMAGE_TAG"] = "selftest:1"
    else:
        os.environ.pop("MEM_BIND_IN_CONTAINER", None)

    from app import boot  # noqa: E402  （必须在设完 env 之后导入）

    tmp = pathlib.Path(tempfile.gettempdir()) / "lifecycle-selftest.jsonl"
    if tmp.exists():
        tmp.unlink()
    boot.LIFECYCLE = tmp
    rec = boot.record_container_start()
    problems: list[str] = []

    if args.form == "container":
        if rec is None:
            problems.append("容器形态没有写台账")
        else:
            print("record:", json.dumps(rec, ensure_ascii=False))
            for key in ("at", "event", "service", "pid", "form", "container", "image", "db", "code_sha"):
                if key not in rec:
                    problems.append(f"缺字段 {key}")
            if rec.get("form") != "container":
                problems.append("form 不是 container")
            if len(str(rec.get("code_sha"))) != 16:
                problems.append("code_sha 不是 16 位")
            if rec.get("code_sha") != boot.code_fingerprint():
                problems.append("code_sha 与本次指纹不一致（应稳定）")
        lines = tmp.read_text(encoding="utf-8").splitlines() if tmp.exists() else []
        if len(lines) != 1:
            problems.append(f"应写 1 行，实际 {len(lines)} 行")
        if lines:
            parsed = json.loads(lines[0])
            if parsed.get("event") != "start":
                problems.append("event 不是 start")
    else:
        if rec is not None:
            problems.append("宿主形态不该写台账（应由 run_41012 写）")
        if tmp.exists():
            problems.append("宿主形态不该产生文件")
        print("record: None（宿主形态正确跳过）")

    tmp.unlink(missing_ok=True)
    if problems:
        print("VERDICT FAIL " + "；".join(problems))
        return 1
    print("VERDICT PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
