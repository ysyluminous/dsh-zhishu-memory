# 历史版本巡检候选清单 2026-12-07

> 工具 `python tools/version_triage.py` 生成。**只是候选清单**：登记接替要用户拍板，夜里不自动登记（2026-11-29 定，方案 `docs/ops/version-scheme-20261129.md`）。

## 版本层现状

- 接替登记 `mem.supersede`：12 行
- 版本流水 `mem.doc_version`：457 行
- 被接替隐藏的旧条：12 条
- 已设复审日：24 条，其中到期：9 条
- 同标题多篇的标题数：44 个

## A. 同标题多篇、没登记接替（22 个标题）

这些是同主题积压（已排除 `file.md#L117` 这种行锚点——它们是同篇文档的多处引用，不是一个主题的多版）。检索不会自动隐藏它们；要不要定「谁接替谁」，逐条拍。

- **memory**（16 篇，最新 2026-12-05T14:42）
  - `workbuddy/20260403165852/.workbuddy/memory/MEMORY.md`
  - `workbuddy/20260403165855/.workbuddy/memory/MEMORY.md`
  - `workbuddy/20260403170349/.workbuddy/memory/MEMORY.md`
  - `workbuddy/20260407141722/.workbuddy/memory/MEMORY.md`
  - `workbuddy/20260407141725/.workbuddy/memory/MEMORY.md`
  - `workbuddy/20260407141851/.workbuddy/memory/MEMORY.md`
- **2026-11-11**（6 篇，最新 2026-12-05T14:42）
  - `workbuddy/2026-11-11-00-05-53/.workbuddy/memory/2026-11-11.md`
  - `workbuddy/2026-11-11-00-24-30/.workbuddy/memory/2026-11-11.md`
  - `workbuddy/2026-11-11-00-47-00/.workbuddy/memory/2026-11-11.md`
  - `workbuddy/2026-11-11-01-46-29/.workbuddy/memory/2026-11-11.md`
  - `workbuddy/2026-11-11-11-16-53/.workbuddy/memory/2026-11-11.md`
  - `workbuddy/2026-11-11-16-42-54/.workbuddy/memory/2026-11-11.md`
- **2026-12-05 工作日志**（4 篇，最新 2026-12-05T14:42）
  - `workbuddy/2026-12-05-10-23-52/.workbuddy/memory/2026-12-05.md`
  - `workbuddy/2026-12-05-10-52-36/.workbuddy/memory/2026-12-05.md`
  - `workbuddy/2026-12-05-19-11-28/.workbuddy/memory/2026-12-05.md`
  - `workbuddy/2026-12-05-19-22-33/.workbuddy/memory/2026-12-05.md`
- **2026-12-02 工作日志**（3 篇，最新 2026-12-05T14:42）
  - `workbuddy/2026-12-02-14-20-58/.workbuddy/memory/2026-12-02.md`
  - `workbuddy/2026-12-02-15-12-24/.workbuddy/memory/2026-12-02.md`
  - `workbuddy/2026-12-02-21-46-19/.workbuddy/memory/2026-12-02.md`
- **2026-11-09**（3 篇，最新 2026-12-05T14:42）
  - `workbuddy/2026-11-09-01-00-00/.workbuddy/memory/2026-11-09.md`
  - `workbuddy/2026-11-09-10-02-34/.workbuddy/memory/2026-11-09.md`
  - `workbuddy/2026-11-09-14-22-52/.workbuddy/memory/2026-11-09.md`
- **2026-12-05**（3 篇，最新 2026-12-05T14:42）
  - `workbuddy/2026-12-05-10-42-55/.workbuddy/memory/2026-12-05.md`
  - `workbuddy/2026-12-05-15-32-27/.workbuddy/memory/2026-12-05.md`
  - `workbuddy/2026-12-05-21-15-04/.workbuddy/memory/2026-12-05.md`
