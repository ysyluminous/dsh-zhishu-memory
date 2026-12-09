"""research MCP 工具契约测试（N5，2026-12-09）：结构 / 参数校验 / 单源失败不整体失败 / 超时 / subprocess 兜底。

不碰网络、不碰 PG：monkeypatch _research_import_sources 返回假模块（run_source 可控），
subprocess 分支用假 CompletedProcess 喂 CLI --json 的真实输出形状。
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import time

import pytest

from app import mcp_server


def _raw(name, items, error=None):
    """research_sources.run_source 的真实返回形状。"""
    r = {"source": name, "query": "q", "count": len(items), "items": items}
    if error:
        r["error"] = error
    return r


def _item(title, url, desc="", meta=None):
    return {"title": title, "url": url, "desc": desc, "meta": meta or {}}


class _FakeRS:
    """冒充 tools.research_sources：run_source 按 name 分派，记录调用。"""

    def __init__(self, behaviors):
        self.behaviors = behaviors  # name -> dict(返回) | Exception(抛出) | callable
        self.calls: list[tuple] = []

    def run_source(self, name, q, n, deep=False):
        self.calls.append((name, q, n))
        b = self.behaviors[name]
        if isinstance(b, Exception):
            raise b
        if callable(b):
            return b(name, q, n)
        return b


def _patch_rs(monkeypatch, behaviors):
    fake = _FakeRS(behaviors)
    monkeypatch.setattr(mcp_server, "_research_import_sources", lambda: fake)
    return fake


# ---------- 参数解析（_research_norm_sources） ----------

def test_norm_sources_alias_dedupe_preserve_order():
    assert mcp_server._research_norm_sources("Bing, bili, bing") == ["daemon", "bili"]
    assert mcp_server._research_norm_sources("github,wechat") == ["github", "wechat"]
    assert mcp_server._research_norm_sources("  bili , , youtube ") == ["bili", "youtube"]


def test_norm_sources_all_and_empty():
    assert mcp_server._research_norm_sources("all") == [
        "bili", "youtube", "github", "skills", "daemon", "google", "wechat"]
    with pytest.raises(ValueError):
        mcp_server._research_norm_sources("")
    with pytest.raises(ValueError):
        mcp_server._research_norm_sources("   ")


def test_norm_sources_unknown_raises():
    with pytest.raises(ValueError):
        mcp_server._research_norm_sources("bing,zzz")


# ---------- 统一结构（_research_collect，import 路径） ----------

def test_collect_structure_and_mapping(monkeypatch):
    _patch_rs(monkeypatch, {
        "daemon": _raw("daemon", [_item("页1", "https://a/1", "摘要1", {"engine": "bing"})]),
        "bili": _raw("bili", [_item("视频1", "https://bili/1", "简介", {"play": 100})]),
        "youtube": _raw("youtube", [_item("yt1", "https://yt/1", "", {"channel": "c"})]),
        "github": _raw("github", [_item("o/r", "https://github.com/o/r", "desc")]),
    })
    out = mcp_server._research_collect("q", "bing,bili,youtube,github", 5)
    assert set(out) == {"ok", "query", "results", "errors"}
    assert out["ok"] is True and out["query"] == "q" and out["errors"] == {}
    assert len(out["results"]) == 4
    by_src = {r["source"]: r for r in out["results"]}
    assert set(by_src) == {"daemon", "bili", "youtube", "github"}  # bing 别名展开为 daemon
    row = by_src["daemon"]
    assert row["tier"] == "web" and row["title"] == "页1" and row["url"] == "https://a/1"
    assert row["snippet"] == "摘要1" and row["meta"] == {"engine": "bing"}
    assert by_src["bili"]["tier"] == "video"
    assert by_src["youtube"]["tier"] == "video"
    assert by_src["github"]["tier"] == "code"


def test_collect_single_source_failure_isolated(monkeypatch):
    _patch_rs(monkeypatch, {
        "daemon": _raw("daemon", [_item("页1", "https://a/1")]),
        "bili": _raw("bili", [], error="未拿到 buvid3 cookie（被反爬或跳转异常）"),
        "github": _raw("github", [_item("o/r", "https://github.com/o/r")]),
    })
    out = mcp_server._research_collect("q", "bing,bili,github", 5)
    assert out["ok"] is True  # 单源失败不影响整体
    assert [r["source"] for r in out["results"]] == ["daemon", "github"]
    assert out["errors"] == {"bili": "未拿到 buvid3 cookie（被反爬或跳转异常）"}


def test_collect_source_exception_isolated(monkeypatch):
    _patch_rs(monkeypatch, {
        "daemon": _raw("daemon", [_item("页1", "https://a/1")]),
        "bili": RuntimeError("boom"),
        "github": _raw("github", [_item("o/r", "https://github.com/o/r")]),
    })
    out = mcp_server._research_collect("q", "bing,bili,github", 5)
    assert out["ok"] is True
    assert "RuntimeError: boom" in out["errors"]["bili"]


def test_collect_all_fail_ok_false(monkeypatch):
    _patch_rs(monkeypatch, {
        "bili": _raw("bili", [], error="x"),
        "github": _raw("github", [], error="y"),
    })
    out = mcp_server._research_collect("q", "bili,github", 5)
    assert out["ok"] is False
    assert out["results"] == []
    assert set(out["errors"]) == {"bili", "github"}


def test_collect_limit_forwarded(monkeypatch):
    fake = _patch_rs(monkeypatch, {"bili": _raw("bili", [])})
    mcp_server._research_collect("q", "bili", 3)
    assert fake.calls == [("bili", "q", 3)]


def test_collect_browser_sources_called(monkeypatch):
    fake = _patch_rs(monkeypatch, {
        "google": _raw("google", [_item("g1", "https://g/1")]),
        "wechat": _raw("wechat", [_item("w1", "https://mp.weixin.qq.com/x")]),
    })
    out = mcp_server._research_collect("q", "google,wechat", 2)
    assert out["ok"] is True
    called = [c[0] for c in fake.calls]
    assert called == ["google", "wechat"]  # 浏览器源串行调用


def test_collect_single_source_timeout_is_recorded(monkeypatch):
    def slow(name, q, n):
        time.sleep(0.6)
        return _raw(name, [_item("晚", "https://x")])

    _patch_rs(monkeypatch, {
        "daemon": _raw("daemon", [_item("页1", "https://a/1")]),
        "bili": slow,
    })
    monkeypatch.setattr(mcp_server, "_RESEARCH_SINGLE_TIMEOUT", 0.2)
    t0 = time.monotonic()
    out = mcp_server._research_collect("q", "bing,bili", 5)
    elapsed = time.monotonic() - t0
    assert out["ok"] is True and out["errors"]["bili"].startswith("单源超时")
    assert [r["source"] for r in out["results"]] == ["daemon"]
    assert elapsed < 0.5  # 超时即返回，不等后台线程


# ---------- subprocess 兜底 ----------

class _FakeProc:
    def __init__(self, stdout=""):
        self.stdout = stdout


def test_collect_subprocess_fallback_parses_cli_json(monkeypatch):
    monkeypatch.setattr(mcp_server, "_research_import_sources", lambda: None)
    report = {"query": "q", "total_elapsed_s": 1.0,
              "results": {"bili": _raw("bili", [_item("视频1", "https://bili/1")])}}

    def fake_run(cmd, **kw):
        assert cmd[:2] == [mcp_server.sys.executable, mcp_server.os.path.join(
            mcp_server.os.path.dirname(mcp_server.os.path.dirname(
                mcp_server.os.path.abspath(mcp_server.__file__))),
            "tools", "research_sources.py")]
        assert "--json" in cmd and cmd[cmd.index("--sources") + 1] == "bili"
        return _FakeProc(json.dumps(report, ensure_ascii=False))

    monkeypatch.setattr(mcp_server.subprocess, "run", fake_run)
    out = mcp_server._research_collect("q", "bili", 5)
    assert out["ok"] is True
    assert out["results"][0]["title"] == "视频1"


def test_collect_subprocess_timeout_and_others_continue(monkeypatch):
    monkeypatch.setattr(mcp_server, "_research_import_sources", lambda: None)

    def fake_run(cmd, **kw):
        if cmd[cmd.index("--sources") + 1] == "bili":
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=kw["timeout"])
        report = {"results": {"github": _raw("github", [_item("o/r", "https://g/o/r")])}}
        return _FakeProc(json.dumps(report))

    monkeypatch.setattr(mcp_server.subprocess, "run", fake_run)
    out = mcp_server._research_collect("q", "bili,github", 5)
    assert out["ok"] is True
    assert out["errors"]["bili"].startswith("单源超时")
    assert out["results"][0]["source"] == "github"


# ---------- MCP 工具包装层（鉴权 / 校验 / limit 收敛 / to_thread） ----------

def test_tool_empty_query_rejected(monkeypatch):
    monkeypatch.setattr(mcp_server, "_need_user", lambda: {"id": "owner"})
    out = asyncio.run(mcp_server.research("   "))
    assert out == {"ok": False, "error": "query 必填"}


def test_tool_limit_clamped_and_collect_called(monkeypatch):
    monkeypatch.setattr(mcp_server, "_need_user", lambda: {"id": "owner"})
    seen = {}

    def fake_collect(q, sources, limit):
        seen.update(q=q, sources=sources, limit=limit)
        return {"ok": True, "query": q, "results": [], "errors": {}}

    monkeypatch.setattr(mcp_server, "_research_collect", fake_collect)
    out = asyncio.run(mcp_server.research("q", limit=99))
    assert out["ok"] is True and seen == {"q": "q", "sources": "bing,bili,youtube,github", "limit": 10}
    out = asyncio.run(mcp_server.research("q", limit=0))
    assert seen["limit"] == 5


def test_tool_auth_error_returns_ok_false(monkeypatch):
    def bad_user():
        raise PermissionError("无效或缺少 API key")

    monkeypatch.setattr(mcp_server, "_need_user", bad_user)
    out = asyncio.run(mcp_server.research("q"))
    assert out == {"ok": False, "error": "无效或缺少 API key"}


def test_tool_unknown_source_error(monkeypatch):
    monkeypatch.setattr(mcp_server, "_need_user", lambda: {"id": "owner"})
    out = asyncio.run(mcp_server.research("q", sources="zzz"))
    assert out["ok"] is False and "未知来源" in out["error"]
