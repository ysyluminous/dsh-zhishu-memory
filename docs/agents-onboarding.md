# AI 智能体接入 zhishu-memory 指南（一页通）

> 目标读者：任何想连本记忆服务的 AI 智能体（妙手AI、DSH、OpenCode、Pi、Claude Code、Codex、Cursor、任意 MCP 客户端）。
> 读完这一页就能连上；细节和排错见文末链接，不重复抄。

## 0. 三十秒总览

| 项 | 值 |
|---|---|
| MCP 端点 | `POST http://127.0.0.1:41012/mcp`（Streamable HTTP，**不需要 stdio 桥**） |
| key 现状 | `MEM_REQUIRE_KEY=0`：不带 key 也能用（落到默认用户 `owner`）；**建议带 key**，控制台才能分清是哪个智能体在调 |
| 发 key（权威） | **页面生成（2026-12-01 起首选）**：打开 `http://127.0.0.1:41013/#mcp` →「API Key 管理」→ 填名称+备注 → 生成；明文入库可随时点 👁 查看。CLI 应急备用：`python tools/issue_key.py --name <智能体名/日期> --out .secrets/keys/<名字>.key`（值只落盘不回显；`make_key.py` 会把明文打到屏幕，11-26 泄过一次，别再用） |
| key 规则 | 存 `mem.api_key`（库里只有 sha256）；客户端放请求头 `x-api-key` |
| 验证 | 控制台 `http://127.0.0.1:41012/console#mcp`：谁连了、调了什么、成没成 |
| 使用约定 | 开工先调 `gate(用户原话)`；收工 `remember` 写回（这是全部连入智能体的强制铁律，gate 会自动注入） |

发 key 示例（给妙手AI 发一把）：

```bash
cd D:\code\dsh-zhishu-memory
python tools/issue_key.py --name miaoshou/20261201 --out .secrets\keys\miaoshou.key
# 输出只有 name / sha8 指纹 / 落盘路径，明文在 .secrets\keys\miaoshou.key 里，自己拿去配
```

---

## 1. 妙手AI（以及一切装在 WorkBuddy 里的智能体）—— 零配置

**结论：什么都不用配，直接用。**

WorkBuddy 的 `~/.workbuddy/mcp.json` 里已经有 `zhishu-memory`（streamableHttp + x-api-key），装在
WorkBuddy 里的智能体（妙手、专家包等）**自动继承同一套 MCP 工具**：`gate / search / remember /
stats / whoami` 全都在。

给它下的第一条指令应该是（把它当"会守规矩的员工"用）：

> 每个任务开工先调用 `gate` 工具（query 传我的原话），收工用 `remember` 写回结论。

要分清"是妙手在调还是我在调"（推荐）：给它发一把独立 key，加到它自己的工具配置头里：

```json
{ "headers": { "x-api-key": "zm_..." } }
```

验证：让妙手调一次 `whoami()`，返回 `ok` 即通；控制台 `#mcp` 页能看到它的 client 名和调用记录。

## 2. DSH —— 工作台插件（dsh-plugin/）

DSH 用户装 `dsh-plugin/`（含记忆桥、预算自检、红线守卫、右下角胶囊四件套）：

- 所有配置在 DSH **工作台 → 配置**（落到 `~/.dsh/zhishu-memory/settings.json`），改完下一轮生效，不用重启；
- 不配置就不读不写；`baseUrl/serviceUrl` 默认全 `127.0.0.1`；
- 工作台的「MCP 服务」页可以直接**创建/撤销 key**、看最近 24 小时谁在调。

细节见 `dsh-plugin/README.md`。

## 3. OpenCode —— 门控插件（plugin/opencode/）

`~/.config/opencode/opencode.jsonc` 一行接入：

```jsonc
"plugins": ["D:/code/dsh-zhishu-memory/plugin/opencode"]
```

插件做三件事：用户消息进模型前调 `POST :41012/gate` 注入上下文；轮次结束检查有没有 `remember`，
没有就提醒补写；密钥从宿主配置或环境变量读，不写死在插件里。

## 4. Pi —— 扩展（plugin/pi/）

两条命令装好（写挂载壳到 `~/.pi/agent/extensions/zhishu-memory-gate/`）：

```bat
node D:\code\dsh-zhishu-memory\plugin\pi\install.mjs
node D:\code\dsh-zhishu-memory\plugin\pi\check.mjs
```

hook 口径：`before_agent_start` 注入、`agent_end` 收尾检查、`session_start` 起报。
细节（凭据口径、超时、小模型自拍板护栏）见 `plugin/pi/README.md`。

