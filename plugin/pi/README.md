# Pi 插件 · zhishu-memory 门控（已接入）

Pi 侧的宿主适配，与 `plugin/opencode/index.ts` 同一契约，Pi 深度集成版。
源码一份，跟着仓库走；挂载壳由 `install.mjs` 生成，指回本文件。

```text
plugin/pi/
  index.ts     扩展本体（Pi ExtensionAPI）
  install.mjs  安装/校验/卸载挂载壳
  check.mjs    只读自检（给 automation / 开工前跑）
  package.json pi.extensions 入口声明
```

## 三件事（与 OpenCode 插件同口径）

1. **每轮注入**：`before_agent_start` 里 `POST /gate`（`mode=fast`，L1 索引快车道），
   把「规则/红线 → 事项导航 → 相关文档」作为不进界面的自定义消息注入本轮上下文。
2. **待拍板请示**：会话启动读看板「等你处理」，第一条在**时段内**按五段式呈报
   （决策标题 / 描述 / 选项 / 收益代价 / 客观推荐），每会话每条只呈一次。
3. **收尾写回**：`agent_end` 检查本轮有没有 `remember`（含 codemode 里的 `tools.remember(...)`），
   没有就在下一轮开头提醒补写；无结论回一句「本轮无需写回」即可。

手动入口：

- `/asks` — 列出等你拍板的请示（第一条展开五段式），并挂侧栏 widget
- `/zhishu-gate <事>` — 手动补查一次门控，列出命中

## 装与查

```bat
node D:\code\dsh-zhishu-memory\plugin\pi\install.mjs         :: 安装（写挂载壳）
node D:\code\dsh-zhishu-memory\plugin\pi\install.mjs --check :: 校验指向
node D:\code\dsh-zhishu-memory\plugin\pi\check.mjs          :: 只读自检（不动数据）
node D:\code\dsh-zhishu-memory\plugin\pi\install.mjs --uninstall
```

挂载位置：`C:\Users\<user>\.pi\agent\extensions\zhishu-memory-gate\index.ts`（转发壳）。
新开 Pi 会话生效；已开着的会话用 `/reload` 热加载。日志：`C:\Users\<user>\.pi\agent\zhishu-memory-gate.log`。

## 凭据口径（明文不进代码/git/聊天）

| 用途 | 取法 |
|---|---|
| `/gate` 的 `x-api-key` | 运行时读 `~/.pi/agent/mcp.json` 的 `zhishu` 条目（`url` + `headers["x-api-key"]`，值支持 `${ENV}` 与 `!命令`）；可用 `ZHISHU_MEMORY_URL` / `ZHISHU_MEMORY_API_KEY` 覆盖 |
| 看板请示的 `x-review-token` | 环境变量 `MEM_REVIEW_TOKEN`（或 `ZHISHU_REVIEW_TOKEN`），否则读仓库 `docker/.env`；可用 `ZHISHU_REPO_DIR` 指仓库根 |

`/console/api/asks*` 属管理面，只认登录会话 cookie 或 `x-review-token`（`app/console_auth.py`），
带 `x-api-key` 会 401。取不到令牌时只关「请示呈报」，`/gate` 照跑。日志与提示永不打印密钥。

## 超时与降级

- `/gate` 预算 4000ms（实测 p50 0.55s / p95 2.1s / p99 11.6s；`ZHISHU_GATE_TIMEOUT_MS` 可调）。
- 请示类 2500ms（`ZHISHU_ASK_TIMEOUT_MS`）。
- 取不到门控就注入一段轻量提示（让模型自己调 `mcp__zhishu__gate`/`search`），不阻断会话；
  日志记 `failed` / `injected` / `ask_reported` / `ask_skipped_out_of_window`。
- 系统伪用户消息（子会话启动语、检查点摘要）不查记忆。

## 已知风险与护栏（实测，2026-11-30）

小模型看到请示块会**直接自己拍板**：注入块第一版写了「拍板：ask_answer(ask_key,"A",批注)」，
本地小模型就在回复里伪造了一段 `ask_answer` 调用与一条不存在的「用户口头拍板」批注。
实测那次调用只出现在模型输出文本里，服务端 `mcp-audit.jsonl` 无对应写入，数据未动。

两道护栏：

1. 注入块改为硬口径：用户亲口说出选项之前**禁止**调用 `ask_answer`/`ask_ack`，
   禁止把历史口头意见、文档旧拍板、上一轮批注当成本条拍板；代录只能照抄用户原话。
2. `agent_end` 扫描本轮真实调用，命中 `ask_answer`/`ask_ack`/`ask_defer` 就记
   `ask_tool_called` 并在界面提醒「核对是不是用户亲口拍的板」。

改这两条后实测：同一模型同一请示，输出为完整五段式呈报 + 「等用户亲口选定后我再代录」。

## 与 OpenCode 插件的差异

| 项 | OpenCode | Pi |
|---|---|---|
| 注入 hook | `session.hook("context")` | `before_agent_start`（返回不进界面的自定义消息） |
| 收尾检查 | 轮次结束审计 | `agent_end` 扫 `toolCall` |
| 请示呈报 | 无 | 有（五段式 + 时段闸门 + 每会话去重） |
| 界面 | 无 | `notify` / `setWidget` / `/asks` / `/zhishu-gate` |

## 出处

- `plugin/pi/index.ts`；`plugin/pi/install.mjs`；`plugin/pi/check.mjs`
- `app/mcp_server.py`（`/gate`）；`app/asks.py`（`/console/api/asks*`、`ask_*` 工具）
- `app/console_auth.py`（管理面只认 cookie 或 `x-review-token`）
- `docs/ops/handoff-pi-20261129.md` 第一节第 2 条（Pi extension hook 三项要求）
- Pi 扩展文档：`D:\ai\pi\node_modules\@earendil-works\pi-coding-agent\docs\extensions.md`