- **2026-11-25**（3 篇，最新 2026-12-05T14:42）
  - `workbuddy/2026-11-09-04-26-12/.workbuddy/memory/2026-11-25.md`
  - `workbuddy/2026-11-12-08-59-26/.workbuddy/memory/2026-11-25.md`
  - `workbuddy/2026-11-15-23-00-07/.workbuddy/memory/2026-11-25.md`
- **合规快照 2026-11-17**（3 篇，最新 2026-11-17T08:24）
  - `cloud/owner/20261117-6a3b5dc2.md`
  - `cloud/owner/20261117-8a6f815d.md`
  - `cloud/owner/20261117-d5ff56a7.md`
- **script**（2 篇，最新 2026-12-05T14:42）
  - `workbuddy/2026-07-22-16-29-01/huashu-design/demos/md-html-narration/script.md`
  - `workbuddy/2026-07-22-16-29-01/huashu-design/demos/voiceover-demo/script.md`
- **2026-11-11 工作日志**（2 篇，最新 2026-12-05T14:42）
  - `workbuddy/2026-11-11-10-15-00/.workbuddy/memory/2026-11-11.md`
  - `workbuddy/2026-11-11-16-48-39/.workbuddy/memory/2026-11-11.md`
- **huashu design**（2 篇，最新 2026-12-05T14:42）
  - `workbuddy/2026-07-22-16-29-01/huashu-design/README.en.md`
  - `workbuddy/2026-07-22-16-29-01/huashu-design/README.md`
- **2026-12-03 工作日志**（2 篇，最新 2026-12-05T14:42）
  - `workbuddy/2026-12-03-08-43-46/.workbuddy/memory/2026-12-03.md`
  - `workbuddy/2026-12-03-15-07-11/.workbuddy/memory/2026-12-03.md`
- **自检 · x 发布文（数字出处对照 + 红线清单）**（2 篇，最新 2026-12-05T14:42）
  - `workbuddy/2026-12-05-10-52-36/x-launch-article-checklist.md`
  - `review/x-launch-article-checklist.md`
- **2026-11-23 工作日志**（2 篇，最新 2026-12-05T14:42）
  - `workbuddy/2026-11-22-22-08-11/.workbuddy/memory/2026-11-23.md`
  - `workbuddy/2026-11-23-21-57-42/.workbuddy/memory/2026-11-23.md`
- **搜索索引管理迁移 zhishu · 27 类型 pg16 对照表（t-20261205-777e74）**（2 篇，最新 2026-12-05T14:42）
  - `workbuddy/2026-12-05-10-23-52/search-index-pg16-mapping-20261205.md`
  - `spec/search-index-pg16-mapping-20261205.md`
- **搜索索引管理迁移 zhishu · 验证报告（t-20261205-777e74）**（2 篇，最新 2026-12-05T14:42）
  - `workbuddy/2026-12-05-10-23-52/search-admin-verify-20261205.md`
  - `review/search-admin-migration-20261205.md`
- **规则覆盖巡检 2026-12-05 (prod)**（2 篇，最新 2026-12-05T11:42）
  - `coverage/daily-20261205-03.md`
  - `coverage/daily-20261205-02.md`
- **数据飞轮趋势日志 2026-11-22**（2 篇，最新 2026-11-23T01:51）
  - `cloud/owner/20261122-15962515.md`
  - `cloud/owner/20261122-a86b2ce3.md`
- **前端 ui 回归诊断与渐进完善方案（zhishu 三站）**（2 篇，最新 2026-11-19T15:07）
  - `cloud/owner/20261119-5c3a1c61.md`
  - `cloud/owner/20261119-aa0635ff.md`
- **redline 每次踩坑必须沉淀 postmortem + redline/rule**（2 篇，最新 2026-11-19T09:55）
  - `cloud/owner/20261119-a030253e.md`
  - `cloud/owner/20261119-dd665e0e.md`
- **redline 改代码前先确认目标仓库/进程/端口/db**（2 篇，最新 2026-11-19T09:55）
  - `cloud/owner/20261119-91993bd7.md`
  - `cloud/owner/20261119-858c6696.md`
