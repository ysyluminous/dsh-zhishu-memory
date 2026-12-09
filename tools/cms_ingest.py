#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CMS 外部内容入库（爬虫库·S4）：来源适配器 + 批量写入 cms.cms_external_docs

用法:
    python tools/cms_ingest.py "AI Agent 记忆" --sources youtube,bili --limit 3
    python tools/cms_ingest.py "伤寒论 数字化" --sources wechat --limit 3
    python tools/cms_ingest.py "test" --sources github --limit 5

设计:
    - 复用 research_sources.py 的搜索函数（import，不修改原文件）
    - 归一化到 cms.cms_external_docs 表字段
    - 入库：INSERT ... ON CONFLICT (url) DO NOTHING；再按 content_hash 去重
    - 限速：抓取间隔 ≥1s；单次 --limit ≤10
    - 密码从 D:\\code\\yunxiao\\zhishu\\deploy\\.env 读取，不落文档
    - 数据质量（S4-fix）：url 为空/非 http 直接跳过（skipped_no_url）；
      标题为 URL/空时抓页面 og:title/<title>，再兜底截 URL 末段；
      article/doc 抓正文存 content_md（视频保留描述）
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse

# 确保能 import 同目录的 research_sources
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import research_sources as rs

try:
    import requests as _requests  # 抓正文用；缺失时退回 urllib
except ImportError:
    _requests = None

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

# 抓取限速：相邻两次 HTTP 抓取间隔 ≥1s
_last_fetch_ts = 0.0


def _fetch_gate():
    global _last_fetch_ts
    wait = 1.0 - (time.time() - _last_fetch_ts)
    if wait > 0:
        time.sleep(wait)
    _last_fetch_ts = time.time()


def http_get(url, timeout=20):
    """GET 页面（带 UA），返回文本。失败抛异常由调用方兜底。"""
    _fetch_gate()
    headers = {"User-Agent": UA}
    if _requests is not None:
        resp = _requests.get(url, headers=headers, timeout=timeout)
        resp.encoding = resp.apparent_encoding or "utf-8"
        return resp.text
    import urllib.request
    req = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "replace")


def fetch_page_title(url):
    """抓页面取 og:title / <title>。抓不到返回空串。"""
    try:
        html = http_get(url)
    except Exception:
        return ""
    pats = (
        r'(?is)<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)',
        r'(?is)<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:title["\']',
        r'(?is)<title[^>]*>(.*?)</title>',
    )
    for pat in pats:
        m = re.search(pat, html)
        if m:
            t = re.sub(r"\s+", " ", m.group(1)).strip()
            if t:
                return t[:300]
    return ""


def extract_article_text(html):
    """简单正文提取：去掉 script/style，取最长文本块。"""
    text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"(?s)<!--.*?-->", " ", text)
    text = re.sub(r"<[^>]+>", "\n", text)
    text = text.replace("&nbsp;", " ").replace("&amp;", "&")
    text = re.sub(r"&[a-z]+;", " ", text)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln]
    return "\n".join(lines)[:20000].strip()


def fetch_article_content(url, min_len=50):
    """抓 article/doc 正文；抓不到或太短返回空串（调用方保留原描述）。"""
    try:
        html = http_get(url)
    except Exception:
        return ""
    text = extract_article_text(html)
    return text if len(text) >= min_len else ""


# --- PG 连接 ---
PG_HOST = "82.157.203.250"
PG_PORT = 15432
PG_DB = "zhishu"
PG_SCHEMA = "cms"
PG_TABLE = "cms_external_docs"
ENV_PATH = r"D:\code\yunxiao\zhishu\deploy\.env"

INSERT_SQL = """
INSERT INTO {schema}.{table}
  (content_type, source, source_item_id, url, canonical_url, title, author,
   publish_at, excerpt, content_md, content_hash, quality, meta, status, lang)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (url) DO NOTHING
""".format(schema=PG_SCHEMA, table=PG_TABLE)

# 去重：先查 content_hash 是否已存在
CHECK_HASH_SQL = """
SELECT id FROM {schema}.{table} WHERE content_hash = %s LIMIT 1
""".format(schema=PG_SCHEMA, table=PG_TABLE)


