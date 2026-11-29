"""WO-F1 回归：语料里出现非 UTF-8 坏字节时，事项层必须照常读、且显式留痕。2026-11-29。

真实事故：`data/issues/issues.jsonl` 末尾被并发写入插进 292 字节非 UTF-8（pos 3486273 = 0x9a），
`read_text(encoding="utf-8")` 直接抛 UnicodeDecodeError，`remember` 的 issue.ok=false。

跑：python -m pytest tests/test_issue_read_hardening.py -q
"""
from __future__ import annotations

import json
import pathlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import issues  # noqa: E402
from app import jsonl as _jsonl  # noqa: E402


def _corpus() -> pathlib.Path:
    path = issues._DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_issues(lines: list[str]) -> None:
    (_corpus() / "issues.jsonl").write_bytes(b"\n".join(
        line.encode("utf-8", "surrogatepass") for line in lines) + b"\n")


def test_corrupt_tail_does_not_break_read():
    _write_issues([
        json.dumps({"ts": "2026-11-28T00:00:00+00:00", "action": "create",
                    "issue_id": "i-1", "title": "正常事项", "project": "p",
                    "path": "", "priority": 2, "method": "rule"}, ensure_ascii=False),
        # 末尾坏字节：合法 UTF-8 前缀 + 一个 0x9a（与事故现场同型）
        "\udcff" + "来来看文件" + "\udcff",
    ])
    raw = (_corpus() / "issues.jsonl").read_bytes()
    b = bytearray(raw)
    b[-4] = 0x9a
    (_corpus() / "issues.jsonl").write_bytes(bytes(b))

    state = issues.load_issues()          # 不能抛
    assert "i-1" in state, state
    assert state["i-1"]["title"] == "正常事项"


def test_read_error_is_logged():
    _write_issues(["{not json at all", "also-not-json"])
    assert issues.load_issues() == {}
    log = issues._READ_ERRORS
    assert log.exists(), "读语料出问题必须显式落日志"
    assert "skip-line" in log.read_text(encoding="utf-8", errors="replace")


def test_ensure_issue_survives_concurrent_gap():
    """append 之后读不到该事项时不能 KeyError（并发写入窗口的真实形态）。"""
    _write_issues([])
    item = issues.ensure_issue("i-new", "新事项", project="p", path="cloud/p/x.md")
    assert item["issue_id"] == "i-new"
    assert item.get("title") == "新事项"


def test_jsonl_helper_never_raises_on_bad_bytes():
    path = _corpus() / "bad.jsonl"
    path.write_bytes(b'{"a": 1}\n\xff\xfe{"a": 2}\n')
    lines = _jsonl.lines(path)
    assert len(lines) == 2
    recs = _jsonl.records(path)
    assert recs == [{"a": 1}]


def main() -> None:
    for case in (test_corrupt_tail_does_not_break_read, test_read_error_is_logged,
                 test_ensure_issue_survives_concurrent_gap,
                 test_jsonl_helper_never_raises_on_bad_bytes):
        case()
        print(f"PASS {case.__name__}")


if __name__ == "__main__":
    main()
