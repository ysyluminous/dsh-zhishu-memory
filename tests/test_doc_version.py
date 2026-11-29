"""版本管理 B 档自测（2026-11-29 用户定：查询先查最新，历史版本查得到、能过滤）。

覆盖四件事：
  1. 纯逻辑：标题归一、复审日解析、正文像更正的告警、时间串带 Z 能解析；
  2. 标记口径：同标题旧条 **只标不藏**，显式登记 supersede 的旧条才算「非当前版」；
  3. 读侧开关：`include_history=false` 默认不出被接替的旧条，`=true` 才放回来；
  4. 写侧：`register` 记复审日、到期才进清单，`project()` 可重复跑不产生第二份事实。

跑法：
  pytest tests/test_doc_version.py  或  python tests/test_doc_version.py
  连库部分连不上 mem 库时自动 skip；测试数据用独立 user_id（qa-version-*），跑完自清。
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402

from app import doc_version as dv  # noqa: E402
from app import service  # noqa: E402
from app.config import DATA_DIR, MEM_DSN  # noqa: E402

USER = "qa-version-20261129"
OTHER = "qa-version-b-20261129"
WORD = "CNVER20261129"           # 唯一词，避免命中真实数据
TITLE = "台本写作（版本用例）"
OLD = "cloud/qa-version-20261129/old.md"
NEW = "cloud/qa-version-20261129/new.md"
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


# ── 1. 纯逻辑 ──────────────────────────────────────────────────────────────
def check_pure() -> None:
    ok("标题归一：首尾空格与大小写同一口径", dv.topic_key("  台本写作 ") == dv.topic_key("台本写作"))
    ok("标题归一：大小写折叠", dv.topic_key("WO-A1 暴露面") == dv.topic_key("wo-a1 暴露面"))
    ok("复审日：合法日期原样", dv.parse_review_on("2026-12-15") == "2026-12-15")
    ok("复审日：带时间的截成日期", dv.parse_review_on("2026-12-15T10:00:00+08:00") == "2026-12-15")
    ok("复审日：斜杠写法归一", dv.parse_review_on("2026/12/15") == "2026-12-15")
    ok("复审日：压缩写法归一", dv.parse_review_on("20261215") == "2026-12-15")
    ok("复审日：非法值解析成空", dv.parse_review_on("2026-13-45") == "")
    ok("复审日：空值不报错", dv.parse_review_on("") == "" and dv.parse_review_on(None) == "")
    ok("时间串带 Z 能解析（夜里批入用 Z 记 ts）", dv._ts_to_dt("2026-11-29T04:10:00Z") is not None)
    ok("正文像更正且没登记接替 → 出告警",
       "supersedes" in dv.correction_warning("台本写作改成一人导播，不再双人", ""))
    ok("已登记接替 → 不再唠叨", dv.correction_warning("台本写作改成一人导播", "cloud/owner/old.md") == "")
    ok("普通正文 → 无告警", dv.correction_warning("今天跑了 41013 登录", "") == "")


def _mk(path: str, title: str, at: str) -> dict:
    return {"id": path, "type": "doc", "title": title, "at": at, "score": 1.0}


def check_flags() -> None:
    """标记口径：同标题只标不藏；显式接替才算非当前版（不连库，直接喂标记表）。"""
    orig = dv.flag_map
    try:
        dv.flag_map = lambda conn, user_id, paths: {
            "a/old.md": {"is_current": False, "superseded_by": "a/new.md", "versions": 2,
                         "newer_path": "a/new.md", "newer_at": "2026-11-29T00:00:00+08:00", "review_on": ""},
            "a/same-title-old.md": {"is_current": True, "superseded_by": "", "versions": 2,
                                    "newer_path": "a/same-title-new.md",
                                    "newer_at": "2026-11-29T00:00:00+08:00", "review_on": ""},
        }
        rows = [_mk("a/old.md", "台本写作", "2026-11-01T00:00:00+08:00"),
                _mk("a/same-title-old.md", "台本写作", "2026-11-02T00:00:00+08:00"),
                _mk("a/unrelated.md", "无关", "2026-11-03T00:00:00+08:00")]
        n = dv.annotate(None, USER, rows)
        old, same, other = rows
        ok("命中项被标注（条数）", n == 2)
        ok("显式接替的旧条标成非当前版并给出接替者",
           old.get("is_current") is False and old.get("superseded_by") == "a/new.md")
        ok("同标题旧条仍是当前版（不自动隐藏）", same.get("is_current") is True)
        ok("同标题旧条标出还有更新的那条", same.get("newer", {}).get("path") == "a/same-title-new.md")
        ok("版本数标出来", same.get("versions") == 2)
        ok("没登记的老条不贴任何版本字段",
           all(k not in other for k in ("is_current", "superseded_by", "newer", "versions")))
    finally:
        dv.flag_map = orig


def check_migration_matches_ddl() -> None:
    """代码里的 DDL 与迁移文件必须建同一批对象，防止「跑迁移后代码找不到表」。"""
    sql = (Path(__file__).resolve().parents[1] / "migrations" / "2026-11-29-doc-version.sql").read_text(encoding="utf-8")
    ddl = "\n".join(dv.DDL)
    for tbl in ("mem.supersede", "mem.doc_version"):
        ok(f"迁移与代码都建 {tbl}", tbl in sql and tbl in ddl)
    ok("代码 DDL 全部幂等（if not exists 或 or replace）",
       all(("if not exists" in d.lower()) or ("or replace" in d.lower()) for d in dv.DDL))
    ok("mem.doc 的归一标题索引语句能按名字定位（_flag_index 不按下标取语句）",
       any("doc_user_title_idx" in d for d in dv.DDL))


# ── 2. 连库：登记、标记、开关、到期 ────────────────────────────────────────
SEED = [(OLD, "旧口径：台本写作按双人导播执行", 30), (NEW, "新口径：台本写作改成一人导播", 1)]


def _seed_docs(conn) -> None:
    """直接往 mem.doc 塞两篇同标题文档（个人检索就读这张表，见 app/service.py:_personal_rows）。"""
    with conn.cursor() as cur:
        for path, text, days in SEED:
            body = f"{WORD} {text}"
            cur.execute(
                """insert into mem.doc (path, kind, title, body, hash, updated_at, user_id)
                   values (%s, 'rule', %s, %s, md5(%s), now() - (%s || ' days')::interval, %s)
                   on conflict (path) do update
                     set title = excluded.title, body = excluded.body,
                         hash = excluded.hash, updated_at = excluded.updated_at""",
                (path, TITLE, body, body, str(days), USER),
            )
    conn.commit()


def _sup_path() -> Path:
    return DATA_DIR / "audit" / "supersede.jsonl"


def _append_supersede(old: str, new: str) -> int:
    """往 supersede.jsonl 追加一条（记住原行数，用完按行数还原，同 rules.jsonl 的做法）。"""
    p = _sup_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = p.read_text(encoding="utf-8").splitlines() if p.exists() else []
    rec = {"superseded_id": old, "by_id": new, "at": datetime.now(timezone.utc).isoformat(),
           "actor": "qa", "reason": "版本用例：旧口径被新口径接替"}
    p.write_text("\n".join(lines + [json.dumps(rec, ensure_ascii=False)]) + "\n", encoding="utf-8")
    return len(lines)


def _restore_supersede(n_lines: int) -> None:
    p = _sup_path()
    if not p.exists():
        return
    lines = p.read_text(encoding="utf-8").splitlines()
    p.write_text("\n".join(lines[:n_lines]) + ("\n" if n_lines else ""), encoding="utf-8")


def cleanup() -> None:
    """测试数据自清：只动 qa-version-* 这两个 user_id 的行 + 自己追加的那行登记。"""
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            for tbl in ("doc_version", "supersede", "edge", "entity", "doc"):
                cur.execute(f"delete from mem.{tbl} where user_id in (%s, %s)", (USER, OTHER))
            cur.execute("delete from mem.doc where path like 'cloud/qa-version-%%'")
        c.commit()


def check_db() -> None:
    cleanup()
    today = date.today()

    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        _seed_docs(c)

        # 写侧登记：复审日、非法值只告警
        reg = dv.register(c, user_id=USER, new_id=NEW, old_id=OLD, event="supersede",
                          title=TITLE, kind="rule", review_on=today.isoformat(),
                          actor="qa", source="tests/test_doc_version.py")
        ok("登记版本成功", reg.get("ok") is True)
        ok("复审日按今天记上", reg.get("review_on") == today.isoformat())
        fut = dv.register(c, user_id=USER, new_id=NEW, event="register",
                          review_on=(today + timedelta(days=30)).isoformat(), actor="qa")
        ok("未来复审日也能记下", fut.get("ok") is True)
        bad = dv.register(c, user_id=USER, new_id=NEW, event="register",
                          review_on="明年再说", actor="qa")
        ok("非法复审日 → 告警且不写日期", bool(bad.get("warning")) and not bad.get("review_on"))

        # 标记口径：只登记新条时，同标题旧条也算当前版（不自动隐藏）
        flags = dv.flag_map(c, USER, [OLD, NEW])
        ok(f"两条都进标记表（拿到 {len(flags)} 条）", len(flags) == 2)
        ok("没登记接替时两条都算当前版",
           flags.get(OLD, {}).get("is_current") is True and flags.get(NEW, {}).get("is_current") is True)
        ok("旧条标出更新的在新条", flags.get(OLD, {}).get("newer_path") == NEW)
        ok("最新条不标 newer（自己就是最新）", flags.get(NEW, {}).get("newer_path") == "")
        ok("同标题版本数=2",
           flags.get(OLD, {}).get("versions") == 2 and flags.get(NEW, {}).get("versions") == 2)

        due = dv.review_due(c, USER)
        ok("到期复审清单出现今天这条", any(r["path"] == NEW for r in due))
        ok("未到期那条不在清单里",
           not any(r["path"] == NEW and r["review_on"] > today.isoformat() for r in due))

        # 跨用户不串
        ok("标记不跨用户（拿别人的 path 问别的用户 → 空）", dv.flag_map(c, OTHER, [OLD, NEW]) == {})
        with c.cursor() as cur:
            cur.execute(
                """insert into mem.doc (path, kind, title, body, hash, user_id)
                   values (%s, 'rule', %s, %s, md5(%s), %s)
                   on conflict (path) do update set title = excluded.title""",
                (f"cloud/{OTHER}/same.md", TITLE, f"{WORD} 别人的同标题文档",
                 f"{WORD} 别人的同标题文档", OTHER))
        c.commit()
        ok("版本数按用户隔离（USER 的计数不含别人的）",
           dv.flag_map(c, USER, [NEW]).get(NEW, {}).get("versions") == 2)

        # 接替登记 + 投影：JSONL → mem.supersede，可重复跑
        before = _append_supersede(OLD, NEW)
        try:
            dv.project(c)
            with c.cursor() as cur:
                cur.execute("select by_id, count(*) from mem.supersede where superseded_id = %s "
                            "group by by_id", (OLD,))
                row = cur.fetchone()
            ok("project 把 JSONL 的接替投影进 mem.supersede", bool(row) and row[0] == NEW)
            ok("project 重复跑不产生第二行", bool(row) and row[1] == 1)
            flags2 = dv.flag_map(c, USER, [OLD, NEW])
            ok("登记接替后旧条算非当前版", flags2.get(OLD, {}).get("is_current") is False)
            ok("非当前版给出接替者路径", flags2.get(OLD, {}).get("superseded_by") == NEW)
        finally:
            _restore_supersede(before)

    # 读侧开关：默认藏被接替的旧条，include_history 才放回
    before = _append_supersede(OLD, NEW)
    try:
        with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
            dv.project(c)
        d_now = service.search(f"{WORD} 台本写作", USER, limit=10)
        d_hist = service.search(f"{WORD} 台本写作", USER, limit=10, include_history=True)
        ids_now = [x.get("id") for x in d_now["results"]]
        ids_hist = [x.get("id") for x in d_hist["results"]]
        ok(f"默认（include_history=false）不返回被接替的旧条（ids={ids_now}）", OLD not in ids_now)
        ok("最新条照常返回", NEW in ids_now)
        ok("include_history=true 时旧条回来", OLD in ids_hist)
        ok("响应写明当前是哪种口径（顶层 include_history）",
           d_now["include_history"] is False and d_hist["include_history"] is True)
        ok("默认口径带一句提示（hints 里讲到 include_history）",
           any("include_history" in s for s in d_now.get("hints", [])))
        marked = [x for x in d_now["results"] if x.get("id") == NEW]
        ok("命中项带版本标记（is_current / versions）",
           bool(marked) and "is_current" in marked[0] and marked[0].get("versions") == 2)
    finally:
        _restore_supersede(before)


def _sup_lines() -> int:
    p = _sup_path()
    return len(p.read_text(encoding="utf-8").splitlines()) if p.exists() else 0


def main() -> int:
    print("[doc_version 自测]")
    n0 = _sup_lines()          # 进测试前的登记行数，跑完按它还原
    try:
        check_pure()
        check_flags()
        check_migration_matches_ddl()
        if db_available():
            check_db()
        else:
            print("  SKIP 连库部分（mem 库连不上，纯逻辑部分已跑完）")
    finally:
        cleanup()
        _restore_supersede(n0)      # 测试多出来的登记行清掉，真实登记原样
    if FAILS:
        print(f"\n未通过 {len(FAILS)} 项：{', '.join(FAILS)}")
        return 1
    print("\n全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