---

## 5. 通用方案（任意 MCP 客户端五步接入）

Claude Code / Codex / Cursor / 任何支持 MCP 的智能体，照这五步走：

**第 1 步：发 key**（分清身份，强烈建议）

```bash
python tools/issue_key.py --name <客户端名>/<用途>/<日期> --out .secrets/keys/<名字>.key
```

**第 2 步：客户端配置里加一条 streamableHttp server**

```json
{
  "mcpServers": {
    "zhishu-memory": {
      "type": "streamableHttp",
      "url": "http://127.0.0.1:41012/mcp",
      "headers": { "x-api-key": "zm_..." },
      "disabled": false
    }
  }
}
```

（客户端不认 `type` 字段就删掉它；stdio-only 的客户端用 `mcp-remote` 之类的桥，本服务不需要。）

**第 3 步：重启客户端**（MCP 连接多在启动时建立，改完不重启 = 看不到工具）

**第 4 步：curl 握手验证**（可选，客户端连不上时排障用）

```bash
curl -sS -X POST http://127.0.0.1:41012/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  --data-binary '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"0.1"}}}'
```

返回 `serverInfo.name = zhishu-memory` 即通；控制台「MCP 服务」页还能直接复制当前端点的接入片段。

**第 5 步：给它立规矩**（三条，写进该智能体的系统提示/规则文件）

1. 每个任务开工先调 `gate(query=用户原话)`，按返回的 规则→事项→文档 顺序读；
2. 收工用 `remember(text, kind, title, topics)` 写回，带 `anchor`（文件:行号/命令原文）；
3. 不确定的事用 `remember(kind="decision")` 记待审，别编。

---

## 6. 像我一样工作（推荐节奏）

接到任务后按这个顺序来，能少走很多弯路：

1. **先调研，后动手**：只读取证（表结构 / 枚举分布 / 行数 / 既有文档），把"可抄点 / 需改造 / 勿抄"列清楚，再出设计交确认。不要跳过高危项直接写文档。
2. **过门控（gate）**：本库的记忆写入门控是 **fail-closed** —— 一次性授权、会话级约束、瞬时状态**一律不入库**；缺字段就拒写并记 `gate_log`。写之前先想"下个月它还成立吗"。
3. **派任务卡**：跨 AI 协作走任务卡（`mem.collab_task`），卡片必带 **验收标准 / 回复格式 / 线索**，模板见 [task-card-template-v1.md](task-card-template-v1.md)。
4. **写回四件套**：任务结束要留下 ①做了什么 vs 计划 ②关键数字 ③产物与写回位置 ④遗留 + next_action；并写 `run_log`。
5. **记结论不记流水**：长期只留结论与锚点（文件:行号 / 命令），不留过程废话。

> 详细踩坑见 [best-practices-and-pitfalls.md](best-practices-and-pitfalls.md)；使用数据口径见 [usage-data.md](usage-data.md)。

## 排错速查

| 现象 | 原因 / 处理 |
|---|---|
| 客户端里看不到工具 | 改完配置没重启；或 server 被置了 disabled |
| 连接 404 / 405 | 地址少了 `/mcp` |
| `无效或缺少 API key` | 服务开了 `MEM_REQUIRE_KEY=1` 但没带 key；或 key 不在 `mem.api_key` |
| 能连上但 `search` 没结果 | 用 `whoami` 确认身份；`personal` 范围下该用户名下可能没文档 |
| 不确定是谁在调 | 控制台 `#mcp` → 客户端列看 client/version 和 key 指纹 |

## 相关文档

- `docs/mcp-clients.md` —— WorkBuddy 配置细节、握手、控制台「MCP 服务」页口径
- `plugin/README.md` —— 宿主插件共同契约（gate 注入 → remember 提醒）
- `dsh-plugin/README.md` —— DSH 工作台四件套
- `plugin/pi/README.md` —— Pi 凭据口径与护栏

---
出处：2026-12-01 用户要求"做一个各 AI 智能体对接总览，热门在前（DSH/opencode/pi），最后通用方案"；
现状实测：`MEM_REQUIRE_KEY=0`、WorkBuddy mcp.json 已带 workbody key、mem.api_key 现有 5 把 key、
发 key 权威入口：**面板 `#mcp` 页「API Key 管理」**（2026-12-01 起用户定：key 收归页面生成，名称+备注+明文可查看+可吊销）；`tools/issue_key.py` 降为 CLI 应急备用（make_key.py 已弃用）。注意 MCP 已强制鉴权（MEM_REQUIRE_KEY=1）：**不带 key 的调用会直接报错**。
