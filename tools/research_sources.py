#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多源 research 入口（只读、无密钥）：B站 / YouTube / GitHub / skills / daemon

用法:
    python tools/research_sources.py "AI Agent 记忆系统" --sources all
    python tools/research_sources.py "伤寒论" --sources bili --limit 5
    python tools/research_sources.py "q" --sources github --json
    python tools/research_sources.py "q" --sources skills --deep   # 抓 skills.sh 页面（慢）
    python tools/research_sources.py "q" --sources daemon          # open-websearch 通用搜索

设计约束:
    - 只读，不写任何站的数据；无 API key（全部匿名公开接口）。
    - 查询间隔 >= 1 秒（_throttle，线程安全锁），别高频轰站。
    - 磁盘缓存：data/cache/research/<source>-<sha1(query)>.json，含 ts；
      TTL：github 3600s / bili 3600s / youtube 86400s / skills 604800s / daemon 3600s。
      命中即 cached=true 且不再发请求；失败结果不缓存（下次可重试）。
    - 多来源用 ThreadPoolExecutor 并发；单源失败只写 error 字段，不中断其它源。
    - GitHub 匿名 API 限速 10 次/分钟（已遇 403）：403/429 时先吃缓存；
      无缓存则退到 https://github.com/search?q=<q>&type=repositories HTML 解析
      （直连失败自动走 7890 代理）；仍失败返回空 + error，不抛异常。
    - skills 默认走 GitHub API 搜 topic:agent-skills <query>（快，~1s）；
      --deep 才抓 skills.sh 页面（需代理、JS 渲染、47-163s）。
    - daemon（open-websearch）：POST http://127.0.0.1:3000/search，
      body {"query":..,"engines":[..],"limit":N}，响应 {"status":"ok","data":{"results":[...]}}，
      解析读 data.results（不是顶层数组）。
    - 输出统一：{source,count,items:[{title,url,desc,meta}],elapsed_s,cached,error?}；
      CLI 默认每源 <=10 行，--json 出完整 JSON；退出码恒为 0（用法错误除外）。
    - 失败如实返回 error 字段，不伪造条数。
