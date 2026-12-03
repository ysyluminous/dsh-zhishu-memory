#!/usr/bin/env python3
"""每晚对账（t-20261202-1d298a）：六项指标 + 差异自动进 issues 页。

产出 `data/audit/audit-YYYY-MM-DD.json`，字段固定；**只读**业务库，唯一写动作是
按 `app.issues.ensure_issue` 追加 issue 条目（不批量回填、不改任何业务数据）。

六项：
  ① doc Σkind=total        —— group by kind 求和 vs 直查 count(*)，不等即差异
  ② queue 状态分布        —— mem.queue_item.status 计数（漂移 = ready 单日夜变化 > 阈值）
  ③ gate 日活             —— mem.gate_log 当日调用数 / 会话数 / ok 率 / p95 延迟
  ④ supersede 链完整性    —— 每条 superseded_id 有且仅有一条链、projected_at 非空
  ⑤ 近重复 top            —— mem.extract 同 (source_item_id,kind) 的 n>1 组（无向量时的替代口径）
  ⑥ conv_message 断档天数 —— date(今天) - date(max(created_at))，>0 即断档

用法：
    python tools/nightly_audit.py                 # 跑并写 JSON；差异写 issues
    python tools/nightly_audit.py --dry-run       # 只出报告，不写 JSON / 不写 issues
    python tools/nightly_audit.py --date 2026-12-03
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402
from app.config import MEM_DSN  # noqa: E402
from app.issues import ensure_issue  # noqa: E402

TZ = timezone(timedelta(hours=8))
AUDIT_DIR = ROOT / "data" / "audit"
# 队列 ready 数日环比超过这个绝对值就报（避免夜间正常消化被当成故障）
QUEUE_READY_JUMP = 50
# 断档容忍：跨天边界时 max(created_at) 落在「昨天」属正常
GAP_TOLERANCE_DAYS = 1


def now_local() -> datetime:
    return datetime.now(TZ)


def q(cur, sql: str, args: tuple = ()) -> list[dict]:
    cur.execute(sql, args)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def one(cur, sql: str, args: tuple = ()):
    rows = q(cur, sql, args)
    return rows[0] if rows else {}


def _prev_ready(day: str):
    """读上一份 audit json 的 queue.ready —— 漂移检测不建表、不改数。"""
    from datetime import date as _d
    try:
        y = (_d.fromisoformat(day) - timedelta(days=1)).isoformat()
    except ValueError:
        return None
    p = AUDIT_DIR / f"audit-{y}.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("queue", {}).get("ready")
    except (OSError, json.JSONDecodeError):
        return None


def collect(conn, day: str) -> dict:
    """六项指标全在这一个函数里；SQL 口径与验收 SQL 一致。"""
    out: dict = {"day": day, "generated_at": now_local().isoformat(timespec="seconds")}
    with conn.cursor() as cur:
        # ① doc Σkind=total
        total = one(cur, "select count(*)::int c from mem.doc where user_id='owner'")["c"]
        kinds = q(cur, "select kind, count(*)::int c from mem.doc "
                       "where user_id='owner' group by kind order by c desc")
        sum_kind = sum(r["c"] for r in kinds)
        out["doc"] = {"total": total, "sum_kind": sum_kind, "diff": sum_kind - total,
                      "match": sum_kind == total, "kinds": kinds}

        # ② queue 状态分布（漂移用**自身历史快照**：读上一份 audit json，零建表）
        q_rows = q(cur, "select status, count(*)::int c from mem.queue_item "
                        "group by status order by c desc")
        dist = {r["status"]: r["c"] for r in q_rows}
        prev_ready = _prev_ready(day)
        ready = dist.get("ready", 0)
        out["queue"] = {"dist": dist, "ready": ready,
                        "prev_day_ready": prev_ready,
                        "ready_jump": (None if prev_ready is None else ready - prev_ready)}

        # ③ gate 日活
        g = one(cur, "select count(*)::int calls, count(distinct conversation_id)::int convs, "
                     "count(*) filter (where ok)::int oks, "
                     "coalesce(percentile_cont(0.95) within group (order by latency_ms),0)::float p95 "
                     "from mem.gate_log where created_at >= (%s)::timestamp "
                     "and created_at < ((%s)::date + 1)::timestamp", (day, day))
        g["ok_rate"] = round(g["oks"] / g["calls"], 4) if g["calls"] else None
        out["gate"] = g

        # ④ supersede 链完整性
        s = one(cur, "select count(*)::int total, count(distinct superseded_id)::int uniq_sup, "
                     "count(*) filter (where projected_at is not null)::int projected "
                     "from mem.supersede")
        bad = q(cur, "select superseded_id, count(*)::int n, "
                     "bool_and(projected_at is not null) as all_projected "
                     "from mem.supersede group by superseded_id "
                     "having count(*) > 1 or not bool_and(projected_at is not null)")
        out["supersede"] = {"total": s["total"], "uniq_sup": s["uniq_sup"],
                            "projected": s["projected"],
                            "dangling": len(bad), "broken": bad[:10],
                            "ok": (s["total"] == s["uniq_sup"] and s["projected"] == s["total"]
                                   and not bad)}

        # ⑤ 近重复 top（替代 cos≥0.9：无向量索引时用分组计数）
        dup = q(cur, "select source_item_id, kind, count(*)::int n "
                     "from mem.extract group by 1,2 having count(*)>1 order by n desc limit 10")
        dup_total = one(cur, "select count(*)::int groups, coalesce(sum(n-1),0)::int extra, "
                             "coalesce(max(n),0)::int max_n from ("
                             "select count(*) n from mem.extract group by source_item_id,kind) t")
        out["dup_extract"] = {"groups": dup_total["groups"], "extra_rows": dup_total["extra"],
                              "max_n": dup_total["max_n"], "top": dup}

        # ⑥ conv_message 断档天数
        m = one(cur, "select max(created_at) m, count(*)::int c from mem.conv_message")
        ma = one(cur, "select max(created_at) m, count(*)::int c from mem.conv_message_all")
        # 断档 = 「现在与对账日的较大者」减 max(created_at)；历史日重算不会出负数
        from datetime import date as _d
        try:
            d0 = _d.fromisoformat(day)
        except ValueError:
            d0 = now_local().date()
        ref = max(now_local().date(), d0)
        def gap(row):
            if not row.get("m"):
                return None
            return (ref - row["m"].astimezone(TZ).date()).days
        out["conv_gap"] = {
            "message": {"max_created_at": (m["m"].isoformat() if m.get("m") else None),
                        "count": m["c"], "gap_days": gap(m)},
            "message_all": {"max_created_at": (ma["m"].isoformat() if ma.get("m") else None),
                            "count": ma["c"], "gap_days": gap(ma)},
        }
    return out


def diffs(rec: dict) -> list[str]:
    """差异清单：空 = 全绿。"""
    d: list[str] = []
    if not rec["doc"]["match"]:
        d.append(f"doc Σkind({rec['doc']['sum_kind']}) != total({rec['doc']['total']})")
    jump = rec["queue"]["ready_jump"]
    if jump is not None and abs(jump) >= QUEUE_READY_JUMP:
        d.append(f"queue ready 日变化 {jump:+d}（阈值 ±{QUEUE_READY_JUMP}）")
    if rec["gate"]["calls"] == 0:
        d.append("gate 当日 0 次调用")
    elif rec["gate"]["ok_rate"] is not None and rec["gate"]["ok_rate"] < 0.95:
        d.append(f"gate ok 率 {rec['gate']['ok_rate']}")
    if not rec["supersede"]["ok"]:
        d.append(f"supersede 链异常：total={rec['supersede']['total']} "
                 f"uniq={rec['supersede']['uniq_sup']} projected={rec['supersede']['projected']} "
                 f"dangling={rec['supersede']['dangling']}")
    # 断档只对「当日对账」生效：回补历史日时用今天做基准，会把正常历史误报成断档。
    if rec["day"] == now_local().strftime("%Y-%m-%d"):
        for k in ("message", "message_all"):
            g = rec["conv_gap"][k]["gap_days"]
            if g is not None and g > GAP_TOLERANCE_DAYS:
                d.append(f"{k} 断档 {g} 天（max={rec['conv_gap'][k]['max_created_at']}）")
    return d


def write_issues(rec: dict, ds: list[str], dry: bool) -> list[str]:
    """差异非 0 → issues 条目。返回已写/将写的 issue_id 列表。"""
    ids = []
    for text in ds:
        iid = f"issue-nightly-audit-{rec['day']}"
        if dry:
            ids.append(iid)
            print(f"[dry-run] 将建 issue {iid}: {text}")
            continue
        ensure_issue(iid, f"每晚对账差异 {rec['day']}", project="memory-mcp",
                     summary=text, method="nightly-audit",
                     path=f"data/audit/audit-{rec['day']}.json")
        ids.append(iid)
    if not dry and ids:
        # 差异明细追加进摘要，面板上直接可读
        ensure_issue(ids[0], f"每晚对账差异 {rec['day']}", project="memory-mcp",
                     summary=" | ".join(ds), method="nightly-audit",
                     path=f"data/audit/audit-{rec['day']}.json")
    return ids


def main() -> int:
    args = [a for a in sys.argv[1:]]
    dry = "--dry-run" in args
    day = None
    for i, a in enumerate(args):
        if a == "--date" and i + 1 < len(args):
            day = args[i + 1]
    day = day or now_local().strftime("%Y-%m-%d")

    try:
        conn = psycopg.connect(MEM_DSN, connect_timeout=10)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"error": f"连库失败: {exc}"}, ensure_ascii=False))
        return 2
    try:
        rec = collect(conn, day)
    finally:
        conn.close()

    ds = diffs(rec)
    rec["diff_count"] = len(ds)
    rec["diffs"] = ds
    rec["issues_written"] = write_issues(rec, ds, dry)

    out_json = json.dumps(rec, ensure_ascii=False, indent=2)
    print(out_json)
    if not dry:
        AUDIT_DIR.mkdir(parents=True, exist_ok=True)
        p = AUDIT_DIR / f"audit-{day}.json"
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(out_json, encoding="utf-8")
        tmp.replace(p)
        print(f"\n[写入] {p}")
    else:
        print("\n[dry-run] 未写 JSON / 未写 issues")
    return 0


if __name__ == "__main__":
    sys.exit(main())
