"""Observation 写入模型 + 开工必读，三条验收（用今天真实翻车当 case，不造假数据）。

跑法：
  set MEM_DSN=postgresql://...@127.0.0.1:41023/mem   (指向测试库，别指线上)
  python tests/test_observation_flow.py --base http://127.0.0.1:41017

三条：
  A 开工必读自动注入：gate「把 /cms/book 详情页迁到新站」→ context 里必须出现
    cms-ui-playbook，且是 gate 自己推的（不是事后问出来的）
  B 同一条事实写两次 → 第二次是补 evidence / noop，mem.doc 行数不变
  C 旧结论被改 → 旧行 status=superseded 且链到新行，历史事件还在

只读断言 + 写测试库；不碰线上 41012。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request

import psycopg

FAILS: list[str] = []


def post(base: str, path: str, payload: dict) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(base + path, data=data, method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("[PASS] " if ok else "[FAIL] ") + name + (("  " + detail) if detail else ""))
    if not ok:
        FAILS.append(name)


def doc_count(dsn: str, user: str) -> int:
    with psycopg.connect(dsn) as c, c.cursor() as cur:
        cur.execute("select count(*) from mem.doc where user_id=%s", (user,))
        return cur.fetchone()[0]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("MEM_BASE", "http://127.0.0.1:41017"))
    ap.add_argument("--dsn", default=os.environ.get("MEM_DSN", ""))
    ap.add_argument("--user", default=os.environ.get("MEM_DEFAULT_USER", "owner"))
    args = ap.parse_args()
    if not args.dsn:
        print("缺 MEM_DSN（测试库），不跑")
        return 2

    # ---------- A 开工必读自动注入 ----------
    print("=== A 开工必读自动注入 ===")
    g = post(args.base, "/gate", {"query": "把 /cms/book 详情页迁到新站", "source": "test", "limit": 5})
    block = g.get("context") or ""
    pr = g.get("project_reads") or {}
    check("gate 判定命中项目", bool(pr.get("matched")), f"project={pr.get('project')} hits={pr.get('hits')}")
    check("context 里出现「开工必读」", "开工必读" in block)
    check("context 里给出 cms-ui-playbook 路径", "apps/skill/cms-ui-playbook.md" in block)
    check("必读条目数 = 3", len(pr.get("reads") or []) == 3)
    print("---- 注入块前 5 行 ----")
    for line in block.splitlines()[:5]:
        print("   " + line)

    # 反向：不相关的查询不该乱推
    g2 = post(args.base, "/gate", {"query": "今天天气怎么样", "source": "test", "limit": 3})
    check("无关查询不注入必读", "开工必读" not in (g2.get("context") or ""))

    # ---------- B 同一条事实写两次 ----------
    print("\n=== B 同一条事实写两次 ===")
    before = doc_count(args.dsn, args.user)
    stmt = "书页左右两栏不吸附（列表左栏短时不联动右栏）"
    a = post(args.base, "/remember", {"text": stmt, "kind": "decision", "title": "书页两栏不吸附",
                                      "source": "session", "anchor": "session-2ed3063a turn58"})
    check("第一次 = create", (a.get("observation") or {}).get("action") == "create",
          f"id={a.get('id')}")
    mid = doc_count(args.dsn, args.user)
    check("第一次确实写了一行", mid == before + 1, f"{before} -> {mid}")

    b = post(args.base, "/remember", {"text": stmt, "kind": "decision", "title": "书页两栏不吸附",
                                      "source": "session", "anchor": "session-2ed3063a turn58"})
    action_b = (b.get("observation") or {}).get("action")
    check("第二次不再新建（evidence 或 noop）", action_b in ("evidence", "noop"), f"action={action_b}")
    after = doc_count(args.dsn, args.user)
    check("第二次没多出行", after == mid, f"{mid} -> {after}, action={action_b}")
    check("第二次指回同一条", b.get("id") == a.get("id"), f"{a.get('id')} vs {b.get('id')}")

    c = post(args.base, "/remember", {"text": stmt, "kind": "decision", "title": "书页两栏不吸附",
                                      "source": "file", "anchor": "docs/org/tech/frontend-tokens.md:88"})
    action_c = (c.get("observation") or {}).get("action")
    check("换来源=补证据", action_c == "evidence", f"action={action_c} 证据数={(c.get('observation') or {}).get('evidence_count')}")
    check("换来源也没多出行", doc_count(args.dsn, args.user) == mid)

    # ---------- C 旧结论被改 ----------
    print("\n=== C 旧结论被改（0.2 -> 0.3）===")
    old = post(args.base, "/remember", {"text": "上下文压缩阈值定为 0.2（DSH 口径）", "kind": "decision",
                                        "title": "压缩阈值 0.2", "source": "session", "anchor": "session-2ed3063a t58"})
    old_id = old.get("id")
    check("旧结论先建成一条", (old.get("observation") or {}).get("action") == "create", f"id={old_id}")

    new = post(args.base, "/remember", {"text": "上下文压缩阈值改成 0.3（重新评估后定）", "kind": "decision",
                                        "title": "压缩阈值 0.3", "source": "session", "anchor": "session-2ed3063a t60",
                                        "supersedes": old_id})
    obs = new.get("observation") or {}
    check("改旧结论 = update", obs.get("action") == "update", f"action={obs.get('action')}")
    check("update 里带 supersedes 链", obs.get("supersedes") == old_id, f"{obs.get('supersedes')}")

    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from app import observation as _obs  # 同一进程内读得到测试实例写的那个文件
    state = _obs.load(args.user)
    check("旧条 status=superseded", (state.get(old_id) or {}).get("status") == "superseded",
          f"status={(state.get(old_id) or {}).get('status')}")
    check("旧条链到新条", (state.get(old_id) or {}).get("superseded_by") == new.get("id"),
          f"{state.get(old_id, {}).get('superseded_by')} vs {new.get('id')}")
    check("旧条内容仍在（历史不删）", bool((state.get(old_id) or {}).get("statement")))
    print("---- supersede 事件 ----")
    for ev in _obs.history(old_id)[:3]:
        print("   " + json.dumps({k: ev.get(k) for k in ("ts", "action", "obs_id", "statement")},
                                 ensure_ascii=False))

    # ---------- 汇总 ----------
    print("\n---- Observation 统计 ----")
    print(json.dumps(_obs.stats(args.user), ensure_ascii=False))
    print("\nCONCLUSION: " + ("PASS" if not FAILS else f"FAIL ({len(FAILS)}): " + "; ".join(FAILS)))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
