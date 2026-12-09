#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性回填脚本（S4-fix）：修复已入库的 cms.cms_external_docs

按 S4-fix 规则补齐存量行：
  1. url 为空/非 http：B站用 arcurl 拼真实地址（课程类条目无 bvid）；YouTube 用视频 id 拼
  2. title 为 URL/空：抓页面 og:title/<title>；抓不到截 URL 末段
  3. article/doc 抓正文存 content_md；视频保留描述
  4. 重算 content_hash / quality，按 id UPDATE

用法: python tools/cms_ingest_backfill.py [--dry-run]
只写 cms.cms_external_docs；抓取限速 ≥1s（复用 cms_ingest 的 gate）。
"""
import argparse
import hashlib
import http.cookiejar
import json
import re
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, __file__.rsplit("\\", 1)[0] if "\\" in __file__ else ".")
sys.path.insert(0, r"D:\code\dsh-zhishu-memory\tools")
import cms_ingest as ci  # noqa: E402
import research_sources as rs  # noqa: E402

UPDATE_SQL = """
UPDATE cms.cms_external_docs
SET url=%s, canonical_url=%s, title=%s, content_md=%s,
    content_hash=%s, quality=%s, excerpt=%s
WHERE id=%s
"""

SELECT_SQL = """
SELECT id, content_type, source, url, title, author, publish_at,
       content_md, meta
FROM cms.cms_external_docs ORDER BY id
"""


def clean_url(u):
    """去掉 query/尾斜杠。"""
    return (u or "").split("?")[0].rstrip("/")


def bili_search_raw(q, n=5):
    """直接调 B站搜索 API（保留 arcurl，ketang 课程条目无 bvid）。"""
    rs._throttle()
    try:
        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cj))
        opener.open(urllib.request.Request(
            "https://www.bilibili.com/", headers={"User-Agent": rs.UA}),
            timeout=20)
        buvid3 = next((c.value for c in cj if c.name == "buvid3"), None)
        if not buvid3:
            return []
        params = urllib.parse.urlencode(
            {"search_type": "video", "keyword": q, "page": 1})
        raw = opener.open(urllib.request.Request(
            "https://api.bilibili.com/x/web-interface/search/type?" + params,
            headers={"User-Agent": rs.UA,
                     "Referer": "https://search.bilibili.com/",
                     "Cookie": "buvid3=" + buvid3}), timeout=20).read()
        data = json.loads(raw.decode("utf-8", "replace"))
        if data.get("code") != 0:
            return []
        out = []
        for v in (data.get("data", {}).get("result") or [])[:n]:
            out.append({
                "title": rs._clean(v.get("title")),
                "arcurl": v.get("arcurl") or "",
                "bvid": v.get("bvid") or "",
                "author": v.get("author") or "",
            })
        return out
    except Exception:
        return []


def fix_url(row):
    """返回 (new_url, note)。url 正常时原样返回。"""
    url = (row["url"] or "").strip()
    if url.lower().startswith("http"):
        return url, ""
    source = row["source"]
    title = row["title"] or ""
    if source == "bilibili":
        # 课程类条目无 bvid：用标题重搜，取 arcurl
        entries = bili_search_raw(title, 5)
        pick = None
        for e in entries:
            if e.get("author") and e["author"] == (row["author"] or ""):
                pick = e
                break
        if pick is None:
            for e in entries:
                if e["title"] == title:
                    pick = e
                    break
        if pick is None and entries:
            pick = entries[0]
        if pick:
            for base in (pick.get("arcurl") or "",
                         ("https://www.bilibili.com/video/" + pick["bvid"]
                          if pick.get("bvid") else "")):
                if base.lower().startswith("http"):
                    return clean_url(base), "bili 重搜取 arcurl"
        return "", "bili 重搜失败"
    if source == "youtube":
        m = re.search(r"([\w-]{11})", title or "")
        if m:
            return "https://www.youtube.com/watch?v=" + m.group(1), "yt 视频id拼"
    return "", "无法修复 url"


def fix_title(row, url):
    """返回 (new_title, note)。"""
    title = (row["title"] or "").strip()
    if title and not title.lower().startswith("http"):
        return title, ""
    fetched = ci.fetch_page_title(url)
    if fetched:
        return fetched, "页面 og:title/<title>"
    seg = url.rstrip("/").split("/")[-1][:120]
    return (seg or url), "截 URL 末段"


def fix_content(row, url):
    """返回 (new_content_md, note)。视频类保留原描述。"""
    if row["content_type"] not in ("article", "doc"):
        return row["content_md"], "视频保留描述"
    fetched = ci.fetch_article_content(url)
    if fetched and len(fetched) > len(row["content_md"] or ""):
        return fetched, "抓正文 %d 字" % len(fetched)
    return row["content_md"], "正文未抓到/更短，保留原"


def main():
    ap = argparse.ArgumentParser(description="cms_external_docs 存量回填（S4-fix）")
    ap.add_argument("--dry-run", action="store_true", help="只打印不写库")
    args = ap.parse_args()

    conn = ci.get_pg_conn()
    cur = conn.cursor()
    cur.execute(SELECT_SQL)
    rows = cur.fetchall()
    print("存量 %d 行" % len(rows), flush=True)

    fixed = 0
    for (rid, ctype, source, url, title, author, publish_at,
         content_md, meta) in rows:
        meta = meta if isinstance(meta, dict) else json.loads(meta or "{}")
        new_url, url_note = fix_url({"url": url, "source": source,
                                    "title": title, "author": author})
        new_title, title_note = fix_title({"title": title}, new_url)
        new_content, content_note = fix_content({"content_type": ctype,
                                                "content_md": content_md},
                                               new_url)
        new_hash = hashlib.sha256(new_content.encode("utf-8")).hexdigest()
        new_quality = ci.compute_quality(new_title, new_content,
                                        publish_at, author, source)
        excerpt = new_content[:300]
        print("[%s] %s" % (rid[:8],
              " | ".join(x for x in [url_note, title_note, content_note]
                         if x) or "无变化"), flush=True)
        print("    url: %s -> %s" % (url or "(空)", new_url or "(失败)"),
              flush=True)
        print("    title: %s -> %s" % ((title or "")[:40], new_title[:40]),
              flush=True)
        print("    content_md: %d -> %d 字, quality -> %s"
              % (len(content_md or ""), len(new_content), new_quality),
              flush=True)
        if new_url != url or new_title != title or new_content != content_md:
            fixed += 1
            if not args.dry_run:
                cur.execute(UPDATE_SQL, (new_url, new_url, new_title,
                                        new_content, new_hash, new_quality,
                                        excerpt, rid))
                conn.commit()
    cur.close()
    conn.close()
    print("实际回填 %d 行（dry_run=%s）" % (fixed, args.dry_run), flush=True)


if __name__ == "__main__":
    main()
