"""版本管理（B 档，2026-11-29 用户定）：投影 + 当前版标记 + 到期复审。

为什么需要（用户原话：「以后查询先查最新，历史版本也要查得到、能过滤」）：
`mem.doc` 4642 篇里 30 天没动过的 128 篇和近 7 天的 676 篇混在一起排，正文含
「改成/更正/推翻」的有 764 篇，标题完全重复 27 组；而**旧条被谁接替**这件事只登记了
16 条（`supersede.jsonl`）。结果是 AI 查到旧结论就当真，把已被推翻的口径写回下游。

三件事，按 B 档口径（方案 docs/ops/version-scheme-20261129.md）：
  1. **投影**：JSONL 仍是唯一事实源（`supersede.jsonl` / `doc_history.jsonl`，append-only），
     这里把它们投影成 `mem.supersede` / `mem.doc_version` 两张小表，只给 SQL JOIN 和面板用，
     可重跑、不产生第二份事实；视图 `mem.doc_current` 把「是否当前版」一次算好。
  2. **读侧先查最新**：检索默认不返回被接替的旧条（沿用 app/visibility.py，本来就只隐藏不删），
     命中项额外带 `is_current` / `superseded_by` / `newer`，让 AI 看见「后面还有更新的」；
     显式 `include_history=true` 才把旧条放回来。**同标题的旧条不自动隐藏**：
     当年的结论可能是当时有效的，隐藏要用户确认，不能靠标题猜。
  3. **写侧闭合 + 到期复审**：`remember` 传 `review_on` 记复审日；正文像更正（含
     「改成/更正/推翻/不再/改为」）却没显式 `supersedes` 时返回告警，登记动作不自动做。

数据源路径：`DATA_DIR/audit/supersede.jsonl` 与 `doc_history.jsonl`（容器里 /data/audit）。
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from typing import Any

from . import jsonl as _jsonl
from .config import DATA_DIR

SUPERSEDE_PATH = DATA_DIR / "audit" / "supersede.jsonl"
HISTORY_PATH = DATA_DIR / "audit" / "doc_history.jsonl"

# 正文像「更正」的口径：沿用 docs/ops/version-scheme-20261129.md 取证用的判据（实测命中 764 篇）。
CORRECTION_RE = re.compile(r"改成|更正|推翻|不再|改为|作废|撤回|改口|以…为准|为准")
# 版本链只投影这两类事件（实测 doc_history.jsonl 2621 行里 update 10 + supersede 15 = 25 行）。
HISTORY_EVENTS = ("update", "supersede")

# 与 migrations/2026-11-29-doc-version.sql 保持一致：应用侧自建用于本地跑测与容器首启，
# 生产以迁移文件为准（同一套 DDL，都是 if not exists，重复执行不报错）。
DDL = (
    """create table if not exists mem.supersede (
         superseded_id text primary key,
         user_id       text        not null default 'owner',
         by_id         text        not null default '',
         reason        text        not null default '',
         actor         text        not null default '',
         ts            text        not null default '',
         source        text        not null default '',
         projected_at  timestamptz not null default now()
       )""",
    """create index if not exists supersede_user_idx
         on mem.supersede (user_id, superseded_id)""",
    """create table if not exists mem.doc_version (
         id           bigserial primary key,
         user_id      text        not null default 'owner',
         new_id       text        not null,
         old_id       text        not null default '',
         event        text        not null default 'register',
         title        text        not null default '',
         kind         text        not null default '',
         at           timestamptz,
         review_on    date,
         actor        text        not null default '',
         source       text        not null default '',
         note         text        not null default '',
         projected_at timestamptz not null default now(),
         constraint doc_version_event_ck check (event in ('update','supersede','register','rollback')),
         constraint doc_version_pair_ck  check (old_id = '' or old_id <> new_id)
       )""",
    """create unique index if not exists doc_version_pair_uk
         on mem.doc_version (user_id, new_id, event, old_id)""",
    """create index if not exists doc_version_new_idx
         on mem.doc_version (user_id, new_id)""",
    """create index if not exists doc_version_review_idx
         on mem.doc_version (review_on) where review_on is not null""",
    # 版本标记和「同标题有几篇」都按 (user_id, 标题归一) 匹配。mem.doc 没这个索引时
    # 每次检索都要顺扫整表（4642 行正文表），白给的开销。
    """create index if not exists doc_user_title_idx
         on mem.doc (user_id, lower(trim(coalesce(title, ''))))""",
    """create or replace view mem.doc_current as
       with g as (
         select d.user_id, d.path, d.kind, d.title, d.updated_at,
                count(*)          over w as ver_n,
                max(d.updated_at) over w as latest_at
         from mem.doc d
         window w as (partition by d.user_id, lower(trim(coalesce(d.title, ''))))
       )
       select g.user_id, g.path, g.kind, g.title, g.updated_at,
              (s.superseded_id is null)    as is_current,
              s.by_id                      as superseded_by,
              g.ver_n,
              (g.updated_at = g.latest_at) as is_latest,
              v.review_on                  as review_on,
              v.old_id                     as prev_id
       from g
       left join mem.supersede s on s.superseded_id = g.path and s.user_id = g.user_id
       left join lateral (
         select dv.review_on, dv.old_id
         from mem.doc_version dv
         where dv.user_id = g.user_id and dv.new_id = g.path
         order by dv.id desc
         limit 1
       ) v on true""",
)


# ── 纯函数（不连库，测试直接钉口径）──────────────────────────────────────────

def topic_key(title: str) -> str:
    """同主题折叠的键：标题去首尾空格转小写。空标题回落到空串（不参与折叠）。"""
    return (title or "").strip().lower()


def parse_review_on(value: Any) -> str:
    """复审日规范化成 YYYY-MM-DD；不合法就返回空串（调用方据此告警，不猜日期）。

    接受：2026-12-15 / 20261215 / 2026/12/15 / 带时间的 ISO 串。
    """
    s = str(value or "").strip()
    if not s:
        return ""
    s = s.replace("/", "-")
    if re.fullmatch(r"\d{8}", s):
        s = f"{s[:4]}-{s[4:6]}-{s[6:]}"
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if not m:
        return ""
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    except ValueError:
        return ""


def correction_warning(body: str, supersedes: str = "") -> str:
    """更正类写回没显式 supersedes → 返回告警文案；否则空串。

    只告警不登记：登记会让旧条从检索面消失，是用户 2026-11-29 明确要保留控制权的动作。
    """
    text = body or ""
    if (supersedes or "").strip():
        return ""
    if not CORRECTION_RE.search(text):
        return ""
    return ("正文像更正（命中 改成/更正/推翻/不再/改为 之一），但没传 supersedes："
            "旧版没被接替，检索面新旧并存。补 supersedes=<旧条 path> 才闭合版本链。")


def _read_jsonl(path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        if not path.exists():
            return out
        for line in _jsonl.lines(path):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if isinstance(rec, dict):
                out.append(rec)
    except Exception:
        return out
    return out


def _ts_to_dt(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    s = str(value or "").strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


# ── 投影与登记 ───────────────────────────────────────────────────────────────

def _ensure(conn) -> None:
    """建表建视图（幂等）。生产走 migrations/2026-11-29-doc-version.sql，这里兜底本地与容器首启。"""
    with conn.cursor() as cur:
        for sql in DDL:
            cur.execute(sql)
    conn.commit()


_ENSURED = False


def _ensured(conn) -> bool:
    """读侧每进程只建一次对象：检索里每条查询都跑一遍 DDL 是白给的开销。

    建失败返回 False（调用方跳过标注），不让版本层把检索拖挂。
    """
    global _ENSURED
    if _ENSURED:
        return True
    try:
        _ensure(conn)
        _ENSURED = True
    except Exception:
        return False
    return True


_INDEXED = False


def _flag_index(conn) -> None:
    """给 mem.doc 的「按用户 + 归一标题」分组补索引（每进程建一次，建不成就算了）。

    版本标记按归一标题分组，mem.doc 没这个表达式索引时每次检索都要顺扫整表：
    4642 篇现在几百毫秒能忍，涨到几万篇就是检索头上的一笔固定税负（2026-11-29 定）。
    """
    global _INDEXED
    if _INDEXED:
        return
    _INDEXED = True
    stmt = next((d for d in DDL if "doc_user_title_idx" in d), "")
    if not stmt:
        return
    try:
        with conn.cursor() as cur:
            cur.execute(stmt)
        conn.commit()
    except Exception:
        return


def _owner_map(cur, paths: list[str]) -> dict[str, str]:
    """按 mem.doc 查每条 path 属于谁；查不到的记进 __miss__（不猜身份，调用方据此跳过）。"""
    paths = [str(x) for x in paths if x]
    out: dict[str, str] = {}
    if not paths:
        return out
    cur.execute("select path, user_id from mem.doc where path = any(%s)", (paths,))
    for path, uid in cur.fetchall():
        out[str(path)] = str(uid)
    missing = [x for x in paths if x not in out]
    if missing:
        out["__miss__"] = missing
    return out


def project(conn, user_id: str = "", dry_run: bool = False) -> dict[str, Any]:
    """JSONL → 两张投影表。可重复跑（按主键 upsert），不删任何行。

    两条 JSONL 都没有 user_id 字段，身份一律按 mem.doc 的归属逐条判定；
    传 user_id 只表示「只重投影这个用户的行」，不会把别人的行改姓。
    查不到归属的条目直接跳过（记 skipped_no_doc），不猜身份。dry_run=True 只统计不写库。
    """
    _ensure(conn)
    sup_rows = [r for r in _read_jsonl(SUPERSEDE_PATH) if r.get("superseded_id")]
    ver_rows: list[dict[str, Any]] = []
    for r in _read_jsonl(HISTORY_PATH):
        if r.get("event") not in HISTORY_EVENTS:
            continue
        new_id = str(r.get("new_hash") or "").strip()  # supersede/approve 事件里 new_hash 放的是新 path
        if not new_id:
            continue
        ver_rows.append({
            "user_id": "",
            "new_id": new_id,
            "old_id": str(r.get("doc_id") or "").strip(),
            "event": str(r.get("event")),
            "at": _ts_to_dt(r.get("ts")),
            "actor": str(r.get("actor") or ""),
            "source": "doc_history.jsonl",
            "note": str(r.get("reason") or "")[:500],
        })

    skipped = 0
    src_sup = len(sup_rows)
    src_hist = len(ver_rows)
    # 身份一律按 mem.doc 的归属判定，传进来的 user_id 只当过滤器：
    # 早期写法是「传谁就把整批记成谁」，测试传个临时身份会把真实行改姓（2026-11-29 自测踩到）。
    with conn.cursor() as cur:
        owners = _owner_map(cur, [r["superseded_id"] for r in sup_rows]
                            + [r["new_id"] for r in ver_rows]
                            + [r["old_id"] for r in ver_rows])
        skipped = len(owners.get("__miss__", []))
        sup_rows = [r for r in sup_rows if owners.get(r["superseded_id"])]
        ver_rows = [r for r in ver_rows if owners.get(r["new_id"])]
        for r in sup_rows:
            r["user_id"] = owners[r["superseded_id"]]
        for r in ver_rows:
            r["user_id"] = owners[r["new_id"]]
        if user_id:
            sup_rows = [r for r in sup_rows if r["user_id"] == user_id]
            ver_rows = [r for r in ver_rows if r["user_id"] == user_id]

        if dry_run:
            return {"ok": True, "dry_run": True, "wrote_supersede": len(sup_rows),
                    "wrote_version": len(ver_rows), "source_supersede": src_sup,
                    "source_history": src_hist, "skipped_no_doc": skipped, **stats(conn)}

        for r in sup_rows:
            cur.execute(
                """insert into mem.supersede
                       (superseded_id, user_id, by_id, reason, actor, ts, source, projected_at)
                   values (%s, %s, %s, %s, %s, %s, %s, now())
                   on conflict (superseded_id) do update set
                       user_id = excluded.user_id,
                       by_id = excluded.by_id,
                       reason = excluded.reason,
                       actor = excluded.actor,
                       ts = excluded.ts,
                       source = excluded.source,
                       projected_at = now()""",
                (r["superseded_id"], r.get("user_id") or user_id, str(r.get("by_id") or ""),
                 str(r.get("reason") or "")[:500], str(r.get("actor") or ""),
                 str(r.get("ts") or ""), "supersede.jsonl"),
            )
        for r in ver_rows:
            cur.execute(
                """insert into mem.doc_version
                       (user_id, new_id, old_id, event, at, actor, source, note, projected_at)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, now())
                   on conflict (user_id, new_id, event, old_id) do update set
                       at = excluded.at,
                       actor = excluded.actor,
                       source = excluded.source,
                       note = excluded.note,
                       projected_at = now()""",
                (r["user_id"], r["new_id"], r["old_id"], r["event"], r["at"],
                 r["actor"], r["source"], r["note"]),
            )
    conn.commit()
    return {"ok": True, "wrote_supersede": len(sup_rows), "wrote_version": len(ver_rows),
            "source_supersede": src_sup, "source_history": src_hist,
            "skipped_no_doc": skipped, **stats(conn)}


def register(conn, *, user_id: str, new_id: str, old_id: str = "", event: str = "register",
             title: str = "", kind: str = "", at: Any = None, review_on: str = "",
             actor: str = "", source: str = "", note: str = "") -> dict[str, Any]:
    """登记一个版本（含复审到期日）。`review_on` 不合法时返回告警、不写日期。"""
    if not _ensured(conn):
        return {"ok": False, "error": "版本层对象不可用（mem.supersede / mem.doc_version 建不出来）"}
    new_id = (new_id or "").strip()
    old_id = (old_id or "").strip()
    if not new_id:
        raise ValueError("new_id 不能为空")
    if old_id and old_id == new_id:
        raise ValueError("old_id 与 new_id 不能是同一条")
    review = parse_review_on(review_on)
    warning = ""
    if str(review_on or "").strip() and not review:
        warning = f"review_on 不合法（{review_on}），本次未记复审日"
    with conn.cursor() as cur:
        cur.execute(
            """insert into mem.doc_version
                   (user_id, new_id, old_id, event, title, kind, at, review_on, actor, source, note, projected_at)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
               on conflict (user_id, new_id, event, old_id) do update set
                   title = excluded.title,
                   kind = excluded.kind,
                   at = coalesce(excluded.at, mem.doc_version.at),
                   review_on = coalesce(excluded.review_on, mem.doc_version.review_on),
                   actor = excluded.actor,
                   source = excluded.source,
                   note = excluded.note,
                   projected_at = now()""",
            (user_id, new_id, old_id, event, (title or "")[:200], (kind or "")[:40],
             _ts_to_dt(at), review or None, actor, source, (note or "")[:500]),
        )
    conn.commit()
    return {"ok": True, "new_id": new_id, "old_id": old_id, "event": event,
            "review_on": review, **({"warning": warning} if warning else {})}


def annotate(conn, user_id: str, rows: list[dict[str, Any]]) -> int:
    """给检索命中项补版本标记：is_current / superseded_by / newer / versions（就地改 rows）。

    只标注不删结果（口径：历史要查得到）。返回标注条数；任何一步失败都原样返回，
    检索不能因为版本层挂掉而不返回内容。
    """
    doc_paths = [str(r.get("id") or "") for r in rows
                 if r.get("type") == "doc" and r.get("id")]
    flags = flag_map(conn, user_id, doc_paths)
    if not flags:
        return 0
    for r in rows:
        _apply(r, flags)
    return sum(1 for p in doc_paths if p in flags)


def _apply(row: dict[str, Any], flags: dict[str, Any]) -> dict[str, Any]:
    """把版本标记贴到检索命中项上：newer_path 收成 {path, at}，其余按原键名给。"""
    f = flags.get(str(row.get("id") or ""))
    if not f:
        return row
    row["is_current"] = bool(f.get("is_current"))
    row["versions"] = int(f.get("versions") or 1)
    if not row["is_current"]:
        row["superseded_by"] = f.get("superseded_by") or ""
    if f.get("newer_path"):
        row["newer"] = {"path": f["newer_path"], "at": f.get("newer_at") or ""}
    if f.get("review_on"):
        row["review_on"] = f["review_on"]
    return row


def flag_map(conn, user_id: str, paths: list[str]) -> dict[str, dict[str, Any]]:
    """一批 path → 版本标记（is_current / superseded_by / newer_path / versions / review_on）。

    独立出来是给检索、看板、CLI 复用的同一份口径，避免面板和 MCP 各算各的。
    同标题按 title 归一（lower+trim），与 tools/mem_maint.py 夜里出清单的算法一致；
    user_id 是 SQL 硬条件，标记不会跨用户（红线：检索结果不跨用户）。
    """
    paths = [str(p) for p in paths if p]
    if not paths:
        return {}
    if not _ensured(conn):
        return {}
    _flag_index(conn)
    with conn.cursor() as cur:
        cur.execute(
            """select y.path, y.n, y.newest_path, y.newest_at,
                      (select s.by_id from mem.supersede s
                        where s.superseded_id = y.path and s.user_id = %s) as by_id,
                      (select v.review_on::text from mem.doc_version v
                        where v.new_id = y.path and v.user_id = %s and v.review_on is not null
                        order by v.at desc limit 1) as review_on
                 from (
                   select d.path, d.t, d.updated_at,
                          count(*) over w as n,
                          first_value(d.path) over w2 as newest_path,
                          max(d.updated_at) over w as newest_at
                     from (
                       select path, updated_at, lower(trim(coalesce(title, ''))) as t
                       from mem.doc
                       where user_id = %s
                     ) d
                     where d.t = any(
                             select lower(trim(coalesce(t2.title, '')))
                             from mem.doc t2
                             where t2.user_id = %s and t2.path = any(%s::text[])
                               and trim(coalesce(t2.title, '')) <> '')
                     window w as (partition by d.t),
                            w2 as (partition by d.t order by d.updated_at desc nulls last, d.path desc)
                 ) y
                 where y.path = any(%s::text[])""",
            (user_id, user_id, user_id, user_id, paths, paths),
        )
        out: dict[str, dict[str, Any]] = {}
        for path, n, newest_path, newest_at, by_id, review_on in cur.fetchall():
            newer_path = str(newest_path or "")
            out[str(path)] = {
                "is_current": by_id is None,
                "superseded_by": str(by_id or ""),
                "versions": int(n or 1),
                "newer_path": newer_path if int(n or 1) > 1 and newer_path != str(path) else "",
                "newer_at": newest_at.isoformat() if newest_at else "",
                "review_on": str(review_on or ""),
            }
    return out


def _db():
    """自己开一条连接。顶层不能 import service：service 已经 import 本模块，会成环。"""
    from .config import MEM_DSN
    from .service import _conn
    return _conn(MEM_DSN)


def user_flags(user_id: str) -> dict[str, dict[str, Any]]:
    """该用户全部版本标记（键 = path），给面板 / CLI 直接调，不必自己拼 paths。

    一次读全库分组：现在 4642 篇，一条窗口查询几百毫秒，面板翻页不必按页重算。
    """
    with _db() as c:
        if not _ensured(c):
            return {}
        with c.cursor() as cur:
            cur.execute("select path from mem.doc where user_id = %s", (user_id,))
            paths = [str(r[0]) for r in cur.fetchall()]
        return flag_map(c, user_id, paths)


def annotate_paths(user_id: str, rows: list[dict[str, Any]]) -> int:
    """按 `path` 字段就地标注版本标记（面板的行只有 path，没有检索结果里的 id）。

    口径与 annotate 一致，只是取键的字段不同：同一份 flag_map，同一套字段名。
    """
    paths = [str(r.get("path") or "") for r in rows if r.get("path")]
    if not paths:
        return 0
    with _db() as c:
        flags = flag_map(c, user_id, paths)
    if not flags:
        return 0
    for row in rows:
        f = flags.get(str(row.get("path") or ""))
        if not f:
            continue
        row["is_current"] = bool(f.get("is_current"))
        row["versions"] = int(f.get("versions") or 1)
        if not row["is_current"]:
            row["superseded_by"] = f.get("superseded_by") or ""
        if f.get("newer_path"):
            row["newer"] = {"path": f["newer_path"], "at": f.get("newer_at") or ""}
        if f.get("review_on"):
            row["review_on"] = f["review_on"]
    return len(paths)



def review_due(conn, user_id: str, today: str = "") -> list[dict[str, Any]]:
    """到期复审清单（review_on <= 今天），带当前正文标题。"""
    if not _ensured(conn):
        return []
    d = parse_review_on(today) or date.today().isoformat()
    with conn.cursor() as cur:
        cur.execute(
            """select v.new_id, v.title, v.kind, v.review_on, v.actor, v.note,
                      (s.superseded_id is null) as is_current,
                      d.updated_at
               from mem.doc_version v
               left join mem.supersede s on s.superseded_id = v.new_id and s.user_id = v.user_id
               left join mem.doc d on d.user_id = v.user_id and d.path = v.new_id
               where v.user_id = %s and v.review_on is not null and v.review_on <= %s::date
               order by v.review_on asc, v.id desc
               limit 200""",
            (user_id, d),
        )
        rows = cur.fetchall()
    return [
        {"path": r[0], "title": r[1], "kind": r[2], "review_on": r[3].isoformat() if r[3] else "",
         "actor": r[4], "note": r[5], "is_current": bool(r[6]),
         "doc_updated_at": r[7].isoformat() if r[7] else None}
        for r in rows
    ]


def stats(conn) -> dict[str, Any]:
    """版本层巡检数字（tools/mem_maint.py 夜里抄进日志）。"""
    if not _ensured(conn):
        return {}
    with conn.cursor() as cur:
        cur.execute("select count(*) from mem.supersede")
        sup = int(cur.fetchone()[0])
        cur.execute("select count(*) from mem.doc_version")
        ver = int(cur.fetchone()[0])
        cur.execute("select count(*) from mem.doc_version where review_on is not null")
        due_set = int(cur.fetchone()[0])
        cur.execute("""select count(*) from mem.doc_version v
                       where v.review_on is not null and v.review_on <= current_date""")
        due = int(cur.fetchone()[0])
        cur.execute("""select count(*) from mem.doc d
                       where exists (select 1 from mem.supersede s
                                     where s.superseded_id = d.path and s.user_id = d.user_id)""")
        hidden = int(cur.fetchone()[0])
        cur.execute("""select count(*) from (
                         select lower(trim(coalesce(title, ''))) as t
                         from mem.doc
                         group by 1 having count(*) > 1
                       ) x""")
        dup_titles = int(cur.fetchone()[0])
    return {
        "supersede_rows": sup,
        "version_rows": ver,
        "review_dates": due_set,
        "review_due": due,
        "superseded_docs": hidden,
        "dup_title_groups": dup_titles,
    }
