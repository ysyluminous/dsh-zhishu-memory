"""逐会话 AI 摘要补录（2026-12-09）。

口径：**一次模型调用只处理一个会话**（用户明确禁止批量）。本脚本只是把
这些单会话调用并发跑起来省时间——每个任务的 prompt、上下文、验收、
task_run_log 都是独立的，跟面板上一条条点 conv_summarize_next 完全等价。

用法（容器内，DSN 已在环境变量里）：
    python tools/summarize_catpaw.py                 # 补齐所有缺摘要的会话
    python tools/summarize_catpaw.py --workers 4 --limit 8
    python tools/summarize_catpaw.py --source catpaw --retry-failed

幂等：meta.summary_ai='true' 的会话跳过；失败的不会打标，可重跑重试。
"""
from __future__ import annotations

import argparse
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.conv_tools import dsn_of, summarize_one  # noqa: E402

_print_lock = threading.Lock()
_ok = _fail = 0


def log(msg: str) -> None:
    with _print_lock:
        print(msg, flush=True)


def one(conv_id: str, timeout: float | None = None,
        max_tokens: int | None = None, model_row_id: str = "") -> tuple[str, bool, str]:
    import psycopg
    try:
        with psycopg.connect(dsn_of(), connect_timeout=10) as conn:
            with conn.cursor() as cur:
                res = summarize_one(cur, conv_id, model_row_id=model_row_id,
                                    timeout=timeout, max_tokens=max_tokens)
            conn.commit()
        if res.get("ok"):
            return conv_id, True, f"{(res.get('title') or '')[:44]}｜{res.get('model')}"
        return conv_id, False, (res.get("error") or "unknown")[:120]
    except Exception as e:
        return conv_id, False, f"{type(e).__name__}: {e}"[:160]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="catpaw")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="本轮最多处理多少条（0=不限）")
    ap.add_argument("--timeout", type=float, default=None, help="单次模型调用超时（秒），长会话放宽用")
    ap.add_argument("--max-tokens", type=int, default=None)
    ap.add_argument("--model", default="", help="指定模型行主键（如 mdl-xxxx），空=面板默认")
    args = ap.parse_args()

    import psycopg
    with psycopg.connect(dsn_of(), connect_timeout=10) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """select id from mem.conv
                    where source=%s and message_count > 0
                      and coalesce(meta->>'summary_ai','') <> 'true'
                    order by updated_at desc""",
                (args.source,))
            todo = [r[0] for r in cur.fetchall()]
    if args.limit:
        todo = todo[: args.limit]
    log(f"待补摘要 {len(todo)} 条，并发 {args.workers}")
    if not todo:
        return 0

    started = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(one, cid, args.timeout, args.max_tokens, args.model): cid
                   for cid in todo}
        for n, fut in enumerate(as_completed(futures), start=1):
            cid, ok, note = fut.result()
            global _ok, _fail
            if ok:
                _ok += 1
            else:
                _fail += 1
            log(f"[{n}/{len(todo)}] {'OK ' if ok else 'FAIL'} {cid[:24]} {note}")

    mins = (time.time() - started) / 60
    log(f"\n完成：成功 {_ok}，失败 {_fail}，用时 {mins:.1f} 分钟")
    return 0 if _fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
