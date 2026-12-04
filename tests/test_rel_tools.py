"""mem.edge 关联维护 MCP 工具契约测试（t-20261202-6b2333）。

只测**不连库的纯逻辑**：relation 词表、节点解析（前缀/路径/裸 id）、depends-on 端点规则、
权重范围。真实 CRUD 与拒绝路径在真库由 edge_verify.py 覆盖（见 edge_evidence.json）。

运行：python tests/test_rel_tools.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# 本测试不连库：env 文件指向空文件，避免读到本机 .env 的凭据副本。
_tmpdir = Path(tempfile.mkdtemp(prefix="rel-test-env-"))
(_tmpdir / ".env").write_text("", encoding="utf-8")
os.environ["MEM_ENV_FILE"] = str(_tmpdir / ".env")
os.environ["MEM_DSN"] = "postgresql://none:none@127.0.0.1:1/none"

FAILS: list[str] = []


def ok(name: str, cond: bool) -> None:
    print(("  [OK] " if cond else "  [NO] ") + name)
    if not cond:
        FAILS.append(name)


def main() -> int:
    from app import collab as c

    # ── relation 词表 ───────────────────────────────────────────────
    print("== relation 词表 ==")
    expect = {"derives", "plan", "splits-to", "governed-by", "depends-on", "refs",
              "references", "related", "evidence", "implements", "executed-by",
              "part-of", "blocks"}
    ok("14 个关系值", set(c._EDGE_RELATIONS) == expect)
    ok("旧 4 项仍可用（向后兼容）",
       {"derives", "plan", "splits-to", "governed-by"} <= set(c._EDGE_RELATIONS))
    ok("非法关系报错可读", "not-a-relation" in c._edge_rel_err("not-a-relation"))

    # ── 节点解析 ────────────────────────────────────────────────────
    print("== 节点解析 ==")
    uid = "owner"
    ok("task: 前缀", c._edge_node_kind("task:t-x", uid) == ("task", "t-x"))
    ok("doc: 前缀", c._edge_node_kind("doc:cloud/a.md", uid) == ("doc", "cloud/a.md"))
    ok("board_card: 前缀", c._edge_node_kind("board_card:abc", uid) == ("board_card", "abc"))
    ok("topic 三段式", c._edge_node_kind("owner:topic:默认公开", uid) == ("topic", "默认公开"))
    ok("doc 路径直写", c._edge_node_kind("cloud/owner/x.md#L1", uid) == ("doc", "cloud/owner/x.md#L1"))
    ok("裸 id 拒绝", c._edge_node_kind("t-20261202-xxxx", uid) == ("", ""))
    ok("未知前缀拒绝", c._edge_node_kind("foo:bar", uid) == ("", ""))

    # ── depends-on 端点规则（只测「查库前就返回」的分支）────────────────
    print("== depends-on 端点规则 ==")
    ok("src 非 task 直接拒",
       c._check_edge_nodes("depends-on", "doc:cloud/a.md", "task:t-b", uid)["ok"] is False)
    ok("dst 非 task 直接拒",
       c._check_edge_nodes("depends-on", "task:t-a", "idea:abc", uid)["ok"] is False)
    ok("报错可读（永久 blocked 提示）",
       "永久 blocked" in (c._check_edge_nodes(
           "depends-on", "doc:cloud/a.md", "task:t-b", uid).get("error") or ""))
    ok("未知前缀 automation: 也被拒（防串错实体类型）",
       c._check_edge_nodes("depends-on", "automation:a", "task:t-b", uid)["ok"] is False)

    # ── rel_list 参数校验（不触库的分支）────────────────────────────
    print("== rel_list 过滤参数 ==")
    r = c.rel_list(uid, relation="not-a-relation")
    ok("非法 relation 过滤被拒", r.get("ok") is False and "只允许" in r.get("error", ""))

    print()
    if FAILS:
        print(f"FAILED {len(FAILS)}: {FAILS}")
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
