# -*- coding: utf-8 -*-
"""B1 软作废生效回归（t-20261207-2d7a0f）。

覆盖链路：
  1. 纯 JSONL：内容被 supersede 登记后，rules.active / rule_list(include_all) /
     search 规则层默认都不再返回；include_history=true 才放回来；recover 后重新可见；
  2. 连库（库不可用则 skip）：content_void 同步投影到 mem.supersede，
     content_recover 撤投影，并走完整的 void→search/rule_list 隐藏→doc_get 可取→recover 恢复。

跑法：pytest tests/test_void_effective.py
测试数据用独立 path 前缀 + 本用例规则，跑完自清；不碰生产语料。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402

from app import archive_tools, rules, service, supersede  # noqa: E402
from app.config import DEFAULT_USER, MEM_DSN  # noqa: E402

USER = DEFAULT_USER
PREFIX = "cloud/qa-void-b1-20261207/"
DOC = PREFIX + "old.md"
TITLE = "VOIDB1 版本锁 核对放行（软作废回归）"
Q = "版本锁 核对放行"

FAILS: list[str] = []


def ok(name: str, cond: bool) -> None:
    print(f"  {'OK  ' if cond else 'FAIL'} {name}")
    if not cond:
        FAILS.append(name)


def db_available() -> bool:
    try:
        with psycopg.connect(MEM_DSN, connect_timeout=5) as c:
            with c.cursor() as cur:
                cur.execute("select 1")
                return cur.fetchone()[0] == 1
    except Exception:
        return False


def _seed_rule() -> None:
    rules.set_rule(DOC, uid=USER, kind="rule", title=TITLE,
                   summary="VOIDB1 软作废后规则列表/检索都必须隐藏", priority=100,
                   pinned=True, approved=True, source="tests/test_void_effective.py")
    rules.begin_request()  # 丢掉 set_rule 之前缓存的那次 _fold()


def _cleanup() -> None:
    rules.remove(DOC)
    rules.begin_request()


def _rule_layer_ids(include_history: bool) -> set[str]:
    """只测 search 的规则层命中项（不依赖 mem.doc 正文）。"""
    seed = [{"id": DOC, "type": "doc", "score": 1.0}]
    _results, items = service._search_rule_results(USER, Q, list(seed), include_history)
    return {str(r.get("id") or "") for r in items}


def check_jsonl_chain() -> None:
    _cleanup()
    _seed_rule()
    ok("规则写好后 active 能看到", DOC in {r.get("path") for r in rules.active(USER)})

    supersede.add(DOC, "void:test", "B1 回归：软作废登记", "test")
    ok("supersede 登记后 active 隐藏", DOC not in {r.get("path") for r in rules.active(USER)})
    ok("rule_list(include_all) 隐藏",
       DOC not in {r.get("path") for r in service.rule_list(USER, include_all=True)["rules"]})
    ok("search 规则层默认不返回", DOC not in _rule_layer_ids(False))
    ok("search 规则层 include_history=true 能返回", DOC in _rule_layer_ids(True))

    supersede.revive(DOC, "test")
    ok("recover 后 active 重新可见", DOC in {r.get("path") for r in rules.active(USER)})
    ok("recover 后 rule_list 重新可见",
       DOC in {r.get("path") for r in service.rule_list(USER, include_all=True)["rules"]})
    ok("recover 后 search 规则层重新返回", DOC in _rule_layer_ids(False))
    _cleanup()


class _FakeMCP:
    def __init__(self) -> None:
        self.tools = {}

    def tool(self, fn):
        self.tools[fn.__name__] = fn
        return fn


def _seed_doc() -> None:
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute(
                """insert into mem.doc (path, kind, title, body, hash, user_id)
                   values (%s, 'rule', %s, %s, md5(%s), %s)
                   on conflict (path) do update
                     set title = excluded.title, body = excluded.body, hash = excluded.hash""",
                (DOC, TITLE, f"{TITLE} 原文：作废后 doc_get 仍可取", TITLE, USER),
            )
        c.commit()


def check_db_chain() -> None:
    _cleanup()
    _seed_doc()
    _seed_rule()
    mcp = _FakeMCP()
    archive_tools.register_archive_tools(mcp)
    content_void = mcp.tools["content_void"]
    content_recover = mcp.tools["content_recover"]

    res = content_void(DOC, reason="B1 回归：验证软作废同步投影")
    ok("content_void 成功", res.get("ok") is True)
    ok("content_void 同步投影 mem.supersede",
       bool((res.get("projection") or {}).get("ok")))
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute("select count(*) from mem.supersede where superseded_id=%s", (DOC,))
            ok("mem.supersede 立刻可见该条", cur.fetchone()[0] == 1)
    ok("void 后 rule_list 隐藏",
       DOC not in {r.get("path") for r in service.rule_list(USER, include_all=True)["rules"]})
    ok("void 后 search 默认隐藏",
       DOC not in {str(r.get("id")) for r in
                   service.search(Q, USER, limit=50, scope="personal")["results"]})
    ok("void 后 search(include_history=true) 能返回",
       DOC in {str(r.get("id")) for r in
               service.search(Q, USER, limit=50, scope="personal",
                              include_history=True)["results"]})
    ok("void 后 doc_get 仍取得到原文", service.doc_get(USER, DOC).get("ok") is True)

    rec = content_recover(DOC)
    ok("content_recover 成功", rec.get("ok") is True)
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute("select count(*) from mem.supersede where superseded_id=%s", (DOC,))
            ok("recover 后投影行已撤", cur.fetchone()[0] == 0)
    ok("recover 后 rule_list 重新可见",
       DOC in {r.get("path") for r in service.rule_list(USER, include_all=True)["rules"]})
    ok("recover 后 search 默认重新返回",
       DOC in {str(r.get("id")) for r in
               service.search(Q, USER, limit=50, scope="personal")["results"]})

    _cleanup()
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute("delete from mem.supersede where superseded_id like %s", (PREFIX + "%",))
            cur.execute("delete from mem.doc where path like %s", (PREFIX + "%",))
        c.commit()


def main() -> int:
    check_jsonl_chain()
    if db_available():
        check_db_chain()
    else:
        print("  SKIP 连库部分（mem 库不可用）")
    if FAILS:
        print(f"\nFAILED {len(FAILS)}: {FAILS}")
        return 1
    print("\nALL OK")
    return 0


def test_void_effective() -> None:
    assert main() == 0


if __name__ == "__main__":
    raise SystemExit(main())
