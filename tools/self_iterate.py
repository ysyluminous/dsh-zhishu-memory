"""连夜自我迭代执行器（增量 / 可断点续跑 / 有预算上限）。

用法：
    python tools/self_iterate.py --all                 # 按 sort_order 跑每个 job 一批
    python tools/self_iterate.py --job extract_facts   # 只跑一个 job
    python tools/self_iterate.py --all --loop --interval 1800 --max-minutes 480
    python tools/self_iterate.py --status              # 看进度

状态在 mem.self_iter_job（watermark 增量水位 + done/failed/tokens），
过程写 mem.self_iter_log，候选写 mem.self_iter_candidate（**只提候选，绝不自动删改**）。
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import psycopg  # noqa: E402

from app.config import MEM_DSN  # noqa: E402

REPORT_DIR = ROOT / "docs" / "review"


# ─────────────────────────── 状态辅助 ───────────────────────────
def _conn():
    return psycopg.connect(MEM_DSN, connect_timeout=8)


def job_row(cur, jid: str) -> dict | None:
    cur.execute("select * from mem.self_iter_job where id=%s", (jid,))
    cols = [d.name for d in cur.description]
    row = cur.fetchone()
    return dict(zip(cols, row)) if row else None


def set_job(cur, jid: str, **kw) -> None:
    if not kw:
        return
    sets = ", ".join(f"{k}=%s" for k in kw)
    vals = list(kw.values())
    cur.execute(f"update mem.self_iter_job set {sets}, updated_at=now() where id=%s",
                (*vals, jid))


def log(cur, jid: str, msg: str, level: str = "info") -> None:
    cur.execute("insert into mem.self_iter_log(job_id,level,msg) values (%s,%s,%s)",
                (jid, level, str(msg)[:1000]))


def _llm_text(system: str, user: str, max_tokens: int = 800) -> tuple[str, int]:
    """轻量 LLM 文本调用（走面板默认端点）。返回 (文本, 估算 token)。"""
    from app import llm_config
    ep = llm_config.get_endpoint()
    if not ep:
        raise RuntimeError("无可用 LLM 端点")
    body = {"model": ep.model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "temperature": 0.2, "max_tokens": max_tokens}
    headers = {"Content-Type": "application/json"}
    if ep.key:
        headers["Authorization"] = f"Bearer {ep.key}"
    req = urllib.request.Request(ep.chat_url(), data=json.dumps(body).encode(),
                                 headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=180) as r:
        payload = json.loads(r.read().decode())
    text = ((payload.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    usage = payload.get("usage") or {}
    return text, int(usage.get("prompt_tokens") or 0) + int(usage.get("completion_tokens") or 0)


def _conv_text(cur, conv_id: str, limit: int = 120) -> str:
    cur.execute("select role, text from mem.conv_message where conversation_id=%s "
                "order by seq limit %s", (conv_id, int(limit)))
    parts = [f"{r}: {t}" for r, t in cur.fetchall() if t and t.strip()]
    return "\n".join(parts)[:40000]


# ─────────────────────────── Job: 垃圾会话候选 ───────────────────────────
def job_cleanup_report(cur, job: dict, batch: int) -> tuple[int, int, int]:
    """只读扫描 + 写候选 + 出报告。绝不删除。"""
    jid = job["id"]
    wm = job.get("watermark") or ""
    cur.execute("select count(*) from mem.conv")
    total = cur.fetchone()[0]
    set_job(cur, jid, total=total, state="running", last_run_at="now()")
    log(cur, jid, f"开始扫描 conv（水位={wm or '起点'}）")

    # 已提过的候选不重复
    cur.execute("select ckey from mem.self_iter_candidate where job_id=%s", (jid,))
    seen = {r[0] for r in cur.fetchall()}

    cur.execute(
        """select c.id, c.source, c.title, c.message_count, length(coalesce(c.snippet,'')) sn,
                  c.updated_at
           from mem.conv c
           where c.id > %s
           order by c.id limit %s""", (wm, int(batch)))
    rows = cur.fetchall()
    done = failed = 0
    new_cand = []
    for cid, source, title, mc, sn, upd in rows:
        reasons = []
        if int(mc or 0) == 0:
            reasons.append("0 条消息")
        if int(mc or 0) <= 2 and int(sn or 0) < 30:
            reasons.append("消息≤2 且摘要过短")
        if (title or "").strip().lower() in ("测试", "test", "新对话", "临时", "hi", "hello", ""):
            reasons.append("标题疑似测试/空")
        if not reasons:
            done += 1
            continue
        ckey = f"conv:{cid}"
        if ckey in seen:
            continue
        detail = f"source={source} title={title!r} messages={mc} snippet_len={sn} updated={upd}"
        cur.execute(
            "insert into mem.self_iter_candidate(job_id,ckey,reason,detail) values (%s,%s,%s,%s) "
            "on conflict do nothing", (jid, ckey, "; ".join(reasons), detail))
        # 同步进预删除台账（pending），供面板人工过目
        if int(mc or 0) == 0:
            bucket = "direct_del"
        elif "测试" in "; ".join(reasons):
            bucket = "manual_confirm"
        else:
            bucket = "human_review"
        cur.execute(
            """insert into mem.sys_delete
                 (id,obj_type,obj_id,title,state,bucket,reason,source_job,payload,refs,
                  user_id,note)
               values (%s,'conv',%s,%s,'pending',%s,%s,'cleanup_report',
                       jsonb_build_object('conv', jsonb_build_object(
                         'title', coalesce(%s,''), 'message_count', %s,
                         'snippet', '', 'updated_at', %s::text),
                         'candidate_reason', %s), '{}', 'owner','')
               on conflict (id) do nothing""",
            (f"sd-clean-{cid}", cid, (title or cid[:8])[:160], bucket,
             "; ".join(reasons)[:300], title, mc, str(upd), "; ".join(reasons)))
        new_cand.append((ckey, "; ".join(reasons), detail))
        seen.add(ckey)
        done += 1
    if rows:
        set_job(cur, jid, watermark=rows[-1][0], done=job["done"] + done)
    log(cur, jid, f"本批扫描 {len(rows)} 条，新增候选 {len(new_cand)} 条")

    cur.execute("select count(*) from mem.self_iter_candidate where job_id=%s", (jid,))
    ncand = cur.fetchone()[0]
    if len(rows) < int(batch):
        _write_cleanup_report(cur, jid)
        set_job(cur, jid, state="done", last_run_at="now()")
        log(cur, jid, f"扫描完成，累计候选 {ncand} 条，报告已出")
    return done, failed, 0


def _write_cleanup_report(cur, jid: str) -> None:
    cur.execute("select ckey, reason, detail from mem.self_iter_candidate "
                "where job_id=%s order by id", (jid,))
    rows = cur.fetchall()
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_DIR / "mem-cleanup-candidates-20261207.md"
    lines = ["# mem 垃圾会话候选报告（只读，待人工批准）",
             "",
             f"- 生成时间：{time.strftime('%F %T')}",
             f"- 候选数：{len(rows)}",
             "- **本程序不删除任何数据**；确认后由人工执行。",
             "",
             "| # | 对象 | 命中规则 | 明细 |",
             "|---|---|---|---|"]
    for i, (ckey, reason, detail) in enumerate(rows, 1):
        lines.append(f"| {i} | `{ckey}` | {reason} | {detail} |")
    lines += ["", "## 建议处置",
              "1. 先按「0 条消息」批量处理（无内容可失）。",
              "2. 「消息≤2 且摘要过短」多为误触/测试会话，可删。",
              "3. 标题疑似测试的，人工过一遍再删。",
              "4. 删除前建议先导出备份（mem.conv + conv_message）。"]
    path.write_text("\n".join(lines), encoding="utf-8")
    set_job(cur, jid, report_path=str(path))


# ─────────────────────────── Job: 关联缺口候选 ───────────────────────────
def job_relation_gap(cur, job: dict, batch: int) -> tuple[int, int, int]:
    """找「经常一起出现、但彼此没有边」的高价值主题对（只读）。"""
    jid = job["id"]
    set_job(cur, jid, state="running", last_run_at="now()")
    cur.execute("select ckey from mem.self_iter_candidate where job_id=%s", (jid,))
    seen = {r[0] for r in cur.fetchall()}
    # 每个 doc 覆盖的 topic 集合
    cur.execute("""select e.src, e.dst from mem.edge e
                   where e.dst like 'owner:topic:%' order by e.src limit 20000""")
    per_doc: dict[str, set[str]] = {}
    for src, dst in cur.fetchall():
        per_doc.setdefault(src, set()).add(dst)
    # 共现计数
    pair: dict[tuple[str, str], int] = {}
    for topics in per_doc.values():
        ts = sorted(topics)
        for i in range(len(ts)):
            for j in range(i + 1, len(ts)):
                pair[(ts[i], ts[j])] = pair.get((ts[i], ts[j]), 0) + 1
    cur.execute("select src, dst from mem.edge where relation in ('related','derives','refs')")
    have = {(s, d) for s, d in cur.fetchall()} | {(d, s) for s, d in cur.fetchall()}
    cands = [(p, c) for p, c in pair.items() if c >= 2 and p not in have]
    cands.sort(key=lambda x: -x[1])
    new = 0
    for (a, b), c in cands[: int(batch)]:
        ckey = f"{a}|{b}"
        if ckey in seen:
            continue
        cur.execute(
            "insert into mem.self_iter_candidate(job_id,ckey,reason,detail) values (%s,%s,%s,%s) "
            "on conflict do nothing",
            (jid, ckey, f"共现 {c} 次但无 related/derives 边", f"{a} ↔ {b}"))
        seen.add(ckey)
        new += 1
    cur.execute("select count(*) from mem.self_iter_candidate where job_id=%s", (jid,))
    ncand = cur.fetchone()[0]
    set_job(cur, jid, done=job["done"] + new, state="done", last_run_at="now()",
            report_path=str(REPORT_DIR / "mem-relation-gap-20261207.md"))
    log(cur, jid, f"共现对 {len(pair)}，候选 {len(cands)}，本批新增 {new}，累计 {ncand}")
    return new, 0, 0


# ─────────────────────────── Job: 缺摘要补摘要 ───────────────────────────
def job_summarize(cur, job: dict, batch: int) -> tuple[int, int, int]:
    """对无/短摘要的 conv 生成摘要，写入 mem.extract(kind='summary')。"""
    jid = job["id"]
    wm = job.get("watermark") or ""
    set_job(cur, jid, state="running", last_run_at="now()")
    cur.execute("""select id, title, snippet from mem.conv
                   where id > %s and (length(coalesce(snippet,'')) < 40 or message_count = 0)
                   order by id limit %s""", (wm, int(batch)))
    rows = cur.fetchall()
    done = failed = tokens = 0
    for cid, title, snippet in rows:
        try:
            text = _conv_text(cur, cid)
            if len(text) < 40:
                done += 1
                continue
            sys_p = ("你是记忆库摘要员。用 1~3 句话概括这段会话的核心：做了什么、定了什么、有无待办。"
                     "不要空话，只写事实。")
            summary, tk = _llm_text(sys_p, f"标题：{title}\n\n{text}", 300)
            tokens += tk
            cur.execute(
                """insert into mem.extract(id,user_id,source_item_id,kind,title,body,confidence,
                     coverage,state,role)
                   values (%s,'owner',%s,'summary',%s,%s,0.8,
                     jsonb_build_object('entity_key','doc.summary','job','self_iter'),'extracted','')""",
                (f"si-{int(time.time()*1000)}-{cid[:8]}", f"conv:{cid}",
                 (title or cid)[:120], summary[:4000]))
            done += 1
        except Exception as e:  # noqa: BLE001
            failed += 1
            log(cur, jid, f"conv {cid} 摘要失败：{type(e).__name__}: {e}", "warn")
    if rows:
        set_job(cur, jid, watermark=rows[-1][0], done=job["done"] + done,
                failed=job["failed"] + failed, tokens_used=job["tokens_used"] + tokens,
                last_run_at="now()")
        log(cur, jid, f"本批 {len(rows)}：成功 {done} 失败 {failed} token≈{tokens}")
    if len(rows) < int(batch):
        set_job(cur, jid, state="done", last_run_at="now()")
        log(cur, jid, "摘要补齐完成")
    return done, failed, tokens


# ─────────────────────────── Job: 全库事实抽取 ───────────────────────────
def job_extract_facts(cur, job: dict, batch: int) -> tuple[int, int, int]:
    """增量把 conv 送入 agent_job 管线做事实/实体抽取（管线自带证据与置信度）。"""
    from app import agent_pipeline as ap
    jid = job["id"]
    wm = job.get("watermark") or ""
    set_job(cur, jid, state="running", last_run_at="now()")
    cur.execute("select id, title from mem.conv where id > %s order by id limit %s",
                (wm, int(batch)))
    rows = cur.fetchall()
    done = failed = 0
    for cid, title in rows:
        try:
            text = _conv_text(cur, cid)
            if len(text) < 40:
                done += 1
                continue
            content = f"标题：{title}\n\n{text}"
            r = ap.enqueue("owner", "conv", cid, "self_iter", content, priority=2, title=title or cid)
            if r.get("created"):
                ap.run_job(r["id"])
            done += 1
        except Exception as e:  # noqa: BLE001
            failed += 1
            log(cur, jid, f"conv {cid} 抽取失败：{type(e).__name__}: {e}", "warn")
    if rows:
        set_job(cur, jid, watermark=rows[-1][0], done=job["done"] + done,
                failed=job["failed"] + failed, last_run_at="now()")
        log(cur, jid, f"本批 {len(rows)}：成功 {done} 失败 {failed}")
    if len(rows) < int(batch):
        set_job(cur, jid, state="done", last_run_at="now()")
        log(cur, jid, "全库抽取完成")
    return done, failed, 0


JOBS = {
    "cleanup_report": job_cleanup_report,
    "relation_gap": job_relation_gap,
    "summarize_missing": job_summarize,
    "extract_facts": job_extract_facts,
}


# ─────────────────────────── 主流程 ───────────────────────────
def run_one(jid: str, max_batches: int = 1) -> None:
    with _conn() as c:
        with c.cursor() as cur:
            job = job_row(cur, jid)
            if not job:
                print(f"[self-iter] 未知 job {jid}")
                return
            fn = JOBS[jid]
            for _ in range(max_batches):
                job = job_row(cur, jid) or job
                if job["state"] == "done":
                    break
                done, failed, tokens = fn(cur, job, job["batch_size"])
                set_job(cur, jid, last_error="")
                c.commit()
                print(f"[self-iter] {jid} +{done} 失败 {failed} token≈{tokens}")
                if done == 0 and failed == 0:
                    break


def run_status() -> None:
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute("select id,name_cn,state,watermark,total,done,failed,tokens_used,"
                        "report_path,last_run_at,last_error from mem.self_iter_job "
                        "order by sort_order")
            cols = [d.name for d in cur.description]
            for r in cur.fetchall():
                d = dict(zip(cols, r))
                print(json.dumps({k: (str(v) if v is not None else None) for k, v in d.items()},
                                 ensure_ascii=False))
            cur.execute("select job_id,count(*) from mem.self_iter_log group by 1 order by 1")
            print("logs:", cur.fetchall())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", default="")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--batches", type=int, default=1)
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--interval", type=int, default=1800)
    ap.add_argument("--max-minutes", type=int, default=0)
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()

    if a.status:
        run_status()
        return 0

    t0 = time.time()
    while True:
        ids = [a.job] if a.job else _ordered_jobs()
        for jid in ids:
            try:
                run_one(jid, a.batches)
            except Exception as e:  # noqa: BLE001
                print(f"[self-iter] job {jid} 异常：{type(e).__name__}: {e}")
                with _conn() as c:
                    with c.cursor() as cur:
                        set_job(cur, jid, state="failed", last_error=f"{type(e).__name__}: {e}"[:300],
                                last_run_at="now()")
                        log(cur, jid, f"job 异常：{e}", "error")
                        c.commit()
        if not a.loop:
            return 0
        if a.max_minutes and (time.time() - t0) > a.max_minutes * 60:
            print("[self-iter] 到达时长上限，收工")
            return 0
        time.sleep(max(30, a.interval))


def _ordered_jobs() -> list[str]:
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute("select id from mem.self_iter_job order by sort_order")
            return [r[0] for r in cur.fetchall()]


if __name__ == "__main__":
    raise SystemExit(main())
