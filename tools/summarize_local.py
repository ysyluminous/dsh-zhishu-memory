#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""summarize_local.py — 本地 Qwen 串行摘要 mem 条目（纯 chat 补全，不给工具）。

背景：本地 Qwen（127.0.0.1:8090，Qwen4-35B-A3B-Balanced）单槽；工具集大时
tool_calls 会退化成文本，纯 chat 补全稳定。本脚本只发纯 chat 请求，让 GPU
稳定做纯文本活。

用法：
    python tools/summarize_local.py --kind doc --limit 20
    python tools/summarize_local.py --kind doc --dry-run
    python tools/summarize_local.py --kind conv --limit 50
    python tools/summarize_local.py --kind doc --only-ids path1,path2  # 强制重跑指定条目

- --kind doc  : mem.doc（kind in event/artifact/note，正文 >200 字）
- --kind conv : mem.conv_message（text >200 字）
- --limit N   : 本次处理条数，默认 20，硬上限 50
- --dry-run   : 只列出将处理的条目，不调模型、不写文件
- --only-ids  : 逗号分隔的 id，只处理这些条目（强制重跑，不受断点集合限制）

输出：D:/temp/ai/dsh-zhishu-memory/summaries/<YYYYMMDD>.jsonl（追加写）
      字段 {id, path, summary, model, ms, reasoning_len, prompt_tokens,
            completion_tokens}；失败条目 summary=null 并附 error 字段。
断点：扫描 summaries/ 全部 jsonl（跨日续跑），已出现过的 id 直接跳过；
      --only-ids 可强制重跑指定条目。

行为：串行（本地单槽，绝不并发）；单条超时 180s（thinking 开启后变慢，2026-12-08 调）；
      失败重试 1 次（共 2 次尝试）；同一请求两次都失败则记录原因并继续下一条；
      连续 2 条失败则中止运行并报原因。

调用形态（2026-12-08 账号主要求改）：**思考必须开**——enable_thinking=true +
max_tokens=2048，思考走 message.reasoning_content，正文只取 message.content；
给足预算后正文不会被思考挤空（旧问题：512 token 全被思考吃光、finish=length、
正文为空）。思考会让 completion token 翻倍、耗时变慢（实测见 review 文档），
本地推理只是电费，可接受。clean_summary() 后处理保留（防模型把「思考过程」
写进正文前言，双保险）。

只读 mem（docker exec psql，复用 tools/mem_ro.py 模式，不引新凭据）；
不写 mem 库、不改文档、不调付费模型。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

BASE_URL = "http://127.0.0.1:8090/v1"
API_KEY = "zhishu-local"
MODEL = "Qwen4-35B-A3B-Balanced"
PROMPT = ("只输出一段不超过80字的摘要正文，概括下面内容的要点；"
          "不要输出\"思考过程/要点/字数/用户要求\"等任何前言；不要分行。")
TIMEOUT_S = 180          # 单条（单次尝试）超时（thinking 开启后变慢，2026-12-08 调）
RETRY = 1                # 失败重试 1 次 → 每条目最多 2 次尝试
BODY_CAP = 60000         # 正文截断上限（当前候选最大 54148 字，实际上不截断）
OUT_DIR = Path("D:/temp/ai/dsh-zhishu-memory/summaries")
CONTAINER = "zhishu-mem-pg"
DB = "mem"
KINDS = ("event", "artifact", "note")
PROGRESS_EVERY = 5       # 每 5 条打印进度
MAX_LIMIT = 50           # --limit 硬上限
CONSECUTIVE_FAIL_STOP = 2  # 连续 2 条失败 → 中止并报原因

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


def psql(sql: str) -> str:
    """只读查询：docker exec psql（与 tools/mem_ro.py 同模式，不引新凭据）。"""
    r = subprocess.run(
        ["docker", "exec", CONTAINER, "psql", "-U", "postgres", "-d", DB,
         "-A", "-t", "-P", "pager=off", "-c", sql],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
    )
    if r.returncode != 0:
        raise RuntimeError("psql 失败: " + (r.stderr or "")[:300])
    return r.stdout or ""