def load_pg_password():
    """从 .env 读取 PG_PASSWORD，不硬编码。"""
    try:
        with open(ENV_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("PG_PASSWORD="):
                    return line.split("=", 1)[1].strip()
    except Exception as e:
        print(f"[WARN] 读取 .env 失败: {e}", flush=True)
    return None


def get_pg_conn():
    """建立 psycopg2 连接。"""
    import psycopg2
    pwd = load_pg_password()
    if not pwd:
        raise RuntimeError("无法读取 PG_PASSWORD，请检查 .env")
    return psycopg2.connect(
        host=PG_HOST, port=PG_PORT, dbname=PG_DB,
        user="postgres", password=pwd, sslmode="disable",
    )


# --- 归一化 ---

def _extract_video_id(url):
    """从 URL 提取视频 ID。"""
    if not url:
        return ""
    # B站: bilibili.com/video/BVxxxxx
    m = re.search(r"bilibili\.com/video/(BV[\w]+)", url)
    if m:
        return m.group(1)
    # YouTube: youtube.com/watch?v=xxxxx
    m = re.search(r"(?:youtube\.com/watch\?v=|youtu\.be/)([\w-]{11})", url)
    if m:
        return m.group(1)
    return ""


def _extract_doc_id(url):
    """从 URL 提取文档 ID（GitHub repo: owner/repo）。"""
    if not url:
        return ""
    m = re.match(r"https://github\.com/([\w.-]+)/([\w.-]+)", url)
    if m:
        return f"{m.group(1)}/{m.group(2)}"
    return ""


def _extract_article_id(url):
    """从 URL 提取文章 ID（微信文章用 URL 的 path 部分）。"""
    if not url:
        return ""
    parsed = urllib.parse.urlparse(url)
    return parsed.path.strip("/") or url


def _parse_publish_at(meta):
    """从 meta 尝试解析发布时间。"""
    if not meta:
        return None
    for key in ("publish_at", "publish_time", "time", "date", "created_at", "updated_at"):
        val = meta.get(key)
        if val:
            try:
                from datetime import datetime
                if isinstance(val, str):
                    # 尝试常见格式
                    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S",
                                "%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y"):
                        try:
                            return datetime.strptime(val[:19] if "T" in val else val, fmt)
                        except ValueError:
                            continue
                elif isinstance(val, (int, float)):
                    from datetime import datetime, timezone
                    return datetime.fromtimestamp(val, tz=timezone.utc)
            except Exception:
                pass
    return None


def ensure_url(item, source_name):
    """返回 (url, skip_reason)。url 为空/非 http 的条目直接跳过，绝不入库空 url。

    B站优先用 https://www.bilibili.com/video/<bvid> 拼；YouTube 用视频 id 拼。
    """
    url = (item.get("url") or "").strip()
    if url.lower().startswith("http"):
        return url, ""
    blob = json.dumps(item, ensure_ascii=False)
    if source_name == "bili":
        m = re.search(r"(BV[0-9A-Za-z]{8,})", blob)
        if m:
            return "https://www.bilibili.com/video/" + m.group(1), ""
    elif source_name == "youtube":
        m = re.search(r"(?:v=|youtu\.be/|/shorts/)([\w-]{11})", blob)
        if m:
            return "https://www.youtube.com/watch?v=" + m.group(1), ""
    return "", "no_url"


def compute_quality(title, content_md, publish_at, author, source):
    """quality 公式（S2）：标题20 + 正文≥800字30 + 发布时间15 + 作者10 + 来源权重。"""
    quality = 0
    if title.strip():
        quality += 20
    if len(content_md or "") >= 800:
        quality += 30
    if publish_at is not None:
        quality += 15
    if author.strip():
        quality += 10
    if source in ("wechat", "youtube", "bilibili"):
        quality += 10
    elif source == "web":
        quality += 5
    return min(quality, 100)


