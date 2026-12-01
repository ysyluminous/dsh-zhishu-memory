"""队列去渣：把定时任务流水、探活记录、重复项标成 triaged_skip。

    python tools/triage_queue.py                 # 只看，不动库
    python tools/triage_queue.py --apply         # 真写库
    python tools/triage_queue.py --apply --limit 50   # 只处理前 50 条（分批）

为什么要有这一步：305 条 pending 会话里，230 条是 `[Scheduled routine ...]`
定时任务的执行流水（同一个 routine「每小时盯一次作息」重复 80 次），
如果直接送进抽取，会生成 230 条几乎一样的记忆，把库污染成噪声。
垃圾判定必须走规则、不调模型——让 1.5B 模型决定「这条值不值得记」等于把队列交给运气。

状态口径（queue_item.status 无 CHECK 约束，可自由加）：
    pending       待处理
    triaged_skip  规则判定为渣，跳过抽取（本脚本产物，reason 记在 meta）
    ready         已抽取完成
    skipped       历史上人工/其他规则跳过

只改 status 与 meta，不删行、不改 source_type，随时可回滚（--revert）。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import MEM_DSN  # noqa: E402

# ---------------------------------------------------------------- 判定规则
# 每条规则 = (代号, 说明, 判定函数)。判定函数只吃 (title, message_count)，返回 bool。
# 顺序即优先级，命中第一条就停，便于统计各规则贡献。

RE_SCHEDULED = re.compile(r"\[Scheduled routine", re.I)
RE_THREAD_SELF = re.compile(r"\[Thread you opened yourself", re.I)
RE_PROBE = re.compile(r"connection check|reply with ok|health ?check|pong", re.I)
RE_EMPTY_TITLE = re.compile(r"^(untitled|new session|新会话|无标题)?$", re.I)

# 队列标题带渠道前缀，如 `mausbot: [Scheduled routine "..."]`、`opencode: New session - ...`。
# 规则必须作用在前缀之后，否则 230 条流水一条也命中不了（这是第一版的 bug）。
RE_CHANNEL_PREFIX = re.compile(r"^[a-z][a-z0-9_\-]{1,20}:\s*", re.I)


def _strip_channel(title: str) -> str:
    return RE_CHANNEL_PREFIX.sub("", (title or "").strip(), count=1)


def _r_scheduled(title: str, mc: int | None) -> bool:
    return bool(RE_SCHEDULED.search(title))


def _r_thread_self(title: str, mc: int | None) -> bool:
    return bool(RE_THREAD_SELF.search(title))


def _r_probe(title: str, mc: int | None) -> bool:
    return bool(RE_PROBE.search(title))


def _r_empty_title(title: str, mc: int | None) -> bool:
    # `New session - 2026-11-12T01:53:38.711Z` 这类默认标题，时间戳部分剥掉再判
    core = re.sub(r"\s*-\s*\d{4}-\d{2}-\d{2}T[\d:.]+Z?\s*$", "", title).strip()
    return bool(RE_EMPTY_TITLE.match(core))


def _r_too_short(title: str, mc: int | None) -> bool:
    # 少于 2 条消息的会话不可能含决策/事实；但空标题已在上一条兜住，
    # 这里只兜「有标题但只有 1 条消息」的，单独成条便于复核。
    return mc is not None and mc < 2


RULES = [
    ("scheduled_routine", "定时任务执行流水", _r_scheduled),
    ("thread_self", "AI 自开线程", _r_thread_self),
    ("probe", "探活 / 连通性检查", _r_probe),
    ("empty_title", "空标题或无意义默认标题", _r_empty_title),
    ("too_short", "消息数 < 2", _r_too_short),
]

# cms 两类走纯规则档，不需要模型：summary 为空的资源直接跳过抽取，
# 书章只要正文就够。这里只挑出「summary 也为空」的真空项。
CMS_EMPTY_MAX = 20


def classify(item: dict, mc: int | None) -> tuple[str, str] | None:
    """返回 (rule_code, reason) 或 None（= 不是渣，应保留）。"""
    title = _strip_channel(item.get("title") or "")
    st = item.get("source_type") or ""

    if st == "conversation":
        for code, desc, fn in RULES:
            if fn(title, mc):
                return code, desc
        return None

    if st in ("cms_resource", "cms_book_chapters"):
        summary = (item.get("summary") or "").strip()
        if len(summary) < CMS_EMPTY_MAX:
            return "cms_empty", f"summary 不足 {CMS_EMPTY_MAX} 字，无内容可抽"
        return None

    return None


# ---------------------------------------------------------------- 主流程
SELECT_SQL = """
select q.id, q.source_type, q.source_id, q.title, q.summary, q.meta,
       cv.message_count