- **书页优点对表**（2 篇，最新 2026-11-18T00:22）
  - `cloud/owner/20261118-8c034a94.md`
  - `cloud/owner/20261118-d034bbc8.md`

## B. 正文像更正、没登记接替（40 条）

写回时没带 `supersedes`，旧口径还留在检索面。要接替就补登记，不接替就不用管。

- `cloud/owner/20261204-7250c054.md`｜event｜2026-12-03T19:16｜02:30 夜间摘要档：8 个降级 conversation 项全量重跑落库（extract 1132→1470，+338）；「mausbot 正文源未打通」前提被推翻
  - 【02:30 档】2026-12-04 夜间 mem 摘要值守（automation HJW1IGHB3XBg_1x9osGH8，session 4e1f86e0，第 4 实例）。一、增量：上档 next_action #4 列为阻塞的「8 个降级 conversation 项（7×mausbot + 1×qoder）
- `cloud/owner/20261204-d75a1f69.md`｜event｜2026-12-03T17:45｜01:30 夜间摘要档：c2ec 全量重跑落库复验（extract 7→73）；新发现 DSN 漂移已实际打断线上 MCP search（公共区 connection refused）；更正上档 cms.search_docs 计数
  - 【01:30 档】2026-12-04 01:30 夜间 mem 摘要值守（automation HJW1IGHB3XBg_1x9osGH8，session 392765e1，与 00:17 档 5368ee68 / 00:30 档 042778d2 并发）。  一、c2ec7665bd184328b791 全量正文重
- `cloud/owner/pending/20261202-deefac25.md`｜note｜2026-12-02T09:41｜方案｜MCP 工具面扩面：任务/请示/作废/归档增删查改
  - 出处：idea#ec7465b0007d4d75a1f1（2026-12-02 实测：注册/请示/归档都要 docker+python 绕路）。  本次扩面新增：collab_task_register、ask_register/list/detail/answer、content_void/recover、archi
- `cloud/owner/pending/20261202-8605f655.md`｜decision｜2026-12-02T07:18｜t-20261202-3905a3 独立验收 pass(conditional)：workbuddy 补第二方签字，不推翻 done
  - 【独立验收完成】t-20261202-3905a3（岗位模型+一岗一主互斥，P0）由 workbuddy 做独立验收（执行方 catpaw，ai_id 不同，符合 9796ccfe），结论 pass(conditional)。三条 acceptance 逐条复现：A1 插第二条 exclusive arbiter 报 
- `cloud/owner/20261202-7bb8bdb3.md`｜decision｜2026-12-02T02:50｜2026-12-02 MCP 扩面落地（账号主授权，推翻旧边界「创建/删除不上 MCP」）：归档四件套 archive_move(dry_run 默认 True)/archive_rollback(前置 omni_id 冲突检查)/arch
  - 2026-12-02 MCP 扩面落地（账号主授权，推翻旧边界「创建/删除不上 MCP」）：归档四件套 archive_move(dry_run 默认 True)/archive_rollback(前置 omni_id 冲突检查)/archive_status/archive_log + 作废两件套 content_v
- `cloud/owner/20261202-22c1287f.md`｜decision｜2026-12-02T02:50｜MCP 工具面扩面授权：任务/请示/作废/归档 增删查改可用
  - 【决策】账号主 2026-12-02 授权 MCP 工具面扩面：创建/软删除(作废)/冷热归档 上 MCP（推翻 docs/MCP-TOOL-AUDIT.md 2026-11-19「创建不上 MCP」旧边界）。要求：复用 service 层函数不新造状态机；新工具必须同步 help/capabilities 与审计文档
- `cloud/owner/pending/20261201-f6e5d0df.md`｜decision｜2026-12-01T08:13｜【总监·拆解 2026-12-01】X 探针「三库自动对齐」作废，本轮不建执行任务：已经没有第二个库可对齐。依据（16:05-16:10 逐条实测）：①架构已由账号主 2026-11-26 定档「只保留本地 Python 服务 + Dock
  - 【总监·拆解 2026-12-01】X 探针「三库自动对齐」作废，本轮不建执行任务：已经没有第二个库可对齐。依据（16:05-16:10 逐条实测）：①架构已由账号主 2026-11-26 定档「只保留本地 Python 服务 + Docker PG16 一条路」，云端档/浏览器 chrome.storage 档下线（
- `cloud/owner/20261201-18041071.md`｜rule｜2026-12-01T07:33｜本地模型红线改为：64K 双槽（q4_0）——单实例单槽作废
  - 账号主拍板（ask-7c1993442d，选 A，批注：无）：Strata 本地红线由「单实例单槽（server.parallel=1）」改为「64K 双槽（q4_0）」，即本地量化档改为 64K 上下文 + parallel=2，量化 q4_0。 含义与配套：同一份模型权重开两条推理槽（两条独立 KV 上下文），允许
- `cloud/owner/20261201-c8d11477.md`｜event｜2026-12-01T04:49｜12-01 更正：定锚已由审计副总 09:23 补齐（7.5%/1578.7ms），当日不记缺数
  - [复盘手] 2026-12-01 · 更正（针对我 09:36 那条日记里的「定锚缺数」）： 今日定锚已由审计副总 09:23 补齐，数据有效：空召回 7.5%、P95 1578.7ms、唯一文档 66、top3 20.2%、稳定性 15/15。我 09:07:43 那次失败（RemoteDisconnected，断在
- `cloud/owner/pending/20261201-4ca53e1f.md`｜artifact｜2026-12-01T04:41｜数据飞轮台账摘要 2026-12-01 收盘更正（审计副总）
  - # 数据飞轮台账摘要 2026-12-01 收盘更正（审计副总）  取代同日 09:36 那条（cloud/owner/pending/20261201-25e076a9.md）里已过期的数。  ## 一、飞轮（今日趋势行 = 翻后复测） | 口径 | 空召回 | avg | P95 | 唯一src | top3(sr
- `cloud/owner/pending/20261201-8baf3e80.md`｜decision｜2026-12-01T04:40｜drift 带方向、冻结改为合规解除、D 盘改区间口径
  - [技术副总] 2026-12-01 · 三条口径改准：①drift 带方向——check_code_drift.py 加 classify(container/git/worktree 三方归一 sha)，direction 取值 git_ahead（容器落后待部署）/worktree_ahead（工作树改了未提交）/
- `cloud/owner/20261201-4a4c2908.md`｜decision｜2026-12-01T04:21｜Pi 压缩阈值改为 12000/8000；Strata 64K 双槽已派工待夜间执行（ask-33 待拍板）
  - 2026-12-01 opencode 会话 ses_dd088ee6fffefY417CVpDlpzPV 落地：  1) Pi 压缩参数已改：C:\Users\asywr\.pi\agent\settings.json 的 compaction.reserveTokens 26214→12000、keepRecent
- `cloud/owner/pending/20261201-7a3ef86e.md`｜decision｜2026-12-01T04:15｜dev 容器开鉴权、撤回冻结改三件可做的事、六笔全在版（含剥离意外上线）
  - [技术副总] 2026-12-01 · 三件：①dev 容器 41097 已开鉴权（MEM_REQUIRE_KEY=1，key 名 dev/41097，文件 tmp/dev-41097.key 不入 git；实测不带 key 401、带 x-api-key 200）——因为 dev 连生产 mem 库，require_
- `cloud/owner/20261201-7fd73dac.md`｜postmortem｜2026-12-01T00:48｜12-01 夜报更正：ZhishuMemoryMaint 已禁用且两个维护任务巡检中途不可见，正规通路在 NAS 宿主机
  - 【12-01 夜间巡检·计划任务复核更正】更正上一条里「计划任务登记在任务计划程序」的口径：08:19 读到 ZhishuMemoryMaint（TaskPath \，Enabled=False，LastRun 11-29 23:55，Result 0）与 ZhishuMemoryBackup（Enabled=True
- `cloud/owner/pending/20261201-12bbcb4a.md`｜decision｜2026-11-30T16:15｜上下文菜单落地：缓存真源更正为97.97%已开、Ctx加健康报告页签、关键词相关度脚本
  - 2026-12-01 00:10 账号主拍板三项（打开缓存采集/菜单做B/相关度用B关键词命中），全部落地。**重大更正**：上一轮我断言『缓存根本没采集』是错的——只看 mem.ctx_trace（编排留痕表，无缓存字段）就下结论；真实缓存在 mem.token_daily，43天/9709次调用/缓存读取33.7亿
- `cloud/owner/20261130-2efdf1c0.md`｜decision｜2026-11-30T13:35｜看板状态切换口径更正：从二元改为六列真实业务状态 tab
  - 更正 21:16 那条「每列打开/已关闭切换」（cloud/owner/20261130-378ff797.md / git e8e123e）：二元切换是理解窄了，账号主 21:28 明确要按卡片真实业务状态分 tab、六列一次做全。现行口径见 cloud/owner/20261130-e63eaf45.md / gi
- `cloud/owner/20261130-25707698.md`｜decision｜2026-11-30T13:33｜根因更正：引擎已是单槽，128k 落盘是 KV 4.1GiB 超预算 2.7GiB；推荐 --kv q4_0 减半
  - 【更正上一条】上一条把落 SSD 归因于「槽数×128k」，实测不成立：AppData/Local/Strata/install/strata-swift-iq3_xxs.log（16647 行）中「parallel requests: N asked, the engine runs N」出现 0 次（该行仅在槽数>
- `cloud/owner/20261130-7d03e7ce.md`｜decision｜2026-11-30T12:34｜Pi/Strata 128k 上下文与压缩参数（更正版：Strata 自己压 max_tokens，不裁提示词）
  - 更正并定稿（取代 20261130-56f1ea4e，旧条「靠 llama.cpp 裁掉系统提示词兜底」是错的）。 【生效值】Strata 引擎：C:/Users/asywr/AppData/Local/Strata/launch/iq3_xxs-128k.json → --max-context 131072, --
- `inbox/2026-11.opencode.md#20261112-e03`｜event｜2026-11-30T01:03｜wssb 导出与旧版对齐：前端导出固定默认文件名 税单明细.xlsx，下载延后释放 blob；Go 导出改为与旧 Java 一致的明细/汇总 sheet、表头、文件名清洗、空明细 400、明细 sheet 激活；补齐旧版模型下拉（新增 GE
  - wssb 导出与旧版对齐：前端导出固定默认文件名 税单明细.xlsx，下载延后释放 blob；Go 导出改为与旧 Java 一致的明细/汇总 sheet、表头、文件名清洗、空明细 400、明细 sheet 激活；补齐旧版模型下拉（新增 GET /api/admin/wssb/models）；补齐 PDF 提示词中管理编
- `inbox/2026-11.opencode.md#20261112-e04`｜event｜2026-11-30T01:03｜CMS 迁移新增面试题库：/cms/interview 改为 880 道 INTERVIEW 题列表，支持关键词/难度/题型筛选与滚动加载；/cms/interview/[id] 展示题目、参考答案、关键点、解题思路、考察目的、核心原理、示
  - CMS 迁移新增面试题库：/cms/interview 改为 880 道 INTERVIEW 题列表，支持关键词/难度/题型筛选与滚动加载；/cms/interview/[id] 展示题目、参考答案、关键点、解题思路、考察目的、核心原理、示例代码，难度/题型/频率中文化。Go 新增 GET /api/v1/cms/in
- `inbox/2026-11.opencode.md#20261127-e08`｜event｜2026-11-30T01:03｜2026-11-27 智枢：CMS 详情页 SEO 改为接口字段（文章/模块/链接/资源，sys_module 文案清理，Article JSON-LD）；buildd 部署改为先传镜像后 compose up，实测 79 次探活仅 1 次
  - 2026-11-27 智枢：CMS 详情页 SEO 改为接口字段（文章/模块/链接/资源，sys_module 文案清理，Article JSON-LD）；buildd 部署改为先传镜像后 compose up，实测 79 次探活仅 1 次 502（约 1-3 秒，原来约 60 秒）。
- `cloud/owner/20261129-f13abc7b.md`｜decision｜2026-11-29T15:28｜撤回一条 rule 要三层闭合：摘注入层 + 版本链 supersede + 内容降级留痕（本轮补上第三层）
  - 2026-11-29 复盘实测：夜间越权写的那条 rule（cloud/owner/20261129-fd5a470f.md「测试不得写生产语料 WO-F8」）撤得不干净。  实测三层状态： - 注入层：已摘。rule_list(include_all=true) 共 264 条（active 200），逐条 grep
- `presets/flow/docs/pg-native-memory.md`｜preset｜2026-11-29T05:53｜PG 原生记忆：跨机器不再依赖 git
  - # PG 原生记忆：跨机器不再依赖 git  > 2026-11-13 · 内核方法文档 > 结论：跨机器以 PG16 `mem` 为共享层，Markdown 保留为本地日志与导出，不再作为跨机同步的唯一通道。  ## 1. 为什么改  git 适合版本化，不适合当跨机实时共享：  - 两台机器要同时写，会冲突、要合并
- `cloud/owner/20261129-b54523fe.md`｜postmortem｜2026-11-28T16:35｜本夜我自己踩的两个坑 + 两条要撤回的数字（晨间复看用）
  - 本夜我自己踩的两个坑 + 两条要撤回的数字（晨间复看用）  坑一 编造 doc_id：我用 cloud/owner/20261129-4b51e9c9.md 去调 rule_set，这个 id 是我自己拼出来的，库里不存在。服务返回 {ok:false, error:找不到这条记忆}，没写进任何数据。正确做法：doc_
- `cloud/owner/20261128-8e5d0563.md`｜rule｜2026-11-28T01:30｜空召回必须做复现才进结论；未登记重启改为自动检测
  - [老大] 2026-11-28 · 定：空召回是单次取样、受索引/预热时序影响，不可直接当退化证据。口径改为每条空召回必须做复现（跑完自动抽≤5条、隔60s重试），产物出「首采/复现」两栏；复现率低于一半则该日空召回只记「未证实」，不进趋势、不立 P1。同时每轮采集必须带索引状态快照（/stats docs 数、upt
- `cloud/owner/20261127-05326d06.md`｜decision｜2026-11-27T08:27｜分段块类型改为一级/二级/三级标题+正文，标题剥 HTML，正文用 AiEditor（2026-11-27）
  - 2026-11-27 晚（第四批）：分段块类型与标题清洗定稿。  账号主：块类型应该是一级标题、二级标题、三级标题、正文；标题要去掉 HTML（<span style="font-size:24px"><strong>主要功能</strong></span> → 主要功能）；正文用之前的 AI 富文本组件。  落地： 
- `cloud/owner/20261127-3322d1b9.md`｜rule｜2026-11-27T07:20｜一个身份只留一列码：复用 mz_user.code，不再建 invite_code
  - 【一个身份不要两列码（2026-11-27 邀请码事故）】 1) 同一个用户已经有 app.mz_user.code（唯一索引、注册即生成），就不要再造 invite_code；两列并存必然看混（管理员 code=1930 / invite_code=0197）。 2) 新增“别名/邀请码/短码”前先问：现有唯一列能不
- `cloud/owner/20261127-f0fe1243.md`｜decision｜2026-11-27T04:48｜链接权限继承改为查询时判定：资源门禁 ∩ 链接可见性，地址走 /open 解锁（2026-11-27）
  - 2026-11-27 链接权限继承：改为查询时判定，不复制 sys_visibility 行、不回填。  问题：资源 2494 是「内容 FULL、下载需年费会员」（accessLevel=FULL, canDownload=false, downloadRequiredTier=annualVip），资源详情接口已清
- `cloud/owner/rejected/20261127-ddeff221.md`｜decision｜2026-11-27T04:47｜链接权限继承改为查询时判定：资源门禁 ∩ 链接可见性，地址/提取码走 /open 解锁（2026-11-27）
  - 2026-11-27 链接权限继承：改为查询时判定，不复制 sys_visibility 行、不回填。  问题：资源 2494 是「内容 FULL、下载需年费会员」（EvaluateResourceAccess: accessLevel=FULL, canDownload=false, downloadRequired
- `cloud/owner/20261127-2f6d4c63.md`｜rule｜2026-11-27T02:09｜更正：提示词主键就是文本 id，不再保留 legacy_id 列
  - 【更正】2026-11-27 起 cms.prompt 不再有 legacy_id / bigint 双 id：主键就是文本 id（4 位 base36 或历史 slug），/ai/prompt/<id>、API /ai/prompts/{id} 与主键三者同值。本条只推翻「对外 id 用 legacy_id」这一句；
- `cloud/owner/20261126-9bb94516.md`｜event｜2026-11-26T13:41｜作废：41012 暴露 87 秒口径（以 19h33m44s 更正为准）
  - 本条只作废旧口径：cloud/owner/20261126-193f9ae5.md 的「41012 暴露窗口 87 秒」已被复核推翻。正确值：19h33m44s（70424s），主段 2026-11-25T13:29:56（lifecycle pid 36484）→ 2026-11-26T09:03:40（.env m
- `cloud/owner/20261125-35ed426a.md`｜decision｜2026-11-26T11:29｜对比表格移动端改为字段矩阵：2 列各半、3 列三等分，去掉卡片留白
  - 2026-11-25 对比表格显示重构（本地，未上线）：移动端从『一个对象一张卡』改为字段矩阵——表头 N 个对象列（2 个各 50%、3 个三等分、4 个四等分），每个维度一行：整行浅灰居中维度名，下面 N 列并排显示值；不再横向滚动，也不再有大卡片留白；容器 -mx-4 全宽。桌面端保持矩阵，收紧行高/表头浅灰/首
- `cloud/owner/20261126-61983363.md`｜decision｜2026-11-26T11:03｜x-observe-probe 交付形态改为一个 compose 栈（app+MCP+PG16），并已删除老 Python/宿主代码
  - 【追加决策·2026-11-26】账号主要求：把 Python 接口 + MCP + PG16 放进一个 Docker 交付，一条命令拉起，别的用户只装 Docker。落地（D:\code\yunxiao\x-observe-probe）：  1) 新增 local/Dockerfile（python:3.13-sli
- `cloud/owner/20261126-fe92be9d.md`｜artifact｜2026-11-26T11:03｜41012 鉴权恢复状态底稿 v2（2026-11-26：每日 no_key 口径 + 版锁作废链 + 桥半成品）
  - 41012 鉴权恢复状态底稿 v2（2026-11-26） 来源：会话 part5/part6；app/service.py auth_counts 段；dsh-plugin/index.js:182；logs/auth-events.jsonl；logs/lifecycle-41012.jsonl；logs/watc
- `cloud/owner/20261125-27e3074e.md`｜decision｜2026-11-26T11:02｜压缩参数最终口径 0.3/0.12（0.2/0.16 已被 16:55 复盘推翻）
  - 【压缩参数最终口径】2026-11-25 两次调整后的生效值：cordis.patch.yml:158-159 = thresholdRatio 0.3 / retainRatio 0.12（余量 18%，1M 窗口约 18 万 token）。  - 上午先按方案 A 改成 0.2/0.16（cloud/owner/2
- `cloud/owner/20261125-b6db437c.md`｜decision｜2026-11-26T11:02｜对比选择改为独立 SEO 对比页 + 右侧悬浮开始对比按钮，移除模态框
  - 2026-11-25 对比交互改为独立 SEO 页面：品类页勾选产品后，右侧出现悬浮「开始对比」FAB（桌面 right-6 top-1/2，移动 bottom-24；icon=ArrowLeftRight + 已选数量），点击跳 /cms/compare/[id]/vs?ids=a,b（不再开模态框）。新增 serv
- `cloud/owner/20261125-f82ddc07.md`｜decision｜2026-11-26T11:02｜【更正】zhishu 思路台文件已随 09cedc1 baseline 入库（非“未提交”），后续 1f34b37 又统一了请求出口
  - 【对上一条交付记录（pending/20261125-fba3f2e7）的更正：文件已入库，不是“未提交”】  上文说「未 commit / 不 push / 不部署」，那是交付当时的真实状态；但 2026-11-25 本次汇总时重新核对 git，事实已经变了：  1) 思路台文件已全部入库：commit 09cedc
- `cloud/owner/20261126-68b293c9.md`｜event｜2026-11-26T01:30｜更正：.secrets\keys 是目录不存在，不是空目录
  - 【事实更正】翻开关前置那条里的「`.secrets\keys` 目录为空」**说法不准**：实测 `D:\code\dsh-zhishu-memory\.secrets\keys` 的 `Test-Path = False`——**目录根本不存在**，不是空目录。`.secrets\` 本身存在，里面只有三把 `mem
- `cloud/owner/20261126-917efa69.md`｜event｜2026-11-26T01:11｜【更正条】41012 暴露窗口 19h33m（非 87s）+ 根因是 .env 的 HOST
  - 【更正条】41012 暴露窗口不是 87 秒，是 **19h33m44s**（70424s），87 秒只是尾段。被更正的是 `cloud/owner/20261126-193f9ae5.md`（原文只记 87 秒）。  ① **主段** `2026-11-25T13:29:56 → 2026-11-26T09:03:4
- `cloud/owner/20261126-2ebbe8df.md`｜event｜2026-11-26T01:00｜【更正条】进料队列 T0=11-13，11-26 为第 14 天
  - 【更正条】进料队列零消化的 T0 = **2026-11-13**，据此计数：2026-11-26 = **第 14 天**，2026-11-25 = 第 13 天，2026-11-21 = 第 9 天。  被更正的是我今天两条产出里「自 11-14 起连续第 13 天」这个表述（起点错、天数少一天）： - `clou

## C. 复审到期（9 条）

`remember` 时传过 `review_on` 的条目，到期进这份清单。

- `cloud/owner/pending/20261204-d396d4ba.md`｜复审日 2026-03-01｜存量项重跑标准固化：rerun_guarded 脚本（G1/G2/G3 + 备份 + 独立 commit）
- `cloud/owner/pending/20261201-87ac9d47.md`｜复审日 2026-03-01｜报告类产出落点定为铁律：报告进文档区按类别分，只有按天画图算数的指标才建表（ask-3e452b42ae 拍 A）
- `cloud/owner/20261205-3ae43da5.md`｜复审日 2026-03-05｜删除/移动本地源前必须校验「本地字节 sha256+size == 库内 hash」，并做还原兑底扫描
- `cloud/owner/20261203-6d06f58e.md`｜复审日 2026-12-04｜04:00 夜间摘要档：ZHISHU 仍 recovery，pending=0 且输入面无新增（未硬跑）
- `cloud/owner/20261203-1ccf082e.md`｜复审日 2026-12-04｜03:30 夜间摘要档：ZHISHU 仍 recovery，pending=0 无可消费（未硬跑）
- `cloud/owner/20261203-9df81f9b.md`｜复审日 2026-12-04｜03:00 夜间摘要档：ZHISHU 仍 recovery mode，无 pending 可消费（未硬跑）
- `cloud/owner/pending/20261203-15ff8ea3.md`｜复审日 2026-12-04｜automation HJW1IGHB3XBg_1x9osGH8 疑似重复触发：02:00 与 02:30 双实例、memory.md 互相覆盖
- `cloud/owner/pending/20261203-7d211085.md`｜复审日 2026-12-04｜mem 摘要夜班：cms_book_chapters 模板缺口已补，队列清零（附 CMS PG recovery 阻塞）
- `cloud/owner/20261203-0e540626.md`｜复审日 2026-12-04｜cms 内容库 82.157.203.250:15432 故障致 3 条章节摘要降级（2026-12-03 夜）

