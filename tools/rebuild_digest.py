"""从 mem.live_event 重建「会话级摘要（digest）」并写回 mem.doc。

为什么需要（2026-11-21，技术副总 / 定）：
  插件的收工写回有两条腿：
    /ingest  -> mem.live_event（逐条全文）+ mem.conv（会话级 300 字摘要）
    /remember -> mem.doc（digest，检索用）
  08:43–08:47 服务不在，7 次 /remember 失败，digest 没了；但 live_event 里
  的 assistant 正文是齐的。所以 digest 不必「补原文」，可以随时重建。

用法（可复跑、幂等）：
  python tools/rebuild_digest.py --conversation dsh:session-xxx --dry-run
  python tools/rebuild_digest.py --conversation dsh:session-xxx --apply
  python tools/rebuild_digest.py --since "2026-11-21 08:30" --until "2026-11-21 08:55" --apply

幂等做法：
  以 (conversation_id, seq) 生成稳定标题 `rebuild <conv8> s<seq>`，写库前先查
  mem.doc 里同标题是否已存在；存在则跳过（不覆盖历史）。

判据（怎么算完）：
  1) --apply 后打印 written=N skipped_existing=M failed=K；
  2) 复跑同范围，written 必须为 0、skipped_existing 必须等于上一轮 written+skipped；
  3) 抽查 mem.doc 里标题 `rebuild %` 的行数 == 期望条数。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import psycopg

REPO = Path(__file__).resolve().parents[1]
DIGEST_CHARS = 300


def _load_dsn() -> str:
    dsn = os.getenv("MEM_DSN")
    if dsn:
        return dsn
    env_file = Path(os.getenv("MEM_ENV_FILE") or (REPO / ".env"))
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            if line.startswith("MEM_DSN="):
                return line.split("=", 1)[1].strip()
    raise SystemExit("找不到 MEM_DSN：先设环境变量或 .env")


def digest_of(text: str) -> str:
    """一句话摘要：压掉空行与多余空白，保留开头 DIGEST_CHARS 个字符。"""
    flat = " ".join((text or "").split())
    return flat[:DIGEST_CHARS]


def post_json(url: str, payload: dict, timeout: int = 20) -> tuple[int, dict]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        return exc.code, {"error": exc.read().decode("utf-8", "replace")[:200]}
    except Exception as exc:  # 网络层
        return 0, {"error": str(exc)[:200]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=os.getenv("MEM_BASE_URL", "http://127.0.0.1:41012"))
    ap.add_argument("--conversation", default="")
    ap.add_argument("--since", default="")
    ap.add_argument("--until", default="")
    ap.add_argument("--role", default="assistant")
    ap.add_argument("--limit", type=int, default=0, help="0 = 不限")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    where = ["role = %s"]
    params: list = [args.role]
    if args.conversation:
        where.append("conversation_id = %s")
        params.append(args.conversation)
    if args.since:
        where.append("created_at >= %s")
        params.append(args.since)
    if args.until:
        where.append("created_at <= %s")
        params.append(args.until)
    sql = (
        "select conversation_id, seq, role, text, created_at from mem.live_event "
        "where " + " and ".join(where) + " order by conversation_id, seq"
    )
    if args.limit:
        sql += f" limit {int(args.limit)}"

    written = skipped = failed = 0
    with psycopg.connect(_load_dsn(), connect_timeout=8) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        print(f"candidates={len(rows)} apply={args.apply}")
        with conn.cursor() as cur:
            for conv, seq, role, text, created in rows:
                digest = digest_of(text)
                if not digest:
                    skipped += 1
                    continue
                short = conv.replace("dsh:", "").replace("session-", "")[:8]
                title = f"rebuild {short} s{seq}"
                # 兼容 2026-11-21 09:30 之前用过的旧标题（短 id 取成了 "session-"），
                # 否则同一 (conversation, seq) 会重复写一条。
                legacy = f"rebuild {conv.replace('dsh:', '')[:8]} s{seq}"
                cur.execute("select 1 from mem.doc where title in (%s, %s) limit 1", (title, legacy))
                if cur.fetchone():
                    skipped += 1
                    conn.commit()
                    continue
                if not args.apply:
                    print(f"  [dry] {title} chars={len(digest)} at={created}")
                    written += 1
                    continue
                status, data = post_json(
                    f"{args.base_url}/remember",
                    {"text": digest, "kind": "event", "title": title, "topics": "rebuild-digest"},
                )
                ok = status == 200 and bool(data.get("ok", True))
                if ok:
                    written += 1
                else:
                    failed += 1
                    print(f"  fail {title} status={status} {data.get('error', '')}")
                conn.commit()
    print(f"written={written} skipped_existing={skipped} failed={failed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