"""
import argparse
import hashlib
import http.cookiejar
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
MIN_INTERVAL = 1.0  # 查询间隔下限（秒），线程安全
YT_PROXY = os.environ.get("YT_PROXY", "http://127.0.0.1:7890")  # YT_PROXY=off 禁用
SKILLSH_PROXY = os.environ.get("SKILLSH_PROXY", "http://127.0.0.1:7890")
GH_HTML_PROXY = os.environ.get("GH_HTML_PROXY", "http://127.0.0.1:7890")
DAEMON_URL = os.environ.get("RESEARCH_DAEMON", "http://127.0.0.1:3000/search")
DAEMON_ENGINES = [e.strip() for e in os.environ.get(
    "RESEARCH_DAEMON_ENGINES", "bing,sogou").split(",") if e.strip()]

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.environ.get(
    "RESEARCH_CACHE_DIR", os.path.join(ROOT, "data", "cache", "research"))
TTL = {"github": 3600, "bili": 3600, "youtube": 86400,
       "skills": 604800, "daemon": 3600}  # 秒

_throttle_lock = threading.Lock()
_last_call = 0.0


def _throttle():
    """查询间隔 >= 1 秒（进程内全局节流，线程安全）"""
    global _last_call
    with _throttle_lock:
        wait = MIN_INTERVAL - (time.time() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.time()


def _get(url, headers=None, timeout=20, proxy=None):
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    else:
        opener = urllib.request.build_opener()
    req = urllib.request.Request(url, headers=headers or {"User-Agent": UA})
    return opener.open(req, timeout=timeout).read()


def _clean(text):
    """去掉搜索结果里的 <em> 高亮标签"""
    return re.sub(r"</?em[^>]*>", "", text or "")


def _err(source, q, msg):
    return _result(source, q, [], error=msg)


def _result(source, q, items, error=None, **extra):
    """统一输出骨架：{source,count,items:[{title,url,desc,meta}],...}"""
    r = {"source": source, "query": q, "count": len(items), "items": items}
    if error:
        r["error"] = error
    r.update(extra)
    return r


# ---------- 磁盘缓存 ----------

def _cache_path(source, q):
    digest = hashlib.sha1(q.encode("utf-8")).hexdigest()
    return os.path.join(CACHE_DIR, "%s-%s.json" % (source, digest))


def cache_load(source, q):
    """命中且未过期 -> (result, True)；否则 (None, False)"""
    try:
        with open(_cache_path(source, q), encoding="utf-8") as f:
            obj = json.load(f)
        if time.time() - float(obj.get("ts", 0)) > TTL.get(source, 3600):
            return None, False
        res = dict(obj.get("result") or {})
        res["cached"] = True
        return res, True
    except Exception:
        return None, False


def cache_store(source, q, result):
    """成功结果才缓存（error 不缓存，留重试机会）"""
    if result.get("error"):
        return
    try:
        payload = {"ts": time.time(),
                   "query": q,
                   "result": {k: v for k, v in result.items()
                             if k not in ("elapsed_s", "cached")}}
        os.makedirs(CACHE_DIR, exist_ok=True)
        tmp = _cache_path(source, q) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp, _cache_path(source, q))
    except Exception:
        pass  # 缓存失败不影响主流程


# ---------- 各来源 ----------

def bilibili_search(q, n=5):
    """B站搜索：先访问 www.bilibili.com 拿 buvid3 cookie，再调 search/type API"""
    _throttle()
    try:
        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cj))
        opener.open(urllib.request.Request(
            "https://www.bilibili.com/", headers={"User-Agent": UA}),
            timeout=20)
        buvid3 = next((c.value for c in cj if c.name == "buvid3"), None)
        if not buvid3:
            return _err("bili", q, "未拿到 buvid3 cookie（被反爬或跳转异常）")
        params = urllib.parse.urlencode(
            {"search_type": "video", "keyword": q, "page": 1})
        raw = _get("https://api.bilibili.com/x/web-interface/search/type?" + params,
                   headers={"User-Agent": UA,
                            "Referer": "https://search.bilibili.com/",
                            "Cookie": "buvid3=" + buvid3})
        data = json.loads(raw.decode("utf-8", "replace"))
        if data.get("code") != 0:
            return _err("bili", q,
                        "API code=%s %s" % (data.get("code"), data.get("message", "")))
        items = []
        for v in (data.get("data", {}).get("result") or [])[:n]:
            bvid = v.get("bvid")
            items.append({
                "title": _clean(v.get("title")),
                "url": ("https://www.bilibili.com/video/" + bvid) if bvid else None,
                "desc": _clean(v.get("description", ""))[:120],
                "meta": {"author": v.get("author"), "play": v.get("play")},
            })
        return _result("bili", q, items)
    except Exception as e:
        return _err("bili", q, "%s: %s" % (type(e).__name__, e))


def youtube_search(q, n=5):
    """YouTube 搜索：yt-dlp --flat-playlist -J；直连为空/不通时降级走代理"""
    _throttle()

    def _run(extra, timeout):
        cmd = ["yt-dlp", "ytsearch%d:%s" % (n, q), "--flat-playlist", "-J",
               "--no-warnings", "--socket-timeout", "8"] + extra
        p = subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        try:
            return json.loads(p.stdout)
        except Exception:
            return None

    data = _run([], 30)
    used_proxy = False
    if not data or not [e for e in (data.get("entries") or []) if e]:
        if YT_PROXY and YT_PROXY.lower() != "off":
            used_proxy = True
            data = _run(["--proxy", YT_PROXY], 90)
    if not data or not [e for e in (data.get("entries") or []) if e]:
        return _err("youtube", q,
                   "直连与代理均无结果（可能被墙/反爬；检查 yt-dlp 与代理）")
    items = []
    for e in (data.get("entries") or []):
        if not e:
            continue
        items.append({
            "title": e.get("title"),
            "url": e.get("url") or e.get("webpage_url"),
            "desc": "",
            "meta": {"channel": e.get("channel") or e.get("uploader"),
                     "duration": e.get("duration")},
        })
    return _result("youtube", q, items, proxy_used=used_proxy)


def _parse_gh_html(html, n):
    """解析 GitHub 仓库搜索页内嵌 JSON（payload.blackbirdSearchRoute.results）"""
    items = []
    for blob in re.findall(
            r'<script type="application/json"[^>]*>(.*?)</script>', html, re.S):
        try:
            obj = json.loads(blob)
        except Exception:
            continue
        found = []

        def walk(o):
            if isinstance(o, dict):
                if "hl_name" in o and "hl_trunc_description" in o:
                    found.append(o)
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)

        walk(obj)
        for r in found[:n]:
            name = _clean(r.get("hl_name"))
            repo = (r.get("repo") or {}).get("repository") or {}
            owner = repo.get("owner_login") or name.split("/")[0]
            rname = repo.get("name") or (name.split("/")[1] if "/" in name else name)
            items.append({
                "title": name,
                "url": ("https://github.com/%s/%s" % (owner, rname))
                       if owner and rname else None,
                "desc": _clean(r.get("hl_trunc_description", ""))[:200],
                "meta": {"stars": r.get("followers"),
                         "language": r.get("language"), "via": "html"},
            })
        if items:
            break
    return items


def github_html_fallback(q, n, api_error):
    """GitHub API 403/429 兜底：抓 HTML 搜索页（直连失败走代理）"""
    for tag, px in (("direct", None), ("proxy", GH_HTML_PROXY)):
        if tag == "proxy" and (not GH_HTML_PROXY or GH_HTML_PROXY.lower() == "off"):
            continue
        try:
            url = ("https://github.com/search?q=" + urllib.parse.quote(q)
                   + "&type=repositories")
            html = _get(url, timeout=25, proxy=px).decode("utf-8", "replace")
            items = _parse_gh_html(html, n)
            if items:
                return _result("github", q, items,
                              note="API 不可用（%s），已走 HTML 搜索兜底（%s）"
                                   % (api_error, tag))
        except Exception:
            continue
    return _err("github", q,
                "%s；HTML 兜底也失败（直连与代理均不可达或页面结构变化）" % api_error)


def github_search(q, n=5):
    """GitHub 仓库搜索：匿名 API search/repositories（限速 10 次/分钟）；
    403/429 自动退到 HTML 搜索页，不抛异常"""
    _throttle()
    try:
        url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode(
            {"q": q, "sort": "stars", "order": "desc", "per_page": n})
        raw = _get(url, headers={"User-Agent": UA,
                                 "Accept": "application/vnd.github+json"})
        data = json.loads(raw.decode("utf-8", "replace"))
        if "items" not in data:
            return github_html_fallback(q, n, data.get("message", "API 异常") or "API 异常")
        items = [{
            "title": r.get("full_name"),
            "url": r.get("html_url"),
            "desc": r.get("description") or "",
            "meta": {"stars": r.get("stargazers_count"),
                     "updated": r.get("updated_at"), "via": "api"},
        } for r in data["items"][:n]]
        return _result("github", q, items)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            return github_html_fallback(q, n, "GitHub API 限速（HTTP %s）" % e.code)
        return github_html_fallback(q, n, "HTTP %s" % e.code)
    except Exception as e:
        return github_html_fallback(q, n, "%s: %s" % (type(e).__name__, e))


def skills_search(q, n=5, deep=False):
    """skills 来源：默认 GitHub API 搜 topic:agent-skills <query>（快）；
    --deep 才抓 skills.sh 页面（直连→代理，JS 渲染，慢）"""
    if deep:
        return _skills_sh_page(q, n)
    _throttle()
    try:
        url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode(
            {"q": "topic:agent-skills %s" % q, "sort": "stars",
             "order": "desc", "per_page": n})
        raw = _get(url, headers={"User-Agent": UA,
                                 "Accept": "application/vnd.github+json"})
        data = json.loads(raw.decode("utf-8", "replace"))
        if "items" not in data:
            return github_html_fallback(
                "topic:agent-skills %s" % q, n,
                data.get("message", "API 异常") or "API 异常")
        items = [{
            "title": r.get("full_name"),
            "url": r.get("html_url"),
            "desc": r.get("description") or "",
            "meta": {"stars": r.get("stargazers_count"),
                     "via": "github topic:agent-skills"},
        } for r in data["items"][:n]]
        if not items:
            return _err("skills", q,
                        "topic:agent-skills %s 无匹配（total_count=%s），"
                        "可试 --deep 抓 skills.sh" % (q, data.get("total_count", 0)))
        return _result("skills", q, items)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            return github_html_fallback(
                "topic:agent-skills %s" % q, n, "GitHub API 限速（HTTP %s）" % e.code)
        return github_html_fallback("topic:agent-skills %s" % q, n, "HTTP %s" % e.code)
    except Exception as e:
        return github_html_fallback("topic:agent-skills %s" % q, n,
                                    "%s: %s" % (type(e).__name__, e))


def _skills_sh_page(q, n=5):
    """--deep：抓 skills.sh 页面（技能 slug 在服务端渲染的三段式 href）"""
    _throttle()
    out = {"source": "skills", "query": q, "count": 0, "items": []}
    html = None
    page_error = None
    for tag, px in (("direct", None), ("proxy", SKILLSH_PROXY)):
        if tag == "proxy" and (not SKILLSH_PROXY or SKILLSH_PROXY.lower() == "off"):
            continue
        try:
            html = _get("https://skills.sh/", timeout=20, proxy=px).decode(
                "utf-8", "replace")
            out["page_via"] = tag
            break
        except Exception as e:
            page_error = "%s: %s" % (type(e).__name__, e)
    if html is not None:
        slugs = re.findall(
            r'href="(/[a-z0-9][a-z0-9._-]*/[a-z0-9][a-z0-9._-]*/[a-z0-9][a-z0-9._-]+)"',
            html)
        seen, items = set(), []
        for s in slugs:
            if s in seen or len(items) >= n:
                continue
            seen.add(s)
            items.append({"title": s.split("/")[-1], "url": "https://skills.sh" + s,
                          "desc": "", "meta": {"slug": s, "via": "skills.sh page"}})
        out["count"] = len(items)
        out["items"] = items
    if page_error and not out.get("items"):
        out["error"] = page_error
    if out["count"] == 0 and not out.get("error"):
        out["error"] = "skills.sh 页面未取到技能列表（直连与代理均失败或页面结构变化）"
    return _result("skills", q, out.get("items", []), error=out.get("error"))


def daemon_search(q, n=5):
    """open-websearch daemon：POST /search，解析 data.results（不是顶层数组）"""
    _throttle()
    try:
        body = json.dumps({"query": q, "engines": DAEMON_ENGINES,
                           "limit": n}).encode("utf-8")
        req = urllib.request.Request(
            DAEMON_URL, data=body,
            headers={"Content-Type": "application/json", "User-Agent": UA})
        with urllib.request.build_opener().open(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        payload = data.get("data") or {}
        results = payload.get("results") or []
        items = [{
            "title": _clean(it.get("title")),
            "url": it.get("url"),
            "desc": _clean(it.get("description", ""))[:200],
            "meta": {"engine": it.get("engine"), "source": it.get("source")},
        } for it in results[:n]]
        if not items:
            return _err("daemon", q,
                       "daemon 无结果（data.results 为空；检查 daemon 是否在跑）")
        return _result("daemon", q, items)
    except Exception as e:
        return _err("daemon", q, "%s: %s" % (type(e).__name__, e))


SOURCES = {
    "bili": bilibili_search,
    "youtube": youtube_search,
    "github": github_search,
    "skills": skills_search,
    "daemon": daemon_search,
}


def run_source(name, q, n, deep=False):
    """单源执行：缓存优先；未命中才发请求；失败只写 error"""
    t0 = time.time()
    cached, hit = cache_load(name, q)
    if hit:
        cached["elapsed_s"] = round(time.time() - t0, 1)
        return cached
    try:
        if name == "skills":
            r = skills_search(q, n, deep=deep)
        else:
            r = SOURCES[name](q, n)
    except Exception as e:
        r = _err(name, q, "%s: %s" % (type(e).__name__, e))
    r["elapsed_s"] = round(time.time() - t0, 1)
    r["cached"] = False
    cache_store(name, q, r)
    return r


def main():
    ap = argparse.ArgumentParser(description="多源 research 入口（只读、无密钥）")
    ap.add_argument("query", help="搜索词")
    ap.add_argument("--sources", default="all",
                    help="all 或逗号分隔：bili,youtube,github,skills,daemon")
    ap.add_argument("--limit", type=int, default=5, help="每来源条数")
    ap.add_argument("--json", action="store_true", help="输出完整 JSON")
    ap.add_argument("--deep", action="store_true",
                    help="skills 抓 skills.sh 页面（慢，需代理）")
    args = ap.parse_args()

    if args.sources.strip().lower() == "all":
        wanted = ["bili", "youtube", "github", "skills"]
    else:
        wanted = [s.strip() for s in args.sources.split(",") if s.strip()]
    unknown = [s for s in wanted if s not in SOURCES]
    if unknown:
        sys.exit("未知来源: %s（可选 %s）" % (",".join(unknown), ",".join(SOURCES)))

    t0 = time.time()
    results = {}
    with ThreadPoolExecutor(max_workers=max(len(wanted), 1)) as ex:
        futs = {ex.submit(run_source, name, args.query, args.limit, args.deep): name
                for name in wanted}
        for fut in as_completed(futs):
            name = futs[fut]
            try:
                results[name] = fut.result()
            except Exception as e:
                results[name] = _err(name, args.query,
                                    "%s: %s" % (type(e).__name__, e))
    report = {"query": args.query,
              "total_elapsed_s": round(time.time() - t0, 1),
              "results": results}

    if args.json:
        text = json.dumps(report, ensure_ascii=False, indent=2)
    else:
        for name in wanted:
            r = results.get(name) or {}
            status = "OK %d条" % r.get("count", 0) if not r.get("error") \
                else "FAIL " + str(r.get("error"))
            cached_tag = " cached=true" if r.get("cached") else ""
            print("[%s] %s (%.1fs%s)" % (name, status, r.get("elapsed_s", 0), cached_tag),
                  flush=True)
            for it in (r.get("items") or [])[:9]:
                label = (it.get("title") or "?")[:80]
                url = it.get("url") or ""
                print("    - %s %s" % (label, ("<%s>" % url) if url else ""),
                      flush=True)
        text = json.dumps(report, ensure_ascii=False, indent=2)

    out_path = os.environ.get("RESEARCH_OUT")
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(text)
        print("\nJSON -> %s" % out_path)
    else:
        print("\n" + text)


if __name__ == "__main__":
    main()