def normalize_item(item, source_name):
    """把 research_sources 的 item dict 归一化为表字段 dict。

    返回 dict 带 "_skip" 键时表示跳过入库（url 缺失），不进入 insert 流程。
    """
    url, skip_reason = ensure_url(item, source_name)
    title = (item.get("title") or "").strip()
    desc = item.get("desc") or ""
    meta = item.get("meta") or {}

    # content_type / source / source_item_id
    if source_name in ("bili", "youtube"):
        content_type = "video"
        source = "bilibili" if source_name == "bili" else "youtube"
        source_item_id = _extract_video_id(url)
    elif source_name == "wechat":
        content_type = "article"
        source = "wechat"
        source_item_id = _extract_article_id(url)
    elif source_name == "github":
        content_type = "doc"
        source = "github"
        source_item_id = _extract_doc_id(url)
    elif source_name == "google":
        content_type = "article"
        source = "web"
        source_item_id = _extract_article_id(url)
    elif source_name == "skills":
        content_type = "doc"
        source = "web"
        source_item_id = _extract_article_id(url)
    elif source_name == "daemon":
        content_type = "article"
        source = meta.get("source") or "web"
        source_item_id = _extract_article_id(url)
    else:
        content_type = "article"
        source = source_name
        source_item_id = _extract_article_id(url)

    # 跳过：无 url 的条目绝不入库（ON CONFLICT(url) 对空串会互相冲突）
    if skip_reason:
        return {
            "_skip": skip_reason,
            "content_type": content_type,
            "source": source,
            "url": "",
            "title": title,
        }

    # author
    author = ""
    if source_name == "bili":
        author = meta.get("author") or ""
    elif source_name == "youtube":
        author = meta.get("channel") or ""
    elif source_name == "github":
        parts = source_item_id.split("/") if "/" in source_item_id else []
        author = parts[0] if parts else ""
    elif source_name == "wechat":
        author = meta.get("account") or ""

    # publish_at
    publish_at = _parse_publish_at(meta)

    # 标题兜底：title 为 URL/空时抓一次页面 og:title/<title>；抓不到截 URL 末段
    if not title or title.lower().startswith("http"):
        fetched_title = fetch_page_title(url)
        if fetched_title:
            title = fetched_title
    if not title or title.lower().startswith("http"):
        title = (url.rstrip("/").split("/")[-1][:120] or url)

    # 正文：article/doc 抓原文；视频类保留描述
    content_md = desc
    if content_type in ("article", "doc"):
        fetched = fetch_article_content(url)
        if fetched:
            content_md = fetched
    if not content_md:
        content_md = title

    # excerpt = content_md 截 300
    excerpt = content_md[:300]

    # content_hash
    if content_md:
        content_hash = hashlib.sha256(content_md.encode("utf-8")).hexdigest()
    else:
        content_hash = hashlib.sha256(("empty:" + url).encode("utf-8")).hexdigest()

    quality = compute_quality(title, content_md, publish_at, author, source)

    return {
        "content_type": content_type,
        "source": source,
        "source_item_id": source_item_id,
        "url": url,
        "canonical_url": url,
        "title": title,
        "author": author,
        "publish_at": publish_at,
        "excerpt": excerpt,
        "content_md": content_md,
        "content_hash": content_hash,
        "quality": quality,
        "meta": json.dumps(meta, ensure_ascii=False) if meta else "{}",
        "status": "parsed",
        "lang": "zh",
    }


def insert_one(conn, row):
    """插入一行，返回 ('inserted'|'dup_url'|'dup_hash', row)。"""
    cur = conn.cursor()
    try:
        # 先查 content_hash 是否已存在
        cur.execute(CHECK_HASH_SQL, (row["content_hash"],))
        existing = cur.fetchone()
        if existing:
            return "dup_hash", row

        # 插入（url 冲突则跳过）
        cur.execute(INSERT_SQL, (
            row["content_type"], row["source"], row["source_item_id"],
            row["url"], row["canonical_url"], row["title"], row["author"],
            row["publish_at"], row["excerpt"], row["content_md"],
            row["content_hash"], row["quality"], row["meta"],
            row["status"], row["lang"],
        ))
        if cur.rowcount == 0:
            return "dup_url", row
        conn.commit()
        return "inserted", row
    except Exception as e:
        conn.rollback()
        return "error", {"row": row, "error": str(e)}
    finally:
        cur.close()


# --- CLI ---