def _parse_json_agg(out: str) -> list:
    return json.loads(out) if out.strip() else []


def load_doc_candidates() -> list:
    """mem.doc 中 kind in (event/artifact/note) 且正文 >200 字的条目（按时间稳定排序）。"""
    out = psql(
        "select json_agg(row_to_json(t)) from ("
        " select path, title from mem.doc"
        " where kind in ('event','artifact','note') and char_length(body) > 200"
        " order by updated_at asc nulls last, path asc) t"
    )
    return _parse_json_agg(out)


def fetch_doc_bodies(paths: list) -> dict:
    if not paths:
        return {}
    lit = ",".join("'" + str(p).replace("'", "''") + "'" for p in paths)
    out = psql(
        "select json_agg(row_to_json(t)) from ("
        " select path, title, body from mem.doc"
        f" where path = any(ARRAY[{lit}]) order by path) t"
    )
    return {r["path"]: r for r in _parse_json_agg(out)}


def load_conv_candidates() -> list:
    """mem.conv_message 中 text >200 字的条目（按时间稳定排序）。"""
    out = psql(
        "select json_agg(row_to_json(t)) from ("
        " select omni_id, conversation_id from mem.conv_message"
        " where char_length(text) > 200"
        " order by created_at asc nulls last, omni_id asc) t"
    )
    return _parse_json_agg(out)


def fetch_conv_bodies(ids: list) -> dict:
    if not ids:
        return {}
    lit = ",".join(str(i) for i in ids)
    out = psql(
        "select json_agg(row_to_json(t)) from ("
        " select omni_id, conversation_id, text from mem.conv_message"
        f" where omni_id = any(ARRAY[{lit}]) order by omni_id) t"
    )
    return {str(r["omni_id"]): r for r in _parse_json_agg(out)}


def load_done_ids(out_file: Path) -> set:
    """断点：扫描 summaries/ 全部 *.jsonl 的 id（跨日续跑，文件少全读）；
    --out 指定的文件若不在 summaries/ 内也一并读入。"""
    done = set()
    files = sorted(OUT_DIR.glob("*.jsonl"), key=lambda p: p.name, reverse=True)
    if out_file not in files:
        files.append(out_file)
    for p in files:
        if not p.exists():
            continue
        try:
            fh = open(p, encoding="utf-8")
        except OSError:
            continue
        with fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if rec.get("id") is not None:
                    done.add(str(rec["id"]))
    return done


# 清洗：enable_thinking=true 后思考走 reasoning_content 通道，理论上不进正文；
# 但模型偶尔仍会吐思考链/前言（20261207.jsonl 里 40 条约 10 条中招，最长 813 字），
# 输出后统一后处理，保证「无前言、单段、≤80 字」。
_PREAMBLE_PREFIXES = ("思考过程", "要点：", "要点:", "分析：", "分析:",
                      "用户要求", "摘要：", "摘要:", "字数控制", "字数：")
_MD_PREFIX_RE = re.compile(r"^\s*(#{1,6}\s*|[-*+•]\s*|\d+[.、]\s*)")


def _strip_md_prefix(line: str) -> str:
    """去掉 markdown 标题/列表符号（保留文字）。"""
    return _MD_PREFIX_RE.sub("", line, count=1).strip()


