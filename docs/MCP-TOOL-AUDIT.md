# zhishu-memory MCP 工具审计（2026-11-19）

目标：把「记忆/检索」和「zhishu 业务/采集管线」分开，避免 AI 面对 50 个工具选错。
证据：`dsh-plugin` 代码只直接用到 `search` / `conv_get` / `gate` / `remember` / `core` / `observation` / `doc_history`；`logs/mcp-audit.jsonl` 目前只有本地探针，没有生产调用统计。以下按「用途 + 证据 + 处理」分类。

## 保留（核心检索）

| 工具 | 理由 |
|---|---|
| `search` | 全局检索；`scope=public` 同时覆盖文章/资源，保留 |
| `conv_list` / `conv_search` / `conv_get` | 会话发现、定位、读原文；三者边界清晰 |
| `doc_get` | search 只回 snippet，读全文必需 |
| `gate` | 回答前强制召回；规则/红线注入入口 |
| `help` / `capabilities` | 首次选型，防工具误用 |
| `stats` / `whoami` | 身份和库存自检 |

## 保留（治理/沉淀）

| 工具 | 理由 |
|---|---|
| `remember` | 写入入口；`kind=rule/redline/postmortem` 已支持 |
| `review` | AI 自审 pending |
| `rule_set` / `rule_list` | 规则提权/查看；gate 注入 |
| `pending` / `doc_history` / `history_verify` | 积压、变更链、哈希校验 |
| `feedback` | 记忆质量反馈 |
| `core` / `observation` | 旧常驻/观测机制；`dsh-plugin` 仍用 `core`，暂留 |

## 保留（zhishu 业务/文章资源）

| 工具 | 理由 |
|---|---|
| `search(scope=public)` | 搜索 CMS/X/文章，明确有用 |
| `related` | 资源/文章关联图谱 |
| `me_entitlements` / `check_access` / `consume` | 公开内容的权限/配额；如果公开内容有付费墙，必需 |

## 保留但非核心（个人效率）

`idea_*`（7）/ `todo_*`（3）/ `ledger_*`（3）/ `growth_*`（5）：是个人工作流，不是检索底座；目前没有 MCP 调用证据，但也不占检索路径。**先留**，下一轮用审计日志确认 7 天内 0 调用再考虑移到 REST/工作台。

## 保留（多 AI 协作任务，2026-12-01 补）

| 工具 | 理由 |
|---|---|
| `collab_task_list` | 接单 AI 开工前拉任务列表（只读，state/limit 过滤）；复用 collab.py task_list，不新造状态机 |
| `collab_task_claim` | 认领任务（写）：开工第一件事；ai_id 自报，与 REST claim 同字段；不暴露创建/删除 |
| `collab_task_heartbeat` | 续心跳（写）：防超时改派；note 进事件流；失败上报走 finish 不走这里 |
| `collab_task_finish` | 收口（写）：ok=true 置 done 留 anchor；ok=false 按 attempt 改派/升级转人工 |

归属：协作指挥台（`/console/api/collab/*`）的 MCP 镜像面，只覆盖 list/claim/heartbeat/finish 四件套；创建/删除/派单/sweep 仍走 console API，不上 MCP 工具面。鉴权：user_id 走 API key（与 search/remember 同源），ai_id 调用方自报。help topic=`collab` 可按组查这四个。

## 扩面·归档与作废（2026-12-02 用户授权，推翻旧边界）

旧边界「创建/删除不上 MCP」部分作废，理由：这些操作此前只能 docker exec + python
曲线完成（实测低效），用户 2026-12-02 明确授权扩面。本次上 MCP 的工具：

| 工具 | 复用 | 边界 |
|---|---|---|
| `archive_move(before_days, batch, dry_run)` | `tools/archive_conv_message.py`（原子 CTE 分批搬迁+对账+hash 抽样） | dry_run 默认 True 只报数；幂等；恒等式不成立即停 |
| `archive_rollback(days)` | 反向 CTE（原子） | 前置 omni_id 冲突检查，防热表主键撞；审计落 move-log |
| `archive_status()` | 直查热/冷/视图计数 | 只读 |
| `archive_log(limit)` | 读 `data/audit/move-log.jsonl` | 只读 |
| `content_void(target, reason, hard)` | `service.doc_get` + `supersede.add` + `task_board.audit` + `mem.tombstone` 思路 | 软作废默认（检索面隐藏、原文按 id 可取）；hard=true 才物理 DELETE，且 reason 必须含「确认物理删除」防误调 |
| `content_recover(target)` | `supersede.revive`（append-only 恢复登记） | 物理删的恢复不了 |

