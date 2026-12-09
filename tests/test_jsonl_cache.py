"""L3 JSONL 跨请求缓存（2026-12-09 P0-C t-20261209-69e2e9）。

断言：写临时 jsonl → 读一次 → 改文件（mtime 变化）→ 再读必须看到新内容；
写端（append）主动失效；文件没变时跨请求复用（不重读文件）。
不依赖真库：全部走临时目录（conftest 已把 MEM_*_DIR 指到临时区）。

运行：python -m pytest tests/test_jsonl_cache.py -q
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import issues, jsonl, rules, supersede  # noqa: E402


def _write(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                    encoding="utf-8")


def test_mtime_change_visible_on_next_read(tmp_path):
    """双键缓存：文件变了（mtime+size）→ 下次读必须看到新内容。"""
    p = tmp_path / "rules.jsonl"
    _write(p, [{"path": "a", "n": 1}])
    assert jsonl.cached_records(p) == [{"path": "a", "n": 1}]

    _write(p, [{"path": "a", "n": 1}, {"path": "b", "n": 2}])
    # Windows 上连续写可能落在同一 mtime 刻度：显式把 mtime 顶上去，模拟真实写端
    st = p.stat()
    os.utime(p, ns=(st.st_mtime_ns + 10_000_000, st.st_mtime_ns + 10_000_000))
    got = jsonl.cached_records(p)
    assert got == [{"path": "a", "n": 1}, {"path": "b", "n": 2}], "mtime 变化后必须看到新内容"


def test_cross_request_reuse_without_file_change(tmp_path, monkeypatch):
    """文件没变 → 跨请求复用：records() 只被真正读文件时调一次。"""
    p = tmp_path / "issues.jsonl"
    _write(p, [{"issue_id": "i1", "action": "create", "title": "T1"}])

    calls = [0]
    real_records = jsonl.records

    def counting(path):
        calls[0] += 1
        return real_records(path)

    monkeypatch.setattr(jsonl, "records", counting)
    first = jsonl.cached_records(p)
    second = jsonl.cached_records(p)          # 模拟下一个请求（请求缓存已清，直接查 mtime 缓存）
    assert first == second == [{"issue_id": "i1", "action": "create", "title": "T1"}]
    assert calls[0] == 1, "文件没变就不许重读"


def test_issues_write_side_invalidate(tmp_path, monkeypatch):
    """写端（issues._append）主动失效：新事项在下一个请求可见。"""
    monkeypatch.setattr(issues, "_ISSUES", tmp_path / "issues.jsonl")
    issues.begin_request()
    assert issues.load_issues() == {}

    issues._append(issues._ISSUES, {"issue_id": "i9", "action": "create",
                                    "title": "新事项", "ts": "2026-12-09T00:00:00+00:00"})
    issues.begin_request()                    # 模拟新请求（请求内缓存清空）
    state = issues.load_issues()
    assert "i9" in state and state["i9"]["title"] == "新事项"


def test_rules_write_side_invalidate(tmp_path, monkeypatch):
    """写端（rules.set_rule → _append）主动失效：新规则在下一个请求可见。"""
    monkeypatch.setattr(rules, "_PATH", tmp_path / "rules.jsonl")
    rules.begin_request()
    assert rules.active("u") == []

    rules.set_rule("cloud/u/x.md", uid="u", title="X", approved=True)
    rules.begin_request()                     # 模拟新请求
    rows = rules.active("u")
    assert [r["title"] for r in rows] == ["X"], "写端失效后必须看到新规则"


def test_supersede_write_side_invalidate(tmp_path, monkeypatch):
    """写端（supersede.add）主动失效：新作废登记立即生效。"""
    monkeypatch.setattr(supersede, "_PATH", tmp_path / "supersede.jsonl")
    assert supersede.superseded_ids() == set()

    supersede.add("cloud/old.md", "cloud/new.md", actor="test")
    assert supersede.superseded_ids() == {"cloud/old.md"}, "写端失效后必须立即隐藏"


def test_rules_fold_reuse(tmp_path, monkeypatch):
    """rules._fold 跨请求复用同一份折叠结果（文件没变时不重读文件）。"""
    p = tmp_path / "rules.jsonl"
    _write(p, [{"path": "cloud/u/a.md", "uid": "u", "approved": True,
                "title": "A", "ts": "2026-12-09T00:00:00+00:00"}])
    monkeypatch.setattr(rules, "_PATH", p)

    calls = [0]
    real_records = jsonl.records

    def counting(path):
        calls[0] += 1
        return real_records(path)

    monkeypatch.setattr(jsonl, "records", counting)
    rules.begin_request()
    first = rules.active("u")
    rules.begin_request()                     # 新请求：请求缓存清空，mtime 缓存应命中
    second = rules.active("u")
    assert first == second and first[0]["title"] == "A"
    assert calls[0] == 1, "文件没变就不许重读 rules.jsonl"
