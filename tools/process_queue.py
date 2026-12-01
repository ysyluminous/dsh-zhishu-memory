"""Process queue items with the per-source prompt template.

    python tools/process_queue.py --limit 5 --dry-run
    python tools/process_queue.py --limit 20

Without an LLM endpoint it refuses to fake results; use --dry-run to inspect the
prompt, or --rule-fallback to test the plumbing (low-confidence, method=rule).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import urllib.request
import uuid
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import MEM_DSN, ZHISHU_DSN  # noqa: E402

OMNIHIST = Path(os.path.expanduser("~")) / ".omnihist" / "omnihist.db"


def _endpoint():
    """统一取端点：llm_config 里三档依次尝试（环境变量 / registry.json / 本地 Strata）。

    2026-12-01：原来这里自己 os.getenv，与 app/growth_llm.py、app/curator.py
    各读各的，改一处漏两处。现在统一收口，并且默认带上 max_tokens=3000 —— 实测
    1.5B 模型把 705/1200 token 花在 reasoning 上，给 1200 会把 JSON 截断成非法。
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from app import llm_config  # noqa: E402
    return llm_config.get_endpoint() or llm_config.local_strata_endpoint()


_EP = _endpoint()
LLM_BASE = _EP.base if _EP else ""
LLM_MODEL = _EP.model if _EP else ""
LLM_KEY = _EP.key if _EP else ""
LLM_MAX_TOKENS = _EP.max_tokens if _EP else 3000

# ---------------------------------------------------------------- 分段（2026-12-01 踩坑后加）
# 原方案假设「60k 字符太长才 502」，实测推翻了它：
#   合成文本 60000 字 -> 53.6s 正常
#   真实会话  1165 字 -> HTTP 502 structured_output_failed（83s）
# 关掉 response_format 后能避开 502，但真实会话在 15k 以上会拖到 280s 超时，
# 12k 约 150s 勉强能回、8k 约 145s 稳定回。这台 1.5B 引擎对真实会话的
# 延迟极不稳定（53s ~ 280s+），输入越长越容易拖死。
# 所以：① 关掉 response_format ② 分段降到 8000 字，宁可贵一点也要稳过。
SEGMENT_CHARS = 8000


def _dedup(items: list) -> list:
    """按 JSON 指纹去重，兼容字符串与 dict 两种元素（dict 不可哈希，不能直接 set）。"""
    seen: set[str] = set()
    out: list = []
    for it in items:
        if it is None:
            continue
        fp = json.dumps(it, ensure_ascii=False, sort_keys=True) if isinstance(it, (dict, list)) else str(it)
        if fp in seen:
            continue
        seen.add(fp)
        out.append(it)
    return out


def segment_text(text: str, size: int = SEGMENT_CHARS) -> list[str]:
    """按字符数切段（调用方已保证在消息边界上切过分号）。"""
    text = text or ""
    if len(text) <= size:
        return [text] if text else []
    return [text[i:i + size] for i in range(0, len(text), size)]


def new_id() -> str:
    return uuid.uuid4().hex[:20]


def load_content(item: dict) -> str:
    st, sid = item["source_type"], item["source_id"]
    if st == "conversation":
        if not OMNIHIST.exists():
            return ""
        con = sqlite3.connect(f"file:{OMNIHIST}?mode=ro", uri=True)
        try:
            cur = con.cursor()
            cur.execute(
                "select role, text from message where conversation_id=? order by seq limit 400",
                (sid,),
            )
            parts = [f"{role}: {text}" for role, text in cur.fetchall() if text]
            return "\n\n".join(parts)[:60000]
        finally:
            con.close()
    if st in {"cms_book_chapters", "cms_resource", "article"}:
        with psycopg.connect(ZHISHU_DSN, connect_timeout=8) as c:
            with c.cursor() as cur:
                cur.execute("select coalesce(body,'') from cms.search_docs where id=%s limit 1", (sid,))
                row = cur.fetchone()
                body = (row[0] if row else "") or item.get("summary") or ""
                return body[:60000]
    return item.get("summary") or ""