配套改动：`app/supersede.py` 加 `revive()`（同名 id 最新记录为 revive 即恢复可见，append-only）；
`help(topic='archive')` 可查全部六个；`capabilities()` 自动包含。

第二卡（同批）：`collab_task_register`（复用 `collab.task_create`，只登记不派单）+
`ask_register/ask_list/ask_detail`（复用 `asks.create_ask` 与台账查询，options 传 JSON 字符串）。
help topic=`collab`/`ask` 可查。

仍不上 MCP（边界保留）：派单 dispatch、sweep 超时清扫、批量改写、物理删除（hard 需
服务端二次确认语义）、任务删除、lifecycle purge。写工具全部走 `@mcp.tool`，
审计由 `McpAuditMiddleware` 自动留痕（actor/参数/结果）。

## 已从 MCP 下架（2026-11-19）

`queue_add` / `queue_list` / `queue_update` / `queue_stats` / `prompt_list` / `prompt_get` / `prompt_upsert`：

- 它们是采集/抽取管线的管理操作，不是 AI 检索；混在 MCP 里会让模型误选。
- **只移除 MCP 暴露**；`service.py` 函数和 REST/工作台接口保留，随时可恢复。
- 结果：MCP 工具 50 → 43。

## 重叠但暂不合并

- `conv_search` vs `conv_get(keyword=...)`：前者跨会话定位 + context + 语义排序；后者单会话分页/读全文。`help` 已写边界。
- `core` vs `rule_set`：`core` 是旧「常驻文档」机制（最多 20、需 `MEM_CORE=on`）；规则层是新的高权重机制。保留 `core` 兼容 `dsh-plugin`，新代码统一走规则层。

## 下一步

1. 用 `logs/mcp-audit.jsonl` 统计 7 天工具调用；0 调用的个人效率工具再评估下架。
2. 任何下架只动 `@mcp.tool` 暴露，不动 service/REST，避免数据/流程断链。
3. 新增工具必须写进 `help`/`capabilities`，否则不算完成。

## 扩面·任务卡模板 v1 与关联写侧（2026-12-02 t-20261202-34da4e）

> 推翻旧 REDLINE『MCP 工具面只放检索/写入/治理』(`cloud/owner/20261119-ed5952bb.md`)。
> 用户 2026-12-02 授权：创建/软删/归档/**关联**上 MCP。该旧红线已 supersede，
> 本段为现行口径；`capabilities()` 与 `help(topic=write|collab)` 已同步。

| 工具 | 类型 | 说明 |
|---|---|---|
| `rel_link(relation, src, dst, weight=1)` | 写 | 建实体关系边；relation 限 derives/plan/splits-to/governed-by；node_id 必须带 type: 前缀；重复建边只更新不新增 |
| `rel_unlink(src, dst, relation="")` | 写 | 删边；relation 留空=删这对节点间所有 relation |
| `rel_list(node_id="", relation="", limit=50)` | 只读 | 按 node（任一端）或 relation 列边 |
| `mem_doc_list(kind="", path_prefix="", limit=50)` | 只读 | 按 kind / path 前缀确定性列举（补 search 之外的全量清单） |
| `search(..., kind="")` | 只读 | 扩展：可选 doc.kind 过滤，只在 personal 侧生效；空=不过滤（向后兼容） |
| `task_deps(task_id)` | 只读 | 依赖前置/后续 + 状态（t-20261202-b2f346） |

任务卡模板 v1：`collab_task_register(brief_json=...)` 显式传 brief 时校验必填
（task_id/type/priority/references/handoff_brief/acceptance），缺项拒并返回 missing；
`collab_task_list` 返回固定字段集（不裸倒 brief_jsonb）；模板全文入库
`projects/task-card-template-v1.md`，规则见 `cloud/owner/20261202-9de436bf.md`，
交付写回规范见 `cloud/owner/20261202-43feaef7.md`。

仍不上 MCP：dispatch / sweep / 批量改写 / 物理删除 / 任务删除 / lifecycle purge。