def clean_summary(text: str) -> str:
    """后处理：去前言段落 → 去 markdown 符号 → 压缩空白 → 超 80 字截断。

    - 以「思考过程/要点：/分析：/用户要求/摘要：/字数控制」等开头的段落整段丢弃；
    - 正文中间以句号/分号引出的「要点：/分析：」连接词一并剥掉（出现即不合格的口径）；
    - markdown 标题（#）与列表符号（-/*/1.）剥掉，文字保留；
    - 空白（含换行）压成单空格，输出单段；
    - >80 字先按句号/分号截到 ≤80（截断点至少保留 40 字，否则硬截）；
      仍无合格断点就硬截 78 字加「…」。
    """
    if not text:
        return ""
    kept = []
    for para in text.splitlines():
        p = para.strip()
        if not p or p.startswith(_PREAMBLE_PREFIXES):
            continue
        kept.append(_strip_md_prefix(p))
    s = " ".join(kept)
    s = re.sub(r"\s+", " ", s).strip()
    # 正文中间的「要点：/分析：」连接词剥掉（正文里出现即不合格的口径）
    s = re.sub(r"(^|[。；])要点[:：]", r"\1", s)
    s = re.sub(r"(^|[。；])分析[:：]", r"\1", s)
    if len(s) <= 80:
        return s
    cut = max(s.rfind("。", 0, 80), s.rfind("；", 0, 80))
    if cut >= 40:  # 截断点太靠前宁可硬截，避免摘要被削成一句话
        return s[: cut + 1]
    return s[:78] + "…"


def call_qwen(content: str):
    """纯 chat 补全（不带 tools）。

    思考模式（2026-12-08 账号主要求）：enable_thinking=true + max_tokens=2048；
    思考走 message.reasoning_content（只计数、不进正文），正文只取 message.content。
    返回 (摘要文本, 耗时ms, reasoning_len, usage)。
    """
    body = {
        "model": MODEL,
        "messages": [{"role": "user", "content": PROMPT + "\n\n" + content}],
        "temperature": 0.0,
        "max_tokens": 2048,
        # 账号主要求打开思考：给足预算（2048），思考内容走 reasoning_content，
        # message.content 仍是干净正文（旧问题：512 被思考吃光、正文为空）
        "chat_template_kwargs": {"enable_thinking": True},
    }
    req = urllib.request.Request(
        BASE_URL + "/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + API_KEY},
        method="POST",
    )
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        payload = json.loads(r.read().decode("utf-8"))
    msg = (payload.get("choices") or [{}])[0].get("message", {})
    text = (msg.get("content") or "").strip()
    reasoning = msg.get("reasoning_content") or ""
    reasoning_len = len(reasoning) if isinstance(reasoning, str) else 0
    usage = payload.get("usage") or {}
    ms = int((time.monotonic() - t0) * 1000)
    if not text:
        raise RuntimeError("模型返回空内容")
    return text, ms, reasoning_len, usage