def main():
    ap = argparse.ArgumentParser(
        description="CMS 外部内容入库（来源适配器 + 批量写入 cms.cms_external_docs）")
    ap.add_argument("query", help="搜索词")
    ap.add_argument("--sources", default="youtube,bili,wechat",
                    help="逗号分隔：youtube,bili,wechat,github,google,skills,daemon")
    ap.add_argument("--limit", type=int, default=3,
                    help="每来源条数（≤10）")
    args = ap.parse_args()

    if args.limit > 10:
        print("[ERROR] --limit 不能超过 10", flush=True)
        sys.exit(1)
    if args.limit < 1:
        print("[ERROR] --limit 不能小于 1", flush=True)
        sys.exit(1)

    sources = [s.strip() for s in args.sources.split(",") if s.strip()]
    valid_sources = {"bili", "youtube", "github", "skills", "daemon", "google", "wechat"}
    unknown = [s for s in sources if s not in valid_sources]
    if unknown:
        print(f"[ERROR] 未知来源: {','.join(unknown)}（可选 {','.join(valid_sources)}）", flush=True)
        sys.exit(1)

    # Windows 控制台 GBK 编码兜不住 ⊘ 等符号，重配 UTF-8（失败忽略）
    for _s in (sys.stdout, sys.stderr):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    print(f"=== CMS Ingest: query='{args.query}' sources={','.join(sources)} limit={args.limit} ===",
          flush=True)

    # 建立 PG 连接
    try:
        conn = get_pg_conn()
        print("[PG] 连接成功", flush=True)
    except Exception as e:
        print(f"[PG] 连接失败: {e}", flush=True)
        sys.exit(1)

    total_fetched = 0
    total_inserted = 0
    total_dup_url = 0
    total_dup_hash = 0
    total_error = 0
    total_skipped_no_url = 0
    source_stats = {}

    for src in sources:
        print(f"\n--- 来源: {src} ---", flush=True)
        try:
            # 调用 research_sources 的搜索函数
            if src == "skills":
                result = rs.run_source("skills", args.query, args.limit)
            else:
                result = rs.run_source(src, args.query, args.limit)
        except Exception as e:
            print(f"  [FAIL] 搜索异常: {e}", flush=True)
            source_stats[src] = {"fetched": 0, "inserted": 0, "dup_url": 0,
                                 "dup_hash": 0, "error": 0, "skipped_no_url": 0,
                                 "error_msg": str(e)}
            continue

        items = result.get("items") or []
        error_msg = result.get("error")
        fetched = len(items)

        if error_msg:
            print(f"  [FAIL] {error_msg}", flush=True)

        print(f"  取到 {fetched} 条", flush=True)

        src_inserted = 0
        src_dup_url = 0
        src_dup_hash = 0
        src_error = 0
        src_skipped_no_url = 0

        for i, item in enumerate(items):
            # 限速：每条间隔 ≥1s
            if i > 0:
                time.sleep(1.0)

            row = normalize_item(item, src)
            if row.get('_skip'):
                # url 为空/非 http：直接跳过，不入库
                src_skipped_no_url += 1
                print(f"  [{i+1}/{fetched}] ⊘ 跳过(无URL): {(row.get('title') or '')[:50]}",
                      flush=True)
                continue
            status, _ = insert_one(conn, row)

            if status == "inserted":
                src_inserted += 1
                print(f"  [{i+1}/{fetched}] ✓ 入库: {row['title'][:60]}", flush=True)
            elif status == "dup_url":
                src_dup_url += 1
                print(f"  [{i+1}/{fetched}] ⊘ 重复URL: {row['title'][:60]}", flush=True)
            elif status == "dup_hash":
                src_dup_hash += 1
                print(f"  [{i+1}/{fetched}] ⊘ 重复内容: {row['title'][:60]}", flush=True)
            else:
                src_error += 1
                print(f"  [{i+1}/{fetched}] ✗ 错误: {status}", flush=True)

        source_stats[src] = {
            "fetched": fetched, "inserted": src_inserted,
            "dup_url": src_dup_url, "dup_hash": src_dup_hash,
            "error": src_error,
            "error_msg": error_msg,
            "skipped_no_url": src_skipped_no_url,
        }
        total_fetched += fetched
        total_inserted += src_inserted
        total_dup_url += src_dup_url
        total_dup_hash += src_dup_hash
        total_error += src_error
        total_skipped_no_url += src_skipped_no_url

    conn.close()

    # 汇总
    print(f"\n=== 汇总 ===", flush=True)
    print(f"查询: {args.query}", flush=True)
    print(f"来源: {','.join(sources)}", flush=True)
    print(f"取到: {total_fetched} 条", flush=True)
    print(f"入库: {total_inserted} 条", flush=True)
    print(f"跳过重复URL: {total_dup_url} 条", flush=True)
    print(f"跳过重复内容: {total_dup_hash} 条", flush=True)
    print(f"跳过无URL: {total_skipped_no_url} 条", flush=True)
    print(f"错误: {total_error} 条", flush=True)
    print(f"\n各来源明细:", flush=True)
    for src, st in source_stats.items():
        print(f"  {src}: 取到{st['fetched']} 入库{st['inserted']} "
              f"重复URL{st['dup_url']} 重复内容{st['dup_hash']} 无URL跳过{st['skipped_no_url']} 错误{st['error']}",
              flush=True)
        if st.get("error_msg"):
            print(f"    ⚠ {st['error_msg']}", flush=True)


if __name__ == "__main__":
    main()