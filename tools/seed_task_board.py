"""灌任务看板种子卡片：`python tools/seed_task_board.py`（2026-11-28）。

卡片来源：`C:\\Users\\<user>\\Documents\\默认项目\\audit-20261128\\05-整改工单.md` 的 25 张工单
（每张拆「先确认 + 再执行」= 50 张）+ 5 项未闭合 + 4 条积压待审 + 10 条报告独立小点
+ 7 张看板自身卡 = **76 张**，一张卡一个最小点。

为什么直写表、不走 `remember`：`remember` 的事项归属本轮持续失败
（`issue.ok=false`：`KeyError: 'issue-77d6cf72'`、`UnicodeDecodeError ... 0x9a in position 3486273`，
见 WO-F1 与 `app/issues.py:906,934-937`）。看板是结构化状态数据，本来也不该塞进记忆正文。

幂等：按 `(user_id, card_key)` 唯一键 `on conflict do nothing`——重复跑不产生重复卡片，
**也不会覆盖你在页面上拖过的状态**（拖过的卡状态在库里，种子只补新建那几张）。

凭据：DSN 只从进程环境 `MEM_DSN` 或仓库 `.env` 读，日志只打 host:port/db 与口令长度，值不外流。

参数：
  --dry-run   只打印将要灌的卡片与栏位统计，不写库
  --stats     只打印当前表内栏位统计
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from typing import Any

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

try:
    import psycopg
except ImportError:  # 容器里一定有；宿主缺 psycopg 时给一句能照着办的话
    print("需要 psycopg：pip install \"psycopg[binary]\"（或在容器里跑：docker exec zhishu-mem-app python /app/tools/seed_task_board.py）")
    raise SystemExit(1)

TZ = "Asia/Shanghai"
AUTH = "audit-20261128/05-整改工单.md"
GATE = "需用户单独授权（授权前不改代码/配置、不重启服务、不做生产变更）"
SSH = "需一次交互式 SSH 输口令并把私钥加入 ssh-agent（私钥内容不进聊天/文档/git）"
SERVER = "需服务器侧信息（本轮已定：只做到外部探测为止）"


def card(key: str, wo: str, batch: str, title: str, detail: str,
         col: str = "running", owner: str = "ai", blocked: str = "",
         source: str = AUTH, anchor: str = "", kind: str = "task") -> dict[str, Any]:
    return {
        "key": key, "wo": wo, "batch": batch, "title": title, "detail": detail,
        "col": col, "owner": owner, "blocked": blocked, "source": source,
        "anchor": anchor, "kind": kind,
    }


WO_CARDS: list[dict[str, Any]] = []


def wo(code: str, batch: str, confirm: tuple[str, str], run: tuple[str, str], *,
       confirm_col: str = "running", confirm_owner: str = "ai", confirm_blocked: str = "") -> None:
    """一张工单 → 两张最小点卡片：先确认（AI 能自己查）+ 再执行（等你授权）。"""
    WO_CARDS.append(card(f"{code}-confirm", code, batch, f"先确认｜{confirm[0]}", confirm[1],
                         col=confirm_col, owner=confirm_owner, blocked=confirm_blocked))
    WO_CARDS.append(card(f"{code}-exec", code, batch, f"再执行｜{run[0]}", run[1],
                         col="waiting", owner="owner", blocked=GATE))


wo("WO-A1", "A",
   ("dev 栈端口与 override 现状", "读 docker-compose.dev.override.yml:6-16 的 ports 形态；确认有没有其它设备直连 41000/41001/41002/41010/41011"),
   ("把 41000-41011 收回 loopback", "ports 全部加 127.0.0.1: 前缀（照抄 docker/compose.yml:29,73,107,122）；验收 Test-NetConnection 192.168.31.20 全 False、本机访问三站与 API 正常"),
   confirm_blocked="跨设备预览要改走 SSH 隧道，先确认有没有这种用法")
wo("WO-A2", "A",
   ("当前网络配置文件类别", "实测 Domain=True / Private=False / Public=False；先确认是不是把实际公网识别成了 Private"),
   ("启用 Private 配置文件防火墙", "Docker/WSL2 入站按程序放行，不整段放开；验收 Get-NetFirewallProfile 三个 profile 均 Enabled=True"),
   confirm_blocked="启用防火墙会瞬时打断现有连接，动之前你要知道")
wo("WO-A3", "A",
   ("生产 <prod-port> 暴露面确认", "TCP 可达已实测（P0）；实际 listen_addresses 与放行来源未取到，属本轮未闭合项"),
   ("按确认结果收紧 <prod-port>", "listen_addresses / pg_hba / 云安全组三层任一收紧即达验收；先出方案再动"),
   confirm_col="attention", confirm_owner="owner", confirm_blocked=f"{SERVER}；{SSH}")
wo("WO-B1", "B",
   ("现跑镜像的 SHA 可否追溯", "zhishu-api:0010 / zhishu-web:0011 是裸 tag，反查不到 commit"),
   ("构建统一走 deploy/build-from-sha.sh", "compose 删 build: 段只引用镜像名（现状 deploy/docker-compose.yml:9-14）；门禁 tag 匹配 :[a-z]+-[0-9a-f]{8}"),
   confirm_blocked="线上镜像信息要从服务器取")
wo("WO-B2", "B",
   ("逐条定性 295 处未提交改动", "提交 / 丢弃 二选一，先清干净再上门禁；不清等于闸门空转"),
   ("precheck 加两条硬闸门（fail 不是 warn）", "① tag 必须含 -<sha8>（现状仅 warn，deploy/deploy-precheck.sh:227）；② 工作树必须 clean；验收脏树返回非 0"),
   confirm_blocked="295 处改动清单要逐条过，得你参与定性")
wo("WO-B3", "B",
   ("读 api/go.mod 的 toolchain 声明", "CI 写死 go-version 1.24（.github/workflows/ci.yml:70）与 dev 镜像 golang:1.25-alpine（docker-compose.dev.yml:22）漂移"),
   ("CI 用 go-version-file、dev 镜像对齐", "两处引用同一来源，以 go.mod 为准；验收 CI 与 dev 容器 go version 输出一致"),
   confirm_blocked="升级窗口要验依赖兼容")
wo("WO-C1", "C",
   ("列出 filterCond 的产生点与拼装点", "手写单引号转义拼 SQL：api/internal/hotstats/page.go:378，调用面 api/internal/store/admin_tables.go:671；列名有白名单，值只靠自己转义"),
   ("filterCond 返回 (sql, []any) 值走参数绑定", "$n 占位符 + args；类型签名强制调用方接收 args；验收新增单测断言「SQL 串里不出现来自请求的值」且改造前后结果集逐行一致"),
   confirm_blocked="P0 注入面：改完可本机验证，但动的是线上代码")
wo("WO-C2", "C",
   ("确认最小 fixture 库要什么", "现状 ci.yml:76-80 用 grep -v 排除整个 httpapi 包；fixture 库不许与生产库共享"),
   ("CI 加 services: postgres:16 放开三组真库用例", "先只放开 page_rules / x_library_push / x_sync_push（docs/08-tech-debt.md P0-3）；验收故意破坏鉴权分支时 CI 变红"),
   confirm_blocked="CI 配置与时长变化，由你定")
wo("WO-C3", "C",
   ("确认有没有必须跨子域共享会话的功能", "六域名同机：zhishu/gx/free/m/api2/mem，cookie 现在覆盖整棵 .mingzhang.cc"),
   ("cookie 域收到单站 + 生产 CookieSecure=true", "api/internal/auth/options.go:54 不再靠请求头推断；验收 Set-Cookie 的 Domain 为单站点"),
   confirm_owner="owner", confirm_blocked="这项会打断现有跨子域登录态，必须你确认依赖清单")
wo("WO-D1", "D",
   ("取雷池 SafeLine 的 CC 阈值与命中规则", "本轮未取到；实测默认 UA 首请求 200/87578B，连续 8 次全 429/737B，无 Retry-After，每次下发 sl-session 会话 cookie"),
   ("限速加 Retry-After 与突发窗口", "/api/health、静态资源、/img 免限速；拒绝页不下发会话 cookie；探针 UA 白名单（deploy/site-uptime-check.sh:31 当前会自触限流）；阈值数字你定"),
   confirm_col="attention", confirm_owner="owner", confirm_blocked=f"{SERVER}；{SSH}")
wo("WO-D2", "D",
   ("确认 nginx 与 SafeLine 谁下发响应头", "两层都加会重复叠加；实测三站与 m 站无 HSTS/CSP/XFO/nosniff/Referrer-Policy，协议仅 HTTP/1.1"),
   ("下发四个安全响应头并铺 CSP", "HSTS includeSubDomains + nosniff + strict-origin-when-cross-origin + frame-ancestors 'none'，再 CSP report-only 观察两周"),
   confirm_blocked="上 HSTS 前必须确认子域证书自动续期可靠（本轮未取到，属 WO-A3 同源未闭合）")
wo("WO-D3", "D",
   ("确认发布路径有没有缓存清理能力", "主站 private,no-cache,no-store；m 站 s-maxage=31536000 + x-nextjs-cache: HIT，无 stale-while-revalidate"),
   ("公开页 s-maxage=60~300 + swr=86400", "发布路径配缓存清理；登录态/私有页保持不缓存；验收发布后 5 分钟内可见"),
   confirm_blocked="缓存命中会延迟内容生效，发布节奏要一起定")
wo("WO-D4", "D",
   ("核对 sitemap 应含的 URL 清单", "robots.txt / sitemap.xml / llms.txt / security.txt 四项全 404，且 404 返回 43KB 完整 HTML 壳"),
   ("补齐四项静态文件并让 404 轻量", "口径见 docs/65-shared-seo-and-nav.md、docs/64-seo-and-zero-downtime.md；验收四项 200、404 响应体 <5KB"),
   confirm_blocked="需站点路由与发布配合")
wo("WO-D5", "D",
   ("取 mem 站 nginx 上游与容器状态", "mem.mingzhang.cc 502（同机其余域名 200/429）；本机 dev 记忆栈健康，说明问题在入口侧"),
   ("按只读定位清单修 mem 站上游", "验收 https://mem.mingzhang.cc/ 非 502；本轮只能派单不能定位"),
   confirm_col="attention", confirm_owner="owner", confirm_blocked=f"{SERVER}；{SSH}")
wo("WO-E1", "E",
   ("确认 search_docs 落在哪套库并抓 SQL 形态", "本机共享 PG16 还是 zhishu-mem-pg；实测 seq_scan=1011、读 117,952,330 行"),
   ("检索列建 pg_trgm 索引并改写 SQL", "扩展已装；work_mem 会话级 16-32MB 观察不改全局；验收 EXPLAIN (ANALYZE,BUFFERS) 由 Seq Scan 变 Index Scan；生产走 CONCURRENTLY"),
   confirm_blocked="生产建索引占空间、写入放大，需窗口")
wo("WO-E2", "E",
   ("导出 636 表 × 1826 索引的 idx_scan 清单", "384/636 表 idx_scan=0；重点核 mz_pv 964,415 行 idx_scan=2、cms_resource_look 540,058/0、cms_book_chapters_look 504,022/0 的访问方"),
   ("零使用档出删除清单交你签", "分零使用/低频/热三档；每条删除前留 CREATE INDEX 备份；验收清单可复算"),
   confirm_owner="owner", confirm_blocked="删索引会暴露未登记的慢查询，需配套 WO-E3 的观测能力")
wo("WO-E3", "E",
   ("确认 shared_preload_libraries 的变更窗口", "改这个要重启 PG，是批次 E 里唯一硬性停机项；现状扩展只有 pg_trgm + plpgsql"),
   ("装 pg_stat_statements 并接最小查看入口", "验收 select query, calls, mean_exec_time from pg_stat_statements order by 3 desc limit 20 有数据"),
   confirm_owner="owner", confirm_blocked="需单独授权一次 PG 重启停机窗口")
wo("WO-E4", "E",
   ("逐表核对 60+ 无主键表的重复行", "含 cms_book / cms_content / cms_relations / compare_*；无主键表常带重复行"),
   ("出清单与去重方案后逐表加主键", "migration 里加「新表必须有主键」硬约束；验收 table_constraints 覆盖目标表、门禁对无主键新表失败"),
   confirm_owner="owner", confirm_blocked="动数据：需逐表备份与行数对账")
wo("WO-E5", "E",
   ("确认日志消费方与 todo schema 来源", "sys_api_log 1,354,002 行 / 540MB 在主库；todo schema 1403.1MB / 405 表，占库 54%"),
   ("日志按月分区归档 + todo 出三档清单", "主库只留 30-90 天，分区统一 PARTITION BY RANGE；删除档逐档签字并先全量备份"),
   confirm_owner="owner", confirm_blocked="删数据不可逆，必须逐档签字")
wo("WO-F1", "F",
   ("复现两种归属报错并定位偏移字节", "KeyError: 'issue-77d6cf72'（app/issues.py:906）；UnicodeDecodeError 0x9a @3486273 疑似 GBK 残留（app/issues.py:934-937、app/service.py:953-956）；写入都成功、仅事项归属失败"),
   ("归属阶段显式编码 + 降级不抛异常", "读语料指定编码 + errors=replace；归属失败降级为「显式不归属 + 告警 + 可重试标记」；验收连续 10 次写入 issue.ok 全 true 或带可补偿标记"),
   confirm_blocked="91% 未进事项树的可复现来源，影响每次写回")
wo("WO-F2", "F",
   ("先补最小回归测试（现缺）", "app/service.py 183KB 单体；没有回归测试就拆，等于蒙眼改检索链路"),
   ("按 search/issues/review/store 四层拆分", "对外 MCP 工具签名不变；分模块提交、逐段回退"),
   confirm_blocked="拆分期间不动线上 MCP 服务版本")
wo("WO-F3", "F",
   ("确认哪些大文件是数据快照", "仓库 167MB 级噪声；docs/ 202 文件 158 md，编号重复且三套命名并存"),
   (".gitignore 补数据目录 + docs 编号总表", "重复项加 -deprecated 并留跳转说明，新文档走单一命名式；验收 git count-objects -vH 明显下降"),
   confirm_blocked="涉及历史文件改名，要同步引用处")
wo("WO-F4", "F",
   ("查敏感文件的跟踪状态与历史提交", "deploy/hindsight.env、deploy/hindsight.run.env、deploy/embed-41014.key、deploy/embed-proxy.token —— 只登记位置与类型，值不外流"),
   (".gitignore 加 *.env/*.key/*.token + CI 门禁", "验收 git ls-files 不含上述文件、CI 检查「密钥形态文件不得入库」"),
   confirm_blocked="已入库的走历史清理评估，重写历史属破坏性操作需单独授权")
wo("WO-F5", "F",
   ("确认审核端点是否要求 MEM_REVIEW_TOKEN", "实测面板 7 页无待审页签（panel/src/App.jsx:24-32）；/console/api/* 除 compat/apply、compat/prompt 外全是 GET（app/console.py:523-538）；审核只在 MCP 工具里 → 待审积压的结构性原因"),
   ("面板加待审区与规则页签 + pending/review 端点", "GET /console/api/pending、POST /console/api/review（token 校验 + 审计）、GET/POST /console/api/rules；页头显示待审条数与最老时长徽标"),
   confirm_blocked="新增写端点 = 新增攻击面，必须带 token 校验且只绑 loopback")
wo("WO-F6", "F",
   ("确认面板当前跑的构建产物", "docker ps 显示 zhishu-mem-panel:1，compose 声明 zhishu-mem-panel:20261127（app 侧一致）；另宿主 settings.json 的 memDataDir 与 compose 挂载目录漂移"),
   ("compose up -d --build panel 对齐 + /healthz 自报 tag", "tag 双写进 compose 与 MEM_IMAGE_TAG（照 app 侧 docker/compose.yml:67-70）；验收 docker ps 镜像列与 compose 逐行一致"),
   confirm_blocked="重建面板容器会短暂中断 41013 页面访问（不动数据卷）")

OPEN_CARDS = [
    card("OPEN-waf", "WO-D1", "D", "未闭合｜WAF 429 规则细节", "雷池 CC 阈值与命中规则未取到；429 无 Retry-After 且每次下发 sl-session", "attention", "owner", f"{SERVER}；{SSH}"),
    card("OPEN-502", "WO-D5", "D", "未闭合｜mem.mingzhang.cc 502 的上游", "nginx mem 块的 upstream 与容器状态未取；本机 dev 记忆栈健康，问题在入口侧", "attention", "owner", f"{SERVER}；{SSH}"),
    card("OPEN-cert", "WO-D2", "D", "未闭合｜证书到期时间与自动续期", "HSTS 前置条件：子域证书自动续期是否可靠，本轮未取到", "attention", "owner", f"{SERVER}；{SSH}"),
    card("OPEN-<prod-port>", "WO-A3", "A", "未闭合｜<prod-port> 实际监听与放行来源", "TCP 可达已实测；listen_addresses、pg_hba、云安全组三层都没看到", "attention", "owner", f"{SERVER}；{SSH}"),
    card("OPEN-backup", "WO-E5", "E", "未闭合｜生产备份是否真的成功", "有无备份任务、最近一次成功时间、能否恢复，本轮全未验证", "attention", "owner", f"{SERVER}；{SSH}"),
]

PEND_CARDS = [
    card("PEND-95b9ef5c", "", "board", "待你审｜41012 容器化红线例外：按宿主暴露面判，不按容器判",
         "积压最老的一条。我的建议 pass：暴露面按 compose ports 只绑 127.0.0.1 判，符合 2026-11-26 事故后的红线口径",
         "waiting", "owner", "已超 24h 阈值（实测最老 36.9h）；要逐条 pass/reject，我只发事实不代批",
         source="zhishu-memory", anchor="cloud/owner/pending/20261127-95b9ef5c.md"),
    card("PEND-6695420c", "", "board", "待你审｜41012 容器化事实清单（谁批准/仓库/回滚/日志/桥）",
         "事实清单类记录，建议 pass；它给后面两条提供台账",
         "waiting", "owner", "同上，积压里第二条", source="zhishu-memory", anchor="cloud/owner/pending/20261127-6695420c.md"),
    card("PEND-e0f5554f", "", "board", "待你审｜容器化保留后三件落地（git/tag 重建/台账/桥 key）+ settings.json 事故",
         "含一次 settings.json 编码事故的记录，建议 pass；事故整改的凭据收口已另立看板卡 BOARD-CRED",
         "waiting", "owner", "同上，积压里第三条", source="zhishu-memory", anchor="cloud/owner/pending/20261127-e0f5554f.md"),
    card("PEND-6ce4fc1d", "", "board", "待你审｜post-reload selftest 2026-11-27T09:18:55（kind=note）",
         "唯一记录「未逐项批红」自报痕迹的条目；建议 pass 保留审计痕迹，reject 会自掉证据",
         "waiting", "owner", "同上，积压里最新一条", source="zhishu-memory", anchor="cloud/owner/pending/20261127-6ce4fc1d.md"),
]

EVIDENCE_CARDS = [
    card("EVD-429", "WO-D1", "D", "实测｜429 来自雷池 SafeLine，无 Retry-After 且下发 sl-session", "连续 8 次请求全 429/737B；429 响应带 SameSite=None; Secure 的会话 cookie，客户端无法正确退避", "running", anchor="03-部署与安全.md"),
    card("EVD-502", "WO-D5", "D", "实测｜mem.mingzhang.cc 502，同机其余域名 200/429", "对外记忆入口不可用；本机记忆栈 healthy，入口侧问题", "running", anchor="03-部署与安全.md"),
    card("EVD-HSTS", "WO-D2", "D", "实测｜六域名无 HSTS/CSP/XFO/nosniff/Referrer-Policy", "协议协商只到 HTTP/1.1；HSTS 一旦上就 max-age 内不可降级", "running", anchor="03-部署与安全.md"),
    card("EVD-SEO", "WO-D4", "D", "实测｜robots/sitemap/llms.txt/security.txt 全 404", "404 还返回 43KB 级完整 HTML 壳，等于把入口问题放大", "running", anchor="01-前端三站.md"),
    card("EVD-SCAN", "WO-E1", "E", "实测｜search_docs 全表扫：seq_scan=1011 / 读 1.18 亿行", "文档检索没有可用索引，是共享 PG16 上最大的单项开销", "running", anchor="04-记忆系统与文档层.md"),
    card("EVD-PK", "WO-E4", "E", "实测｜60+ 张表无主键", "cms_book / cms_content / cms_relations / compare_* 等主数据没有更新锚点", "running", anchor="02-Go-API.md"),
    card("EVD-LOG", "WO-E5", "E", "实测｜sys_api_log 1,354,002 行 / 540MB 在主库", "日志没有保留策略，也没有独立归档位置", "running", anchor="02-Go-API.md"),
    card("EVD-TODO", "WO-E5", "E", "实测｜todo schema 1403.1MB / 405 表 = 库体积 54%", "占库一半以上，来源与归属未确认（是否外来同步落库）", "running", anchor="02-Go-API.md"),
    card("EVD-MONO", "WO-F2", "F", "实测｜app/service.py 183KB 单体且无回归测试", "检索/归属/审核/存储全挤一个文件，改哪都要通读一遍", "running", anchor="app/service.py"),
    card("EVD-DRIFT", "WO-F6", "F", "实测｜面板镜像漂移：跑 :1，compose 声明 20261127", "镜像不可追溯；同类的目录漂移见 WO-F6 前置确认", "running", anchor="docker/compose.yml:102"),
]

BOARD_CARDS = [
    card("BOARD-migration", "", "board", "看板｜建 mem.task_board + mem.task_event（含 rollback）",
         "migrations/2026-11-28-task-board.sql + 同名 -rollback.sql；批红见 cloud/owner/pending/20261128-4d93d0ea.md",
         "done", source="session", anchor="migrations/2026-11-28-task-board.sql"),
    card("BOARD-api", "", "board", "看板｜app/task_board.py + 挂到 mcp_server 同源路径",
         "GET /console/api/tasks 无鉴权（与现 7 页一致）；POST 新建与拖卡带 x-review-token + hmac.compare_digest；每次写落 mem.task_event",
         "done", source="session", anchor="app/task_board.py; app/mcp_server.py:338-343"),
    card("BOARD-panel", "", "board", "看板｜面板「任务看板」页（四栏 + 计划条 + 搜索 + 令牌注入）",
         "panel/src/pages/Tasks.jsx 新页 + api.js 四个函数与 localStorage 令牌头 + App.jsx 页签；深色 token 底 #0F1216 / 卡 #191F26 / 描边 #262D36",
         "done", source="session", anchor="panel/src/pages/Tasks.jsx; panel/src/api.js; panel/src/App.jsx"),
    card("BOARD-seed", "", "board", "看板｜灌 76 张最小点卡片（直写表，绕开 remember）",
         "25 张工单 × 先确认+再执行 = 50，加 5 项未闭合、4 条待审、10 条实测小点、7 张看板自身卡；card_key 唯一，重复跑不重复灌",
         "done", source="session", anchor="tools/seed_task_board.py"),
    card("BOARD-deploy", "", "board", "看板｜重建 app + panel 容器并实测 41013/#tasks 拖卡写回",
         "只重建 41012/41013 两个容器，数据卷 zhishu-mem-pgdata 不动；验收：四栏有卡、拖动能改栏、刷新后状态还在",
         "running", source="session", anchor="docker/compose.yml"),
    card("BOARD-writeback", "", "board", "看板｜上线结论写回记忆并同轮 review(pass) 自审转正",
         "kind=decision 带 source: 与文件行号；写回后 gate(fast) 自检能检出来才算落地",
         "running", source="session", anchor="cloud/owner/pending/20261128-4d93d0ea.md"),
    card("BOARD-cred", "", "board", "凭据收口｜宿主 settings.json 里的 apiKey / memReviewToken 移走，只留 .env 一份",
         "本轮核查时这两个值和生产 DSN 口令被明文打印进过聊天：值作废、不复用、不写进任何文件或 git；这里只登记位置+类型+已脱敏",
         "attention", "owner", "要动你家目录的配置文件（~/.dsh/zhishu-memory/settings.json），需你同意",
         source="session", anchor="~/.dsh/zhishu-memory/settings.json; docker/.env"),
]

ALL_CARDS = WO_CARDS + OPEN_CARDS + PEND_CARDS + EVIDENCE_CARDS + BOARD_CARDS


def resolve_dsn() -> str:
    """DSN 只从进程环境或仓库 .env 取；按 2026-11-26 的规矩一律 utf-8-sig 读。"""
    env = (os.getenv("MEM_DSN") or "").strip()
    if env:
        return env
    path = BASE / ".env"
    if not path.exists():
        print("宿主跑又没设 MEM_DSN：仓库 .env 不在，改在容器里跑 —— docker exec zhishu-mem-app python /app/tools/seed_task_board.py")
        raise SystemExit(2)
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == "MEM_DSN":
            return v.strip()
    print("仓库 .env 里没有 MEM_DSN；容器里跑：docker exec zhishu-mem-app python /app/tools/seed_task_board.py")
    raise SystemExit(2)


def dsn_label(dsn: str) -> str:
    m = re.match(r"postgresql://[^:]+:([^@]*)@([^:/]+):(\d+)/(.+)", dsn)
    if not m:
        return "(DSN 形态不认识)"
    pwd, host, port, db = m.groups()
    return f"host={host}:{port} db={db} password_len={len(pwd)}"


def table_exists(conn) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            "select exists (select 1 from information_schema.tables where table_schema='mem' and table_name='task_board')"
        )
        return bool(cur.fetchone()[0])


def stats(conn) -> dict[str, int]:
    out = {}
    with conn.cursor() as cur:
        cur.execute("select col, count(*) from mem.task_board group by col")
        for col, n in cur.fetchall():
            out[col] = int(n)
        cur.execute("select count(*) from mem.task_event")
        out["_events"] = int(cur.fetchone()[0])
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="灌任务看板种子卡片")
    ap.add_argument("--dry-run", action="store_true", help="只打印将要灌的卡片与统计，不写库")
    ap.add_argument("--stats", action="store_true", help="只打印当前表内统计")
    args = ap.parse_args()

    dsn = resolve_dsn()
    print(f"[seed] {dsn_label(dsn)}")

    by_col: dict[str, int] = {}
    for c in ALL_CARDS:
        by_col[c["col"]] = by_col.get(c["col"], 0) + 1
    print(f"[seed] 卡片定义 {len(ALL_CARDS)} 张 → " + " / ".join(f"{k}:{v}" for k, v in sorted(by_col.items())))

    with psycopg.connect(dsn, connect_timeout=5) as conn:
        if not table_exists(conn):
            print("[seed] mem.task_board 不存在。先执行迁移（要用户批红）：\n"
                  "  docker exec -i zhishu-mem-pg psql -U postgres -d mem -v ON_ERROR_STOP=1 -f - "
                  "< migrations/2026-11-28-task-board.sql")
            return 3
        if args.stats:
            print("[seed] 当前统计：" + " / ".join(f"{k}={v}" for k, v in sorted(stats(conn).items())))
            return 0
        if args.dry_run:
            for c in ALL_CARDS:
                print(f"  {c['col']:<9} {c['key']:<16} {c['title']}")
            print("[seed] --dry-run 未写库")
            return 0

        inserted = 0
        for c in ALL_CARDS:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    insert into mem.task_board
                      (user_id, card_key, kind, title, detail, batch, wo, source, anchor, col,
                       blocked_reason, owner, order_idx, done_at, created_by, updated_by)
                    values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                            case when %s = 'done' then now() else null end, 'seed', 'seed')
                    on conflict (user_id, card_key) do nothing
                    """,
                    ("owner", c["key"], c["kind"], c["title"], c["detail"], c["batch"], c["wo"],
                     c["source"], c["anchor"], c["col"], c["blocked"], c["owner"], 0, c["col"]),
                )
                inserted += cur.rowcount
        conn.commit()

        # 种子写入也要留痕：console 路径不写 auth-events.jsonl，看板的写全落 task_event。
        with conn.cursor() as cur:
            cur.execute(
                """
                insert into mem.task_event (user_id, card_id, card_key, action, to_col, actor, note, payload)
                select 'owner', id, card_key, 'create', col, 'seed', 'tools/seed_task_board.py 种子灌入',
                       jsonb_build_object('wo', wo, 'batch', batch)
                from mem.task_board
                where created_by = 'seed'
                  and not exists (
                    select 1 from mem.task_event e where e.card_id = mem.task_board.id and e.actor = 'seed'
                  )
                """,
            )
            events = cur.rowcount
        conn.commit()

        print(f"[seed] 新建 {inserted} 张（其余 card_key 已存在，状态不覆盖）；补留痕 {events} 行")
        print("[seed] 灌完统计：" + " / ".join(f"{k}={v}" for k, v in sorted(stats(conn).items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