def render(template: str, item: dict, content: str) -> str:
    meta = json.dumps(
        {"source_type": item["source_type"], "source_id": item["source_id"],
         "score": item.get("score"), "priority": item.get("priority")},
        ensure_ascii=False, default=str,
    )
    return (template.replace("{{title}}", item.get("title") or "")
            .replace("{{meta}}", meta)
            .replace("{{content}}", content))


def call_llm(prompt: str) -> dict:
    """调模型并解析 JSON；非法就降半重试一次。

    2026-12-01 实测（推翻前一版结论）：
      带 response_format=json_object 时，真实会话只要内容稍复杂就
      HTTP 502 `structured_output_failed (finish_reason=length)`，
      且与输入长度无关 —— 1165 字照样 502，131 字反而 100s 正常；
      合成文本 60000 字 53.6s 正常。关掉 response_format 后，
      同一条 1165 字消息 85s 正常返回合法 JSON。
    所以默认不带 response_format，靠 llm_config.parse_json_loose 容错。
    """
    if not LLM_BASE or not LLM_MODEL:
        raise RuntimeError("没有可用端点（环境变量 / registry.json / 本地 Strata 均不可用）")

    from app import llm_config

    attempts = [LLM_MAX_TOKENS, max(600, LLM_MAX_TOKENS // 2)]
    last_err = ""
    for mt in attempts:
        body = {
            "model": LLM_MODEL,
            "messages": [
                {"role": "system", "content": "只输出合法 JSON，不要 Markdown 代码块，不要解释。"},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
            "max_tokens": mt,
        }
        req = urllib.request.Request(
            f"{LLM_BASE}/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json",
                     **({"Authorization": f"Bearer {LLM_KEY}"} if LLM_KEY else {})},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=900) as r:
            payload = json.loads(r.read().decode())
        text = payload["choices"][0]["message"]["content"]
        obj = llm_config.parse_json_loose(text)
        if isinstance(obj, dict) and obj:
            return normalize_fields(obj)
        last_err = f"非法 JSON（max_tokens={mt}）"
    raise RuntimeError(f"模型输出不可用：{last_err}")


def rule_extract(content: str) -> dict:
    text = re.sub(r"<[^>]+>", " ", content or "")
    text = re.sub(r"\s+", " ", text).strip()
    summary = text[:300]
    tags = re.findall(r"#([\w\u4e00-\u9fff]{1,20})", content or "")
    links = re.findall(r"https?://[^\s)>\"]+", content or "")
    return {
        "summary": summary,
        "key_points": [],
        "entities": [],
        "relations": [],
        "tags": list(dict.fromkeys(tags))[:10],
        "quotes": [],
        "coverage": {"people": False, "time": False, "numbers": False, "decisions": False, "evidence": False},
        "confidence": 0.3,
        "links": links[:10],
    }


# 模型对自由输出的字段名映射（1.5B 关掉 response_format 后会自创 schema）
_FIELD_ALIASES = {
    "summary": ["summary", "abstract", "overview", "description", "gist"],
    "decisions": ["decisions", "decision", "key_decisions", "conclusions", "conclusion"],
    "facts": ["facts", "fact", "key_facts", "findings", "observations"],
    "preferences": ["preferences", "preference", "user_preferences", "habits", "styles"],
    "tasks": ["tasks", "task", "next_steps", "todos", "action_items", "todo"],
    "open_questions": ["open_questions", "questions", "open_issues", "issues"],
    "entities": ["entities", "entity", "people", "organizations"],
    "relations": ["relations", "relation", "edges"],
    "tags": ["tags", "tag", "keywords", "key_words", "topics"],
    "quotes": ["quotes", "quote", "citations"],
    "links": ["links", "link", "urls", "references"],
    "confidence": ["confidence", "score", "certainty"],
    "coverage": ["coverage", "cover"],
}


def normalize_fields(obj: dict) -> dict:
    """把模型自创的 schema 归一到 save() 认的字段名。

    1.5B 在没有 response_format 约束时经常自创 schema（实测返回
    files_changed / key_changes / conflicts / next_steps）。这里做别名映射，
    并把不认识的字段并进 key_points，保证不丢信息。
    """
    if not isinstance(obj, dict):
        return {}
    out: dict = {}
    used: set[str] = set()
    for canonical, aliases in _FIELD_ALIASES.items():
        for alias in aliases:
            if alias in obj and obj[alias] not in (None, "", [], {}):
                out[canonical] = obj[alias]
                used.add(alias)
                break
    # 模型自创但没映射上的字段：并进 key_points，不丢
    leftovers = [k for k in obj if k not in used and k not in _FIELD_ALIASES]
    if leftovers:
        kp = list(out.get("key_points") or [])
        for k in leftovers:
            v = obj[k]
            if isinstance(v, list):
                kp.extend(f"{k}: {x}" for x in v)
            elif v:
                kp.append(f"{k}: {v}")
        if kp:
            out["key_points"] = kp
    # summary 兜底
    if not out.get("summary"):
        out["summary"] = str(obj.get("summary") or obj.get("description") or "")[:300]
    return out


def save(cur, user: str, item: dict, result: dict, method: str) -> None:
    extract_id = new_id()
    confidence = result.get("confidence")
    cur.execute(
        """insert into mem.extract
           (id,user_id,source_item_id,kind,title,body,confidence,coverage,state)
           values (%s,%s,%s,'summary',%s,%s,%s,%s,'extracted')""",
        (extract_id, user, item["id"], item.get("title") or "",
         result.get("summary") or "", confidence,
         json.dumps(result.get("coverage") or {}, ensure_ascii=False)),
    )
    for d in result.get("decisions") or []:
        cur.execute(
            """insert into mem.extract
               (id,user_id,source_item_id,kind,title,body,confidence,coverage,state)
               values (%s,%s,%s,'decision',%s,%s,%s,'{}','extracted')""",
            (new_id(), user, item["id"], d.get("question") or "",
             d.get("decision") or "", d.get("confidence")),
        )
    for f in result.get("facts") or []:
        cur.execute(
            """insert into mem.extract
               (id,user_id,source_item_id,kind,title,body,confidence,coverage,state)
               values (%s,%s,%s,'fact',%s,%s,%s,'{}','extracted')""",
            (new_id(), user, item["id"], "", f.get("statement") or "", f.get("confidence")),
        )
    cur.execute(
        """insert into mem.audit
           (id,user_id,extract_id,source_item_id,auditor,verdict,findings)
           values (%s,%s,%s,%s,'ai','pass',%s)""",
        (new_id(), user, extract_id, item["id"], json.dumps({"method": method}, ensure_ascii=False)),
    )
    cur.execute(
        "update mem.queue_item set status='ready', processed_at=now(), updated_at=now() where id=%s",
        (item["id"],),
    )


def call_llm_segments(prompt_template: str, item: dict, content: str) -> tuple[dict, str]:
    """超长会话逐段抽取再合并。

    为什么要分段：不是长度问题，是单条 1.5B 在 60k 字符上稳 502。
    分段后每段仍是完整 prompt（标题/元数据重复带上），只是正文换一片。
    合并策略取并集去重，summary 取首段（通常是最有上下文的开头）。
    """
    segs = segment_text(content)
    if len(segs) <= 1:
        return call_llm(render(prompt_template, item, content)), "llm"

    merged: dict = {
        "summary": "", "key_points": [], "entities": [], "relations": [],
        "tags": [], "quotes": [], "decisions": [], "facts": [],
        "preferences": [], "tasks": [], "open_questions": [],
        "coverage": {}, "confidence": 0.5, "links": [],
    }
    seen_dec, seen_fact = set(), set()
    for i, seg in enumerate(segs, 1):
        part = render(prompt_template, {**item, "title": f"{item.get('title') or ''} [第{i}/{len(segs)}段]"}, seg)
        try:
            res = call_llm(part)
        except RuntimeError as e:
            print(f"    seg {i}/{len(segs)} failed: {e}")
            continue
        if not merged["summary"] and res.get("summary"):
            merged["summary"] = res["summary"]
        for key in ("key_points", "entities", "relations", "tags", "quotes",
                    "preferences", "open_questions", "links"):
            vals = res.get(key) or []
            if not isinstance(vals, list):
                continue
            merged[key] = _dedup([*(merged[key] or []), *vals])
        for d in res.get("decisions") or []:
            k = json.dumps(d, ensure_ascii=False, sort_keys=True)
            if k not in seen_dec:
                seen_dec.add(k); (merged["decisions"] or []).append(d)
        for f in res.get("facts") or []:
            k = json.dumps(f, ensure_ascii=False, sort_keys=True)
            if k not in seen_fact:
                seen_fact.add(k); (merged["facts"] or []).append(f)
        cov = res.get("coverage") or {}
        for k, v in cov.items():
            if v:
                merged["coverage"][k] = True
        c = res.get("confidence")
        if isinstance(c, (int, float)) and c > merged["confidence"]:
            merged["confidence"] = c
    if not merged["summary"]:
        # 所有分段都失败：不要落一条 summary 只有 19 字的空壳。
        # 退回规则档（method 标 llm-segmented-rule，一眼能看出是降级产物）。
        rule = rule_extract(content)
        merged.update({k: v for k, v in rule.items() if v})
        return merged, "llm-segmented-rule"
    return merged, "llm-segmented"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--source", default="")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rule-fallback", action="store_true")
    ap.add_argument("--user", default="owner")
    args = ap.parse_args()

    if not args.dry_run and not (LLM_BASE and LLM_MODEL) and not args.rule_fallback:
        print("没有模型端点：设置 LLM_BASE_URL / LLM_MODEL，或加 --dry-run / --rule-fallback")
        sys.exit(2)

    with psycopg.connect(MEM_DSN, connect_timeout=8) as mem:
        with mem.cursor() as cur:
            sql = "select id,source_type,source_id,title,summary,score,priority from mem.queue_item where user_id=%s and status='pending'"
            params = [args.user]
            if args.source:
                sql += " and source_type=%s"; params.append(args.source)
            sql += " order by priority asc, score desc nulls last, created_at asc limit %s"
            params.append(args.limit)
            cur.execute(sql, params)
            rows = cur.fetchall()
            items = [dict(zip(["id", "source_type", "source_id", "title", "summary", "score", "priority"], r)) for r in rows]

            for item in items:
                content = load_content(item)
                cur.execute(
                    "select template from mem.prompt_template where source_type=%s and enabled=true order by version desc limit 1",
                    (item["source_type"],),
                )
                row = cur.fetchone()
                if not row:
                    print(f"skip {item['id']}: no template for {item['source_type']}")
                    continue
                prompt = render(row[0], item, content)
                if args.dry_run:
                    print(f"--- {item['source_type']} {item['source_id']} prompt {len(prompt)} chars ---")
                    print(prompt[:600].replace("\n", " "))
                    continue
                if args.rule_fallback and not (LLM_BASE and LLM_MODEL):
                    result = rule_extract(content)
                    method = "rule"
                else:
                    try:
                        nseg = len(segment_text(content))
                        if nseg > 1:
                            print(f"  segmented: {len(content)} chars -> {nseg} segs")
                            result, method = call_llm_segments(row[0], item, content)
                        else:
                            result = call_llm(prompt)
                            method = "llm"
                    except RuntimeError as e:
                        # 单条失败不该把整轮批处理带走；标 failed 后继续下一条
                        print(f"  FAILED {item['id']}: {e}")
                        cur.execute(
                            "update mem.queue_item set status='failed', updated_at=now() where id=%s",
                            (item["id"],),
                        )
                        continue
                save(cur, args.user, item, result, method)
                print(f"processed {item['id']} ({item['source_type']}) method={method} "
                      f"summary={len(result.get('summary') or '')}c "
                      f"dec={len(result.get('decisions') or [])} facts={len(result.get('facts') or [])}")
        mem.commit()


if __name__ == "__main__":
    main()
