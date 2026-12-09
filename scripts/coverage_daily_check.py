#!/usr/bin/env python3
"""每日规则覆盖巡检（t-20261205-265c6a）——只读巡检 + 台账，绝不补写他人配置。

红线（写死在本文件顶部，改动前请先过 owner）：
  R1 绝不 import app.collab，绝不调用 agent_coverage_fill；
     本脚本对 mem.ai_roster 只有 SELECT，没有任何 INSERT/UPDATE/DELETE。
  R2 差异只记 skip_once + diff；同一 (agent, rule) 连续 3 次差异才追加 notice；
     notice 也只是记录，不写配置。
  R3 失败必须留痕（fail 台账 doc + 本地日志 + stderr + 非 0 退出码），禁止静默。
  R4 比对口径沿用 app/collab.py:1891-1941 agent_coverage，不改既有语义；
     extra 仅作账内附加信息，不参与绿/红判定。

用法：
  python scripts/coverage_daily_check.py --run                 # 生产日报（今日）
  python scripts/coverage_daily_check.py --run --date 2026-12-05
  python scripts/coverage_daily_check.py --show                # 只看当前快照
  python scripts/coverage_daily_check.py --verify              # 三场景排演（selftest 命名空间）
  python scripts/coverage_daily_check.py --run --failpoint read # 失败路径演练
  python scripts/coverage_daily_check.py --selfcheck            # 红线自检

台账：mem.doc path=coverage/daily-YYYYMMDD-<seq>.md（生产）/ coverage/verify-*（排演）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg.rows import dict_row

BASE = Path(__file__).resolve().parent.parent
TZ = timezone(timedelta(hours=8))
USER = "owner"
DAILY = "coverage/daily-"
VERIFY = "coverage/verify-"
LOCAL_LOG = BASE / "logs" / "coverage-daily.log"
MAX_RETRY = 1  # 失败重试 ≤1 次

MARK_RE = re.compile(r"<!-- coverage-check:v1\s*(\{.*?\})\s*-->", re.S)


# ─────────────────────────── 基础设施 ───────────────────────────
def get_dsn(override: str = "") -> str:
    if override:
        return override
    if os.getenv("MEM_DSN"):
        return os.environ["MEM_DSN"]
    return (dotenv_values(BASE / ".env", encoding="utf-8-sig").get("MEM_DSN") or "")


def now_local() -> datetime:
    return datetime.now(TZ)


def local_log(line: dict) -> None:
    LOCAL_LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOCAL_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(line, ensure_ascii=False) + "\n")


def _hash(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]


def write_doc(conn, path: str, body: str, title: str, kind: str = "event") -> None:
    """只写 mem.doc 台账；与 mem.ai_roster 无任何写关系。"""
    seq = path.rsplit("-", 1)[-1].replace(".md", "")
    with conn.cursor() as cur:
        cur.execute(
            """insert into mem.doc
                 (path, kind, title, body, hash, updated_at, user_id, visibility, doc_key, version, prev_id)
               values (%s, %s, %s, %s, %s, now(), %s, 'personal', %s, 1, '')
               on conflict (path) do update
                 set title=excluded.title, body=excluded.body, hash=excluded.hash,
                     updated_at=now()""",
            (path, kind, title, body, _hash(body), USER, f"{path.rsplit('-', 1)[0]}-{seq}"),
        )
    conn.commit()


def next_seq(conn, prefix: str, date_compact: str) -> int:
    like = f"{prefix}{date_compact}-%"
    with conn.cursor() as cur:
        cur.execute("select count(*) from mem.doc where path like %s and user_id=%s", (like, USER))
        return int(cur.fetchone()[0]) + 1


# ───────────────────── 只读快照（= agent_coverage 口径） ─────────────────────
def coverage_snapshot(conn) -> dict:
    """严格复刻 app/collab.py:1891-1941 agent_coverage 的比对口径，只有 SELECT。"""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "select key, note from mem.preset_registry where kind='rule' order by key"
        )
        presets = cur.fetchall()
        cur.execute(
            """select id, name, role, rules_refs from mem.ai_roster
                where user_id=%s and enabled order by id""",
            (USER,),
        )
        roster = cur.fetchall()

    preset_keys = {r["key"] for r in presets}
    all_cloud: set[str] = set()

    def refs_of(raw):
        refs = raw or []
        if isinstance(refs, str):
            try:
                refs = json.loads(refs)
            except Exception:
                refs = []
        return refs

    def path_of(r):
        return (r.get("path", "") if isinstance(r, dict) else str(r)) or ""

    for a in roster:
        for r in refs_of(a.get("rules_refs")):
            p = path_of(r)
            if p.startswith("cloud/owner/"):
                all_cloud.add(p)

    global_set = preset_keys | all_cloud
    agents = []
    for a in roster:
        ai_paths = {p for p in (path_of(r) for r in refs_of(a.get("rules_refs"))) if p}
        covered = ai_paths & global_set
        missing = global_set - ai_paths
        extra = ai_paths - global_set  # 附加信息：不参与绿/红判定（R4）
        agents.append({
            "id": a["id"], "name": a["name"], "role": a["role"],
            "global_count": len(global_set), "covered_count": len(covered),
            "missing_count": len(missing),
            "covered": sorted(covered), "missing": sorted(missing),
            "extra": sorted(extra),
            "status": "green" if not missing else "red",
        })
    return {
        "ok": True,
        "global_rules": sorted(global_set),
        "global_count": len(global_set),
        "preset_keys": sorted(preset_keys),
        "agents": agents,
    }


def snapshot_from_fixture(fixture: dict) -> dict:
    """排演用：从内存 fixture 造同形快照，绝不动真实 ai_roster。"""
    preset_keys = set(fixture.get("preset_keys", ["rule-entity-registry"]))
    all_cloud: set[str] = set()
    for a in fixture["agents"]:
        for p in a.get("rules_refs", []):
            if p.startswith("cloud/owner/"):
                all_cloud.add(p)
    global_set = preset_keys | all_cloud
    agents = []
    for a in fixture["agents"]:
        paths = set(a.get("rules_refs", []))
        covered, missing = paths & global_set, global_set - paths
        agents.append({
            "id": a["id"], "name": a.get("name", a["id"]), "role": a.get("role", "worker"),
            "global_count": len(global_set), "covered_count": len(covered),
            "missing_count": len(missing), "covered": sorted(covered),
            "missing": sorted(missing), "extra": sorted(paths - global_set),
            "status": "green" if not missing else "red",
        })
    return {"ok": True, "global_rules": sorted(global_set), "global_count": len(global_set),
            "preset_keys": sorted(preset_keys), "agents": agents}


# ───────────────────────── 连续差异计数 ─────────────────────────
def prior_streaks(conn, prefix: str) -> tuple[dict[str, int], list[dict]]:
    """从既有台账倒序读出每个 (agent,rule) 的连续差异次数。不新建任何表。"""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """select path, body from mem.doc
                where user_id=%s and path like %s order by path desc limit 200""",
            (USER, f"{prefix}%"),
        )
        docs = cur.fetchall()
    streaks: dict[str, int] = {}
    seen: set[str] = set()
    for d in docs:
        m = MARK_RE.search(d["body"] or "")
        if not m:
            continue
        try:
            meta = json.loads(m.group(1))
        except Exception:
            continue
        keys_here = set()
        for diff in meta.get("diffs", []):
            k = f"{diff['agent']}::{diff['rule']}"
            keys_here.add(k)
            if k not in seen:
                seen.add(k)
                streaks[k] = 0
            streaks[k] += 1
        # 某日报里没出现的 key，其连续段在此截断
        for k in list(seen):
            if k not in keys_here and k in streaks and streaks[k] > 0:
                # 保留已累计值，但后续不再加；由调用方按“是否最近连续”判定
                pass
    # 只保留计数 >0 的；由于倒序遍历，若更早日报出现过而最近日报没出现，计数不会增加，
    # 但会残留在 dict 里 —— 需要按“最近 N 篇是否连续出现”重算。
    return recompute_streaks(docs), docs


def recompute_streaks(docs: list[dict]) -> dict[str, int]:
    """docs 按 path 倒序（最近在前）；每个日期只取最新一篇，数最近连续出现的天数。"""
    keys_all: set[str] = set()
    parsed = []
    seen_dates: set[str] = set()
    for d in docs:
        # 同日重跑会生成多篇（-01/-02），只认该日最新一篇，避免连击数被重复放大
        dm = re.search(r"(\d{8})-\d+\.md$", d.get("path") or "")
        day = dm.group(1) if dm else (d.get("path") or id(d))
        if day in seen_dates:
            continue
        seen_dates.add(day)
        m = MARK_RE.search(d.get("body") or "")
        if not m:
            parsed.append(set())
            continue
        try:
            meta = json.loads(m.group(1))
        except Exception:
            parsed.append(set())
            continue
        ks = {f"{x['agent']}::{x['rule']}" for x in meta.get("diffs", [])}
        keys_all |= ks
        parsed.append(ks)
    out: dict[str, int] = {}
    for k in keys_all:
        n = 0
        for ks in parsed:  # 最近 → 更早
            if k in ks:
                n += 1
            else:
                break
        out[k] = n
    return out


# ───────────────────────── 评测与台账渲染 ─────────────────────────
def evaluate(snap: dict, streaks: dict[str, int]) -> dict:
    diffs = []
    for a in snap["agents"]:
        for rule in a["missing"]:
            diffs.append({"agent": a["id"], "agent_name": a["name"], "rule": rule, "diff": "missing"})
        for rule in a["extra"]:
            diffs.append({"agent": a["id"], "agent_name": a["name"], "rule": rule, "diff": "extra"})
    rows = []
    for d in diffs:
        k = f"{d['agent']}::{d['rule']}"
        streak = streaks.get(k, 0) + 1
        rows.append({
            "action": "skip_once", "agent": d["agent"], "agent_name": d["agent_name"],
            "rule": d["rule"], "diff": d["diff"], "streak": streak,
        })
    notices = [r for r in rows if r["streak"] >= 3]
    # 连续 3 次差异：本轮额外记一行 action=notice（仍只是记录，不写配置）
    for n in notices:
        rows.append({
            "action": "notice", "agent": n["agent"], "agent_name": n["agent_name"],
            "rule": n["rule"], "diff": n["diff"], "streak": n["streak"],
            "note": "提醒人工确认；巡检不写对方配置",
        })
    all_consistent = not [r for r in rows if r["action"] != "skip"]
    if all_consistent:
        rows.append({"action": "skip", "agent": "*", "agent_name": "*", "rule": "*",
                     "diff": "none", "streak": 0, "note": "全部一致，0 动作 / 0 写入"})
    return {"rows": rows, "notices": notices, "diffs": diffs, "consistent": all_consistent}


def render(run_date: str, snap: dict, result: dict, generated_at: str, mode: str) -> str:
    rules = snap["global_rules"]
    lines = [
        f"# 规则覆盖巡检 · {run_date}",
        "",
        f"- 生成时间：{generated_at}（Asia/Shanghai）",
        f"- 命名空间：{mode}（{'生产' if mode == 'prod' else '排演 selftest，不改真实配置'}）",
        f"- 全局规则集：{snap['global_count']} 条 = preset(kind=rule) ∪ 各 AI rules_refs",
        f"- 逐 AI 结论：一致 {sum(1 for a in snap['agents'] if a['status']=='green')}/{len(snap['agents'])}；"
        f"差异 (agent,rule) {len(result['diffs'])} 项；notice {len(result['notices'])} 项",
        f"- 写入 ai_roster：**0**（本巡检只读，不调用 agent_coverage_fill）",
        "",
        "## 每 AI × 规则状态矩阵",
        "",
        "| 智能体 | " + " | ".join(rules) + " | 覆盖/全局 | 状态 |",
        "| --- | " + " | ".join("---" for _ in rules) + " | --- | --- |",
    ]
    for a in snap["agents"]:
        cells = ["✓" if r in a["covered"] else "✗" for r in rules]
        lines.append(f"| {a['id']} | " + " | ".join(cells) +
                     f" | {a['covered_count']}/{a['global_count']} | {a['status']} |")
    lines += [
        "", "## 动作台账", "",
        "| action | agent | rule | diff | 连续次数 | 说明 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in result["rows"]:
        note = r.get("note", "仅记录；未写对方配置")
        if r["action"] == "skip_once" and r["streak"] >= 3:
            note = "连续≥3 次差异 → 升级 notice（仍只记录）"
        lines.append(f"| {r['action']} | {r['agent']} | {r['rule']} | {r['diff']} | {r['streak']} | {note} |")
    lines += ["", "## notice（提醒人工）", ""]
    if result["notices"]:
        for n in result["notices"]:
            lines.append(f"- ⚠️ `{n['agent']}` 缺 `{n['rule']}` 已连续 {n['streak']} 次巡检；请人工确认是否补齐。巡检本身不会写配置。")
    else:
        lines.append("- 无")
    meta = {
        "date": run_date, "mode": mode, "generated_at": generated_at,
        "global_count": snap["global_count"],
        "diffs": result["diffs"],
        "notices": [{"agent": n["agent"], "rule": n["rule"], "streak": n["streak"]} for n in result["notices"]],
        "consistent": result["consistent"],
    }
    lines += ["", "<!-- coverage-check:v1", json.dumps(meta, ensure_ascii=False), "-->", ""]
    return "\n".join(lines)


def render_fail(run_date: str, err: str, mode: str, attempt: int) -> str:
    return "\n".join([
        f"# 规则覆盖巡检 · {run_date} · FAIL", "",
        f"- 生成时间：{now_local().isoformat()}（Asia/Shanghai）",
        f"- 命名空间：{mode}", f"- 失败轮次：第 {attempt} 次（重试上限 {MAX_RETRY}）",
        f"- 错误：{err[:500]}", "",
        "失败不静默：本 doc 即留痕；同时写 logs/coverage-daily.log 并向 stderr 输出。",
        "本次未产生任何 ai_roster 写入。", "",
    ])


# ───────────────────────── 主流程 ─────────────────────────
def run_check(conn, run_date: str, prefix: str, mode: str,
              snap_override: dict | None = None, dry_run: bool = False,
              failpoint: str = "") -> dict:
    for attempt in range(1, MAX_RETRY + 2):
        try:
            if failpoint == "read":
                raise RuntimeError("INJECTED FAILPOINT read：模拟依赖不可达（失败演练，非真实故障）")
            snap = snap_override if snap_override is not None else coverage_snapshot(conn)
            streaks, _ = prior_streaks(conn, prefix)
            result = evaluate(snap, streaks)
            generated_at = now_local().isoformat()
            body = render(run_date, snap, result, generated_at, mode)
            out = {"run_date": run_date, "mode": mode, "consistent": result["consistent"],
                   "diffs": len(result["diffs"]), "notices": len(result["notices"]),
                   "global_count": snap["global_count"], "dry_run": dry_run}
            if not dry_run:
                seq = next_seq(conn, prefix, run_date.replace("-", ""))
                path = f"{prefix}{run_date.replace('-', '')}-{seq:02d}.md"
                write_doc(conn, path, body, f"规则覆盖巡检 {run_date} ({mode})")
                out["doc"] = path
            local_log({"ts": generated_at, "level": "ok", **out})
            return out
        except Exception as exc:  # R3：失败留痕，不静默
            err = f"{type(exc).__name__}: {exc}"
            if attempt <= MAX_RETRY:
                local_log({"ts": now_local().isoformat(), "level": "retry",
                           "mode": mode, "attempt": attempt, "error": err[:300]})
                time.sleep(1)
                continue
            try:
                seq = next_seq(conn, prefix, run_date.replace("-", ""))
                write_doc(conn, f"{prefix}{run_date.replace('-', '')}-{seq:02d}-FAIL.md",
                          render_fail(run_date, err, mode, attempt),
                          f"规则覆盖巡检 {run_date} FAIL ({mode})")
            except Exception as ie:
                err += f" | fail-doc 写入失败: {type(ie).__name__}: {ie}"
            local_log({"ts": now_local().isoformat(), "level": "fail",
                       "mode": mode, "attempt": attempt, "error": err[:500]})
            print(f"[coverage-daily] FAIL {run_date}: {err}", file=sys.stderr)
            return {"run_date": run_date, "mode": mode, "fail": True, "error": err[:500]}


def verify_scenarios(conn) -> list[dict]:
    """三场景排演：缺失记录 → 人工补齐后一致 → 连跑 3 次出 notice。全在内存 fixture。"""
    reg = "rule-entity-registry"
    # 单一测试 AI，避免“补齐一个另一个仍缺”导致 S2 无法一致。
    pristine = {"preset_keys": [reg], "agents": [
        {"id": "trae-cn", "role": "worker", "rules_refs": []},
    ]}
    filled = {"preset_keys": [reg], "agents": [
        {"id": "trae-cn", "role": "worker", "rules_refs": [reg]},  # 模拟人工补齐
    ]}
    # 第二组独立 key，专跑连续 3 次差异（不与 S1/S2 串味）
    streak = {"preset_keys": [reg], "agents": [
        {"id": "opencode", "role": "worker", "rules_refs": []},
    ]}

    plans = [
        ("2026-12-01", pristine, "S1 缺失被记录"),
        ("2026-12-02", filled,   "S2 人工补齐后一致"),
        ("2026-12-03", streak,   "S3a 连续差异 1/3"),
        ("2026-12-04", streak,   "S3b 连续差异 2/3"),
        ("2026-12-05", streak,   "S3c 连续差异 3/3 → notice"),
    ]
    results = []
    for date, fixture, label in plans:
        snap = snapshot_from_fixture(fixture)
        r = run_check(conn, date, VERIFY + "selftest-", "verify-selftest", snap_override=snap)
        r["label"] = label
        results.append(r)
        print(f"  {label}: diffs={r.get('diffs')} notices={r.get('notices')} doc={r.get('doc','-')}")
    return results


def selfcheck() -> int:
    # 只看 selfcheck 定义之前的代码，避免自检语句里的字面量造成自指误报
    src = Path(__file__).read_text(encoding="utf-8").split("def selfcheck()", 1)[0]
    bad = []
    if re.search(r"\bagent_coverage_fill\s*\(", src):
        bad.append("发现 agent_coverage_fill 调用")
    if re.search(r"\b(update|insert|delete)\s+(into\s+)?mem\.ai_roster", src, re.I):
        bad.append("发现对 mem.ai_roster 的写操作")
    if re.search(r"^\s*(from\s+\.?collab|import\s+collab)\b", src, re.M | re.I):
        bad.append("发现 import collab")
    if bad:
        print("[selfcheck] FAIL: " + "; ".join(bad), file=sys.stderr)
        return 2
    print("[selfcheck] OK: 无 fill 调用 / 无 ai_roster 写入 / 无 collab import")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="每日规则覆盖巡检（只读）")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--run", action="store_true", help="生产日报")
    g.add_argument("--show", action="store_true", help="打印当前快照")
    g.add_argument("--verify", action="store_true", help="三场景排演")
    g.add_argument("--selfcheck", action="store_true", help="红线自检")
    ap.add_argument("--date", default="", help="覆盖运行日期 YYYY-MM-DD")
    ap.add_argument("--dsn", default="", help="DSN 覆盖（仅排演/排障）")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--failpoint", default="", help="read：注入失败演练")
    args = ap.parse_args()

    if args.selfcheck:
        return selfcheck()

    dsn = get_dsn(args.dsn)
    if not dsn:
        print("[coverage-daily] 无 DSN（env / --dsn / .env 均空）", file=sys.stderr)
        return 2
    run_date = args.date or now_local().strftime("%Y-%m-%d")

    try:
        conn = psycopg.connect(dsn)
    except Exception as exc:
        local_log({"ts": now_local().isoformat(), "level": "fail", "error": f"connect: {exc}"[:400]})
        print(f"[coverage-daily] 连接失败: {exc}", file=sys.stderr)
        return 2

    try:
        if args.show:
            print(json.dumps(coverage_snapshot(conn), ensure_ascii=False, indent=2))
            return 0
        if args.verify:
            results = verify_scenarios(conn)
            ok = (results[0]["diffs"] > 0 and results[1]["consistent"] and
                  results[-1]["notices"] >= 1)
            print(f"[verify] {'OK' if ok else 'FAIL'}: S1 有记录 / S2 一致 / S3 notice")
            return 0 if ok else 3
        out = run_check(conn, run_date, DAILY, "prod", dry_run=args.dry_run,
                        failpoint=args.failpoint)
        print(json.dumps(out, ensure_ascii=False))
        return 0 if not out.get("fail") else 2
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