def main() -> int:
    ap = argparse.ArgumentParser(
        description="本地 Qwen 串行摘要 mem 条目（纯 chat 补全，不给工具）")
    ap.add_argument("--kind", choices=["doc", "conv"], default="doc",
                    help="doc=mem.doc(event/artifact/note, 正文>200字)；conv=mem.conv_message(text>200字)")
    ap.add_argument("--limit", type=int, default=20,
                    help="本次处理条数，默认 20，硬上限 50")
    ap.add_argument("--dry-run", action="store_true",
                    help="只列出将处理的条目，不调模型、不写文件")
    ap.add_argument("--out", default=None, help="输出 jsonl 路径（默认 summaries/<date>.jsonl）")
    ap.add_argument("--only-ids", default=None,
                    help="只处理这些 id（逗号分隔），强制重跑；不受断点集合限制")
    a = ap.parse_args()

    if not (1 <= a.limit <= MAX_LIMIT):
        print(f"[summarize] --limit 必须在 1~{MAX_LIMIT} 之间", file=sys.stderr)
        return 2

    out_file = Path(a.out) if a.out else OUT_DIR / (date.today().strftime("%Y%m%d") + ".jsonl")

    if a.kind == "doc":
        cands = load_doc_candidates()
        id_key, path_key, body_key = "path", "path", "body"
        fetcher = fetch_doc_bodies
    else:
        cands = load_conv_candidates()
        id_key, path_key, body_key = "omni_id", "conversation_id", "text"
        fetcher = fetch_conv_bodies

    done = load_done_ids(out_file)
    only_ids = ({s.strip() for s in a.only_ids.split(",") if s.strip()}
                if a.only_ids else None)
    if only_ids is not None:
        todo = [c for c in cands if str(c[id_key]) in only_ids][: a.limit]
    else:
        todo = [c for c in cands if str(c[id_key]) not in done][: a.limit]
    skipped = len([c for c in cands if str(c[id_key]) in done])
    print(f"[summarize] kind={a.kind} 候选 {len(cands)} 条，已处理跳过 {skipped} 条，"
          f"本次处理 {len(todo)} 条 -> {out_file}")

    if not todo:
        print("[summarize] 没有待处理条目")
        return 0

    rows = fetcher([str(c[id_key]) for c in todo])

    if a.dry_run:
        for i, c in enumerate(todo, 1):
            row = rows.get(str(c[id_key]), {})
            n = len((row.get(body_key) or "")[:BODY_CAP])
            print(f"[dry-run {i}/{len(todo)}] id={c[id_key]} path={c[path_key]} "
                  f"title={(c.get('title') or '')[:40]} body={n}字")
        print("[dry-run] 未调模型、未写文件")
        return 0

    out_file.parent.mkdir(parents=True, exist_ok=True)
    t_start = time.monotonic()
    ok = fail = 0
    times: list = []
    consec = 0
    aborted_at = None

    with open(out_file, "a", encoding="utf-8") as f:
        for i, c in enumerate(todo, 1):
            cid = str(c[id_key])
            row = rows.get(cid, {})
            content = (row.get(body_key) or "")[:BODY_CAP]
            t_item = time.monotonic()
            summary, ms, err = None, 0, None
            reasoning_len, usage = 0, {}
            for _attempt in range(1 + RETRY):
                try:
                    raw, ms, reasoning_len, usage = call_qwen(content)
                    summary = clean_summary(raw)
                    if not summary:
                        raise RuntimeError("清洗后摘要为空")
                    err = None
                    break
                except Exception as e:
                    err = f"{type(e).__name__}: {e}"
            item_ms = int((time.monotonic() - t_item) * 1000)

            if summary:  # 空串=清洗后无有效内容，按失败记（不能当成功写进去）
                ok += 1
                times.append(ms)
                consec = 0
                rec = {"id": cid, "path": c[path_key], "summary": summary,
                       "model": MODEL, "ms": ms, "reasoning_len": reasoning_len,
                       "prompt_tokens": usage.get("prompt_tokens"),
                       "completion_tokens": usage.get("completion_tokens")}
            else:
                fail += 1
                consec += 1
                rec = {"id": cid, "path": c[path_key], "summary": None,
                       "model": MODEL, "ms": item_ms, "error": err}
                print(f"[summarize] 失败 {cid}: {err}", file=sys.stderr)
                if consec >= CONSECUTIVE_FAIL_STOP:
                    aborted_at = cid
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    f.flush()
                    break

            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()

            if i % PROGRESS_EVERY == 0 or i == len(todo):
                print(f"[summarize] 进度 {i}/{len(todo)}: {cid} ({ms}ms, reasoning {reasoning_len}字)"
                      + (f" 摘要: {summary}" if summary else ""))

    total_s = time.monotonic() - t_start
    avg_ms = int(sum(times) / len(times)) if times else 0
    print(f"[summarize] 完成：成功 {ok} / 失败 {fail}，平均 {avg_ms}ms，"
          f"总耗时 {total_s:.1f}s，输出 {out_file}")
    if aborted_at is not None:
        print(f"[summarize] 连续 {CONSECUTIVE_FAIL_STOP} 条失败，中止于 {aborted_at}，"
              f"原因见上方错误", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
