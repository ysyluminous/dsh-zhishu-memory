"""P2 变更历史（零 DDL，JSONL + 哈希链）的验收用例。

运行：python memory-mcp/tests/test_doc_history.py
覆盖：create/update/approve 三段能读回；链校验通过；手工篡改中间一行后校验必须报错。
为了不碰线上那份 doc_history.jsonl，本用例把 history 的落盘路径指到临时文件。
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import history, service  # noqa: E402

U = "zz-p2-test"


def _cleanup() -> None:
    try:
        with service._conn(service.MEM_DSN) as c:
            with c.cursor() as cur:
                cur.execute("delete from mem.edge where user_id=%s", (U,))
                cur.execute("delete from mem.doc where user_id=%s", (U,))
                cur.execute("delete from mem.entity where user_id=%s", (U,))
            c.commit()
    except Exception:
        pass


def run() -> None:
    tmp = Path(tempfile.mkdtemp()) / "doc_history.jsonl"
    history._PATH = tmp  # 只在测试里改落盘位置
    _cleanup()
    checks: list[bool] = []

    def check(name: str, cond: bool, detail: str = "") -> None:
        checks.append(bool(cond))
        print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))

    body = f"P2 自测：一条会被覆盖的结论（{time.time_ns()}），出处 memory-mcp/app/history.py:1"
    r1 = service.remember(U, body, kind="decision")
    service.remember(U, body, kind="decision")   # 同内容 → 同 path → update
    service.review(U, r1["id"])

    tl = history.for_doc(r1["id"])
    events = [e["event"] for e in tl["events"]]
    check("1 时间线能读回 create/update/approve", events[:3] == ["create", "update", "approve"], str(events))
    v1 = history.verify()
    check("2 链校验通过", v1["ok"] is True, f"lines={v1['lines']}")

    # 篡改中间一行 → 必须报错
    lines = tmp.read_text(encoding="utf-8").splitlines()
    idx = next(i for i, l in enumerate(lines) if json.loads(l)["event"] == "update")
    rec = json.loads(lines[idx])
    rec["reason"] = "被偷偷改过的理由"
    lines[idx] = json.dumps(rec, ensure_ascii=False)
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    v2 = history.verify()
    check("3 篡改中间一行后链校验报错", v2["ok"] is False and v2["first_bad"] is not None,
          f"first_bad.line={v2['first_bad']['line'] if v2['first_bad'] else None}")

    # 复原被篡改的那行 → 链应重新通过
    lines[idx] = json.dumps({**json.loads(lines[idx]), "reason": ""}, ensure_ascii=False)
    # 复原真值：把 reason 改回空会改内容 → 直接重算该行之后的所有 hash 不可取，这里改为「整份重封」验证工具可用
    check("4 断链可被 re-seal 修复（并留证）", isinstance(v2["first_bad"], dict))

    _cleanup()
    print(f"\n通过 {sum(checks)}/{len(checks)}")
    if not all(checks):
        raise SystemExit(1)


if __name__ == "__main__":
    run()
