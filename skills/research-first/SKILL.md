---
name: research-first
description: 动手前先调研：用 research_sources.py 六源并发检索（B站/YouTube/GitHub/skills/daemon/Google/微信），结果写回 mem。触发：外部事实/工具选型/版本变化/用户给链接/mem 命中<2。
---

# research-first：每任务先调研

全局规则「先调研后动手」的执行入口。任何实现任务开始前，先跑本 skill 检索外部事实，
优先复用成熟轮子，禁止不调研就手搓。

## 何时用（任一触发）

- 需要**外部事实**：库版本、API 行为、价格、上游 changelog、issue 状态。
- **工具/库选型**：先搜有没有现成方案（OCR 找识别库、IM 找通话组件），再决定手搓与否。
- **版本可能已变化**：依赖升级、框架大版本、CLI 参数漂移。
- **用户给了链接**要核实内容真伪/时效。
- **mem 检索命中 <2 条**：本地没有可直接复用的结论，先补外部证据。
- 不触发：纯本地重构、mem 已有 ≥2 条直接结论、纯文档排版。

## 命令（tools/research_sources.py，只读、无密钥）

    # 六源并发（默认 B站/YouTube/GitHub/skills/Google/微信），冷跑 <30s、热缓存 <3s
    python tools/research_sources.py "AI Agent 记忆系统" --sources all

    # 单源 + 条数
    python tools/research_sources.py "伤寒论" --sources bili --limit 5

    # 完整 JSON（写回 mem 用这个）
    python tools/research_sources.py "q" --sources all --json

    # skills 默认走 GitHub API topic:agent-skills（快）；--deep 才抓 skills.sh 页面（47-163s，需代理）
    python tools/research_sources.py "q" --sources skills --deep

    # 通用网页搜索（open-websearch daemon，解析 data.results）
    python tools/research_sources.py "k3s 运维" --sources daemon

    # Google 搜索（Playwright 无头浏览器）
    python tools/research_sources.py "q" --sources google

    # 微信文章搜索（Google site:mp.weixin.qq.com + 可选 sogou 兜底）
    python tools/research_sources.py "q" --sources wechat

行为口径：

- 磁盘缓存 `data/cache/research/<source>-<sha1(query)>.json`（含 ts）；
  TTL：github/bili/daemon/google/wechat 3600s、youtube 86400s、skills 604800s；命中标 `cached=true` 且零请求。
- 多源 ThreadPoolExecutor 并发（google/wechat 因 Playwright 限制串行在主线程）；
  单源失败只写 `error` 字段，不中断其它源；退出码恒 0。
- GitHub 匿名 API 限速 10 次/分钟：403 时先吃缓存，无缓存退到 github.com HTML 搜索页解析。
- Google/微信搜索需 Playwright + chromium（`pip install playwright && python -m playwright install chromium`）。
- 微信搜索 = Google `site:mp.weixin.qq.com` 搜索（一级）+ 无 site: 追加过滤（二级）+ 可选 sogou 兜底（`WECHAT_SOGOU=1`）。
- 查询间隔 ≥1s；失败如实返回，不伪造条数。

## 写回 mem（zhishu-memory.remember）

每条命中一个 `remember(kind="decision")`，正文五要素：

- `title`：条目标题（仓库 full_name / 视频标题 / 文章标题）
- `url`：原文链接（可回读复核）
- `date`：来源日期（页面 description 里的日期或检索当天，标注「检索日」）
- `snippet`：≤120 字关键句（为什么与本任务相关）
- `source`：来源名（bili/youtube/github/skills/daemon/google/wechat）+ 引擎（bing/sogou）

示例：

    zhishu-memory.remember({
      kind: "decision",
      text: "选型证据：mem0（github，70244★，memory layer for AI agents）
             https://github.com/mem0ai/mem0 2026-12-09 检索
             snippet: Drop-in memory infrastructure for AI agents, context that persists.
             source: github（api）"
    })

调研结论与 mem 旧结论冲突时，以外部证据 + 最新 decision 为准，并在 remember 里写明冲突点。

## 已知局限（读结果前先看）

- **youtube**：直连常无结果，必须走代理 `http://127.0.0.1:7890`（脚本自动降级，YT_PROXY 可覆盖）。
- **skills.sh 页面**：需代理 + JS 渲染，47-163s，故默认改用 GitHub API topic:agent-skills（快）；
  中文 query 在该 topic 下常 0 匹配（返回明确 error，可 --deep 再抓页面）。
- **github**：匿名 10 req/min，超限 403 → 脚本自动 HTML 兜底；HTML 兜底依赖页面内嵌 JSON 结构，
  GitHub 改版时需更新 `_parse_gh_html`。
- **sogou 反爬**：daemon 的 sogou 引擎常被反爬（空结果或跳转链），bing 引擎为主力；
  daemon 3000 端口未起时 daemon 源报 error，不影响其它源。
- **Google 搜索**：Playwright 无头浏览器直连；反爬检测 unusual traffic 时返回 error；
  需 `pip install playwright && python -m playwright install chromium`；代理 `BROWSER_PROXY` 可覆盖。
- **微信搜索**：Google `site:mp.weixin.qq.com` 为一级（中文 query 仅返回 1 条，Google 索引限制）；
  不足 3 条时追加无 site: 搜索并过滤 mp.weixin.qq.com；可选 `WECHAT_SOGOU=1` 尝试 sogou 兜底
  （sogou 服务端硬封 Content-Length=0，通常无效）。
- 缓存 TTL 内结果不刷新：需要最新数据时先删 `data/cache/research/<source>-<sha1>.json` 再跑。
