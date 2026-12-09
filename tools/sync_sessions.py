"""会话采集写库层（mem.conv + mem.conv_message + mem.sync_state）。

用法：
    python tools/sync_sessions.py --dry-run                # 只报数字，不写库
    python tools/sync_sessions.py                          # 增量写
    python tools/sync_sessions.py --source pi --full       # 全量重扫 Pi
    python tools/sync_sessions.py --source catpaw           # 妙手（CatPaw）本地会话
    python tools/sync_sessions.py --with-tools             # 连工具输出一起入库
    python tools/sync_sessions.py --migrate                # 先建游标表与 conv.meta 列

2026-12-09 新增 `--source catpaw`：妙手会话正文只在本地 SQLite 里（云端 history
实测一律 400），compose 只读挂载 `/root/.catpaw-memory`；采集先拍一致性快照
（宿主妙手在写、WAL 模式，直读会报 database disk image is malformed）。
配套入口：面板按钮、MCP 工具 conv_sync_catpaw（同一份实现，见 app/conv_tools.py）。

判据（怎么算成功）：
  1) 输出里 convs/messages 有非零增量，且 `mem.sync_state` 的 cursor 前移；
  2) 同一轮连跑两次，第二次 messages 必须为 0（omni_id 幂等，不产生副本）；
  3) 面板「会话」页按来源 pi / paseo / catpaw 能列出条目，详情能翻出正文。

安全：只 INSERT 与按主键 UPSERT，不删不改其它来源的行；
      消息 omni_id 号段 Pi=8.1e16 / Paseo=8.2e16 / catpaw=8.3e16，
      都在 omnihist 的 1..7.2e16 之外。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import psycopg

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from app.session_sources import (  # noqa: E402
    CATPAW_BAND, PI_BAND, PASEO_BAND, catpaw_db, catpaw_root, message_id,
    paseo_root, pi_root, scan_catpaw, scan_paseo, scan_pi, cursor_of,
)

MIGRATION = REPO / "migrations" / "2026-11-30-session-sync.sql"


def _load_dsn() -> str:
    dsn = os.getenv("MEM_DSN")
    if dsn:
        return dsn
    for env_file in (REPO / ".env", REPO / "docker" / ".env"):
        if env_file.exists():
            for line in env_file.read_text(encoding="utf-8-sig").splitlines():
                if line.startswith("MEM_DSN="):
                    return line.split("=", 1)[1].strip()
    raise SystemExit("找不到 MEM_DSN：先设环境变量或 .env")


def apply_migration(conn) -> None:
    if not MIGRATION.exists():
        raise SystemExit(f"缺迁移文件：{MIGRATION}")
    with conn.cursor() as cur:
        cur.execute(MIGRATION.read_text(encoding="utf-8"))
    conn.commit()
    print(f"migrated: {MIGRATION.name}")


# 游标复用库里已有的 mem.sync_state(name, cursor, updated_at)：不另建一张游标表。
# 现有行 name='conv'/'msg' 用的就是这张表，采集器按 name='pi'/'paseo' 登记，cursor 存毫秒时间戳字符串。
def get_cursor(conn, source: str) -> int:
    with conn.cursor() as cur:
        cur.execute("select cursor from mem.sync_state where name = %s", (source,))
        row = cur.fetchone()
    raw = (row[0] if row else "") or ""
    return int(raw) if raw.strip().isdigit() else 0


def save_cursor(conn, source: str, cursor: int) -> None:
    """游标只前移不回退（greatest）；sync_state 没有备注列，就不造备注。"""
    with conn.cursor() as cur:
        cur.execute(
            """insert into mem.sync_state (name, cursor, updated_at)
               values (%s,%s,now())
               on conflict (name) do update set
                 cursor = greatest(mem.sync_state.cursor::bigint, excluded.cursor::bigint)::text,
                 updated_at = now()""",
            (source, str(int(cursor))),
        )


def linked_message_counts(conn) -> dict[str, int]:
    """Paseo 卡片要显示底层会话的条数：一次查好，避免逐张卡片打库。"""
    with conn.cursor() as cur:
        cur.execute("select id, message_count from mem.conv")
        return {row[0]: int(row[1] or 0) for row in cur.fetchall()}


UPSERT_CONV = """
insert into mem.conv
  (id, source, external_id, title, project, cwd, model,
   created_at, updated_at, message_count, snippet, hash, user_id, meta)
values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
on conflict (id) do update set
  source = excluded.source,
  external_id = excluded.external_id,
  -- 已 AI 摘要的会话：标题/摘要/摘要元数据以 AI 结果为准，重扫不覆盖
  -- （2026-12-09 事故：增量重扫把 120 条的 summary_ai 全冲掉了）。
  title = case when mem.conv.meta->>'summary_ai' = 'true'
               then mem.conv.title
               else coalesce(nullif(trim(excluded.title),''), mem.conv.title) end,
  project = excluded.project,
  cwd = excluded.cwd,
  model = coalesce(nullif(trim(excluded.model),''), mem.conv.model),
  created_at = coalesce(excluded.created_at, mem.conv.created_at),
  updated_at = coalesce(excluded.updated_at, mem.conv.updated_at),
  message_count = greatest(excluded.message_count, mem.conv.message_count),
  snippet = case when mem.conv.meta->>'summary_ai' = 'true'
                 then mem.conv.snippet else excluded.snippet end,
  hash = excluded.hash,
  -- 只把旧行的三个摘要键补回来（新值没有对应键时），其余以新扫描为准。
  -- 注意不能写 (old - keys) || new：减完键就再也补不回来了。
  meta = excluded.meta || jsonb_strip_nulls(jsonb_build_object(
            'summary_ai', mem.conv.meta->'summary_ai',
            'summary_at', mem.conv.meta->'summary_at',
            'summary_model', mem.conv.meta->'summary_model'))
