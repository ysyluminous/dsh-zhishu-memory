"""L1 规则渲染契约（2026-12-09 P0-C t-20261209-69e2e9；P0-C2 t-20261209-4d0347 修订）。

断言：gate_fast 渲染的「## 规则/红线」条数 == rules.active() 里 mandatory 条数。
不依赖真库：monkeypatch service._rules.active 造 5 条 mandatory（+非 mandatory 用例）。

背景（审计 L1）：service.py 原来 _FAST_RULE_MAX=3，active() 里 37 条 mandatory
只进 3 条——「强制规则不算个数」的字段语义在快车道渲染层被重新截掉。

P0-C2（t-20261209-4d0347）：mandatory 渲染改 title + 80 字摘要（每条摘要行 ≤160 字符），
非 mandatory 保持 240 字；预算整块含 mandatory——非 mandatory 只在剩余预算内填。

运行：python -m pytest tests/test_gate_rules.py -q
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import service  # noqa: E402


def _rec(path: str, title: str, *, mandatory: bool, priority: int = 50,
         snippet: str = "") -> dict:
    return {
        "scope": "personal", "type": "rule", "source": "mem.doc", "kind": "rule",
        "path": path, "id": path, "title": title,
        "summary": snippet or f"{title} 的摘要。",
        "snippet": snippet or f"{title} 的摘要。",
        "score": 100.0 + priority, "priority": priority,
        "pinned": False, "mandatory": mandatory, "project": "test",
        "topics": [], "match": False, "uid": "u", "approved": True,
    }


def _context_block(context: str) -> str:
    m = re.search(r"## 规则/红线[^\n]*\n(.*)", context, re.S)
    assert m, "context 里没有「## 规则/红线」块"
    return m.group(1)


def _counted(block: str) -> list[str]:
    """块内编号条目（形如 `1. [rule/50 强制] 标题`）。"""
    return re.findall(r"^\d+\. \[[^\]]+\] (.+)$", block, re.M)


def _render(rules: list[dict]) -> str:
    """gate_fast 的规则渲染路径：_gate_rule_items 选材 → _fast_rule_items_for_context 预算。"""
    items = service._gate_rule_items("u", "测试 query 规则 红线")
    shown = service._fast_rule_items_for_context(items)
    return service._render_fast_rule_block(shown)


def test_mandatory_count_equals_rendered_count(monkeypatch):
    """5 条 mandatory（0 条非 mandatory）→ 渲染条数 == mandatory 条数，一条不少。"""
    mandatory = [_rec(f"cloud/u/m{i}.md", f"强制规则 {i}", mandatory=True,
                      priority=100 - i) for i in range(5)]
    monkeypatch.setattr(service._rules, "active", lambda uid="", **kw: mandatory)
    block = _context_block(_render(mandatory))
    titles = _counted(block)
    assert len(titles) == 5, titles
    assert set(titles) == {f"强制规则 {i}" for i in range(5)}
    assert len(re.findall(r"\[[^\]]+ 强制\]", block)) == 5   # 每条都带「强制」标记（原来只进 3 条）


def test_mandatory_not_truncated_when_mixed(monkeypatch):
    """5 mandatory + 3 非 mandatory：mandatory 全量渲染，非 mandatory 全在（预算够）。"""
    mandatory = [_rec(f"cloud/u/m{i}.md", f"强制规则 {i}", mandatory=True) for i in range(5)]
    rest = [_rec(f"cloud/u/r{i}.md", f"普通规则 {i}", mandatory=False) for i in range(3)]
    monkeypatch.setattr(service._rules, "active",
                        lambda uid="", **kw: mandatory + rest)
    block = _context_block(_render(mandatory + rest))
    titles = _counted(block)
    assert len(titles) == 8, titles
    assert {t for t in titles if t.startswith("强制")} == {f"强制规则 {i}" for i in range(5)}


def test_non_mandatory_capped_by_budget(monkeypatch):
    """非 mandatory 超预算时只裁非 mandatory，mandatory 一条不少（渲染层控量）。"""
    mandatory = [_rec("cloud/u/m0.md", "强制规则 0", mandatory=True)]
    rest = [_rec(f"cloud/u/r{i}.md", "普通规则 i " + "长" * 1200, mandatory=False)
            for i in range(6)]            # 每条 ~1500 字，6 条总量超 8000 预算
    monkeypatch.setattr(service._rules, "active",
                        lambda uid="", **kw: mandatory + rest)
    block = _context_block(_render(mandatory + rest))
    titles = _counted(block)
    assert "强制规则 0" in titles, "mandatory 必须全量"
    rendered_rest = [t for t in titles if t.startswith("普通规则")]
    assert 1 < len(rendered_rest) < 6, titles     # 预算只裁非 mandatory
    for line in block.splitlines():              # 单条 snippet 被截到 240 字
        if line.startswith("   ") and not line.startswith("   path:"):
            assert len(line) <= 3 + 240, line


# ---------------------------------------------------------------------------
# P0-C2（t-20261209-4d0347）：mandatory 渲染 title + 80 字摘要；预算整块含 mandatory
# ---------------------------------------------------------------------------

def _paths_in(block: str) -> list[str]:
    return re.findall(r"path: (\S+)", block)


def test_37_mandatory_all_paths_rendered(monkeypatch):
    """37 条 mandatory：path 全部出现在 context，条数一条不少（真实语料规模）。"""
    mandatory = [_rec(f"cloud/u/m{i:02d}.md", f"强制规则 {i:02d}", mandatory=True,
                      priority=100 - i) for i in range(37)]
    monkeypatch.setattr(service._rules, "active", lambda uid="", **kw: mandatory)
    block = _context_block(_render(mandatory))
    paths = _paths_in(block)
    assert len(paths) == 37, f"path 行数 {len(paths)} != 37"
    assert set(paths) == {f"cloud/u/m{i:02d}.md" for i in range(37)}, "37 条 path 必须全在"
    assert len(_counted(block)) == 37


def test_mandatory_summary_line_le_160(monkeypatch):
    """P0-C2 契约：mandatory 每条摘要行 ≤160 字符（实测 3+80=83）。"""
    mandatory = [_rec(f"cloud/u/m{i:02d}.md", f"强制规则 {i:02d}", mandatory=True,
                      snippet="摘" * 300) for i in range(5)]
    monkeypatch.setattr(service._rules, "active", lambda uid="", **kw: mandatory)
    block = _context_block(_render(mandatory))
    for line in block.splitlines():
        if line.startswith("   ") and not line.startswith("   path:"):
            assert len(line) <= 160, f"mandatory 摘要行超 160：{len(line)} {line[:40]}"


def test_non_mandatory_keeps_240(monkeypatch):
    """非 mandatory 保持 240 字摘要；预算内全在。"""
    mandatory = [_rec("cloud/u/m0.md", "强制规则 0", mandatory=True)]
    rest = [_rec(f"cloud/u/r{i}.md", f"普通规则 {i}", mandatory=False,
                 snippet="摘" * 300) for i in range(3)]
    monkeypatch.setattr(service._rules, "active",
                        lambda uid="", **kw: mandatory + rest)
    block = _context_block(_render(mandatory + rest))
    for line in block.splitlines():
        if line.startswith("   ") and not line.startswith("   path:"):
            assert len(line) <= 3 + 240, line
    assert len(_counted(block)) == 4


def test_order_preserved(monkeypatch):
    """顺序不变：mandatory 在前（按 priority），非 mandatory 在后。"""
    mandatory = [_rec(f"cloud/u/m{i}.md", f"强制规则 {i}", mandatory=True,
                      priority=100 - i) for i in range(3)]
    rest = [_rec(f"cloud/u/r{i}.md", f"普通规则 {i}", mandatory=False,
                 priority=50 - i) for i in range(3)]
    monkeypatch.setattr(service._rules, "active",
                        lambda uid="", **kw: mandatory + rest)
    block = _context_block(_render(mandatory + rest))
    titles = _counted(block)
    assert titles == [f"强制规则 {i}" for i in range(3)] + \
           [f"普通规则 {i}" for i in range(3)], titles


def test_mandatory_over_budget_still_all(monkeypatch):
    """mandatory 合计超预算也全量（强制语义），只裁非 mandatory。"""
    mandatory = [_rec(f"cloud/u/m{i}.md", "强制规则", mandatory=True,
                      snippet="摘" * 900) for i in range(80)]
    rest = [_rec(f"cloud/u/r{i}.md", f"普通规则 {i}", mandatory=False,
                 snippet="摘" * 900) for i in range(6)]
    monkeypatch.setattr(service._rules, "active",
                        lambda uid="", **kw: mandatory + rest)
    block = _context_block(_render(mandatory + rest))
    assert len(_paths_in(block)) == 80, "mandatory 超预算也必须全量"
    rendered_rest = [t for t in _counted(block) if t.startswith("普通规则")]
    assert 0 <= len(rendered_rest) < 6, "预算只裁非 mandatory"