from mem.queue_item q
left join mem.conv cv on cv.id = q.source_id::text
where q.status = 'pending'
  and (%(source)s = '' or q.source_type = %(source)s)
order by q.priority asc, q.created_at asc
limit %(limit)s
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真写库；不加只打印")
    ap.add_argument("--revert", action="store_true", help="把 triaged_skip 还原成 pending")
    ap.add_argument("--source", default="", help="只处理某类 source_type")
    ap.add_argument("--limit", type=int, default=1000)
    ap.add_argument("--show", type=int, default=8, help="每类抽样打印几条")
    args = ap.parse_args()

    with psycopg.connect(MEM_DSN, connect_timeout=8) as mem:
        with mem.cursor() as cur:
            if args.revert:
                cur.execute(
                    "update mem.queue_item set status='pending', updated_at=now() "
                    "where status='triaged_skip' returning id"
                )
                n = len(cur.fetchall())
                mem.commit()
                print(f"已还原 {n} 条 triaged_skip -> pending")
                return

            cur.execute(SELECT_SQL, {"source": args.source, "limit": args.limit})
            cols = ["id", "source_type", "source_id", "title", "summary", "meta", "message_count"]
            rows = [dict(zip(cols, r)) for r in cur.fetchall()]

            buckets: dict[str, list[dict]] = {}
            keep: list[dict] = []
            for it in rows:
                hit = classify(it, it.get("message_count"))
                if hit:
                    code, reason = hit
                    it["_code"], it["_reason"] = code, reason
                    buckets.setdefault(code, []).append(it)
                else:
                    keep.append(it)

            total = len(rows)
            junk = sum(len(v) for v in buckets.values())
            print(f"扫描 {total} 条 pending（source={args.source or '全部'}）")
            print(f"  判定为渣 {junk} 条，保留 {len(keep)} 条\n")

            if buckets:
                print("按规则分项：")
                for code, desc, _ in RULES:
                    items = buckets.get(code) or []
                    if items:
                        print(f"  {code:<18} {len(items):>4} 条   {desc}")
                for code in ("cms_empty",):
                    items = buckets.get(code) or []
                    if items:
                        print(f"  {code:<18} {len(items):>4} 条   cms 无内容")
                print()

                if args.show > 0:
                    for code, items in buckets.items():
                        print(f"  --- {code} 抽样 ---")
                        for it in items[: args.show]:
                            print(f"    [{it['source_type'][:12]}] {str(it['title'])[:56]}")
                        print()

            if keep:
                print("保留项按类型：")
                by_type: dict[str, int] = {}
                for it in keep:
                    by_type[it["source_type"]] = by_type.get(it["source_type"], 0) + 1
                for st, n in sorted(by_type.items(), key=lambda x: -x[1]):
                    print(f"  {st:<20} {n}")

            if not args.apply:
                print("\n（只读模式。加 --apply 才会写库）")
                return

            if not buckets:
                print("\n没有要标记的项。")
                return

            marked = 0
            for code, items in buckets.items():
                ids = [it["id"] for it in items]
                reason = dict((c, d) for c, d, _ in RULES).get(code, "cms 无内容")
                # 三个参数都要显式 ::text / ::jsonb，否则 psycopg 推断不出类型
                # （jsonb_build_object 里裸 %s 会报 IndeterminateDatatype）。
                cur.execute(
                    """update mem.queue_item
                       set status='triaged_skip',
                           meta = coalesce(meta,'{}'::jsonb)
                                  || jsonb_build_object('triage_rule', %s::text,
                                                        'triage_reason', %s::text,
                                                        'triaged_at', now()::text),
                           updated_at = now()
                       where id = any(%s::text[]) and status='pending'""",
                    (code, reason, ids),
                )
                marked += cur.rowcount
                print(f"  写入 {code}: {cur.rowcount} 条")
            mem.commit()
            print(f"\n完成：{marked} 条标为 triaged_skip")
            cur.execute("select status,count(*) from mem.queue_item group by 1 order by 1")
            print("当前队列状态：")
            for st, n in cur.fetchall():
                print(f"  {st:<16} {n}")


if __name__ == "__main__":
    main()