"""

INSERT_MESSAGE = """
insert into mem.conv_message
  (omni_id, conversation_id, seq, role, kind, created_at, text, content_hash, meta, synced_at)
values (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb, now())
on conflict (omni_id) do nothing
"""


def write_convs(conn, convs: list[dict], band: int, user_id: str) -> tuple[int, int]:
    conv_n = msg_n = 0
    with conn.cursor() as cur:
        for conv in convs:
            cur.execute(UPSERT_CONV, (
                conv["id"], conv["source"], conv["external_id"], conv["title"],
                conv["project"], conv["cwd"], conv["model"],
                conv["created_at"], conv["updated_at"], conv["message_count"],
                conv["snippet"], conv["hash"], user_id,
                json.dumps(conv.get("meta") or {}, ensure_ascii=False),
            ))
            conv_n += 1
            payload = []
            for row in conv.get("messages") or []:
                omni_id = message_id(band, conv["source"], conv["id"], int(row["seq"]), row["role"])
                payload.append((
                    omni_id, conv["id"], int(row["seq"]), row["role"], row.get("kind") or "text",
                    row.get("created_at"), row.get("text") or "", row.get("content_hash") or "",
                    json.dumps(row.get("meta") or {}, ensure_ascii=False),
                ))
            if payload:
                cur.executemany(INSERT_MESSAGE, payload)
                msg_n += len(payload)
    conn.commit()
    return conv_n, msg_n


def main() -> int:
    ap = argparse.ArgumentParser(description="Paseo / Pi 会话采集")
    ap.add_argument("--source", default="all", choices=["pi", "paseo", "catpaw", "all"])
    ap.add_argument("--dry-run", action="store_true", help="只报数字，不写库")
    ap.add_argument("--full", action="store_true", help="忽略游标，全量重扫")
    ap.add_argument("--with-tools", action="store_true", help="Pi 的工具输出也入库")
    ap.add_argument("--limit", type=int, default=0, help="每个来源最多处理多少条会话")
    ap.add_argument("--migrate", action="store_true", help="先执行建表迁移")
    ap.add_argument("--pi-root", default=None)
    ap.add_argument("--paseo-root", default=None)
    ap.add_argument("--catpaw-root", default=None, help="妙手会话库目录（默认读 CATPAW_MEMORY_DIR）")
    ap.add_argument("--user", default=os.getenv("MEM_DEFAULT_USER", "owner"))
    args = ap.parse_args()

    conn = psycopg.connect(_load_dsn(), connect_timeout=8)
    try:
        if args.migrate:
            apply_migration(conn)

        roots = {
            "pi": Path(args.pi_root) if args.pi_root else pi_root(),
            "paseo": Path(args.paseo_root) if args.paseo_root else paseo_root(),
            "catpaw": Path(args.catpaw_root) if args.catpaw_root else catpaw_root(),
        }
        targets = ["pi", "paseo", "catpaw"] if args.source == "all" else [args.source]
        totals: list[str] = []

        for source in targets:
            root = roots[source]
            if not root.exists():
                print(f"[{source}] 目录不存在：{root}（跳过）")
                continue
            cursor = 0 if args.full else get_cursor(conn, source)
            if source == "pi":
                convs = scan_pi(root, cursor_ms=cursor, with_tools=args.with_tools, limit=args.limit)
                band = PI_BAND
            elif source == "paseo":
                convs = scan_paseo(root, linked_counts=linked_message_counts(conn), limit=args.limit)
                band = PASEO_BAND
            else:
                db_file = catpaw_db(root)
                if not db_file:
                    print(f"[{source}] 找不到 catpaw-memory-*.db：{root}（跳过）")
                    continue
                convs = scan_catpaw(db_file, cursor_ms=cursor, limit=args.limit)
                band = CATPAW_BAND

            messages = sum(len(c.get("messages") or []) for c in convs)
            new_cursor = max(cursor, cursor_of(convs))
            print(f"[{source}] convs={len(convs)} messages={messages} cursor={cursor}->{new_cursor} root={root}")

            if args.dry_run:
                continue
            conv_n, msg_n = write_convs(conn, convs, band, args.user)
            save_cursor(conn, source, new_cursor)
            # save_cursor 之后必须提交，否则连接关闭时回滚（游标静默丢失）
            conn.commit()
            totals.append(f"{source}: conv={conv_n} msg={msg_n}")

        if args.dry_run:
            print("dry-run：未写库。去掉 --dry-run 才真写。")
        else:
            with conn.cursor() as cur:
                cur.execute(
                    """select c.source, count(distinct c.id) as convs,
                              coalesce(sum(x.n),0) as msgs, max(c.updated_at)::timestamptz::text as last
                       from mem.conv c
                       left join (select conversation_id, count(*) n from mem.conv_message_all group by 1) x
                              on x.conversation_id = c.id
                       where c.source in ('pi','paseo','catpaw')
                       group by c.source order by c.source"""
                )
                for row in cur.fetchall():
                    print(f"库里现状 [{row[0]}] convs={row[1]} msgs={row[2]} last={row[3]}")
            print("written:", "; ".join(totals) if totals else "无")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
