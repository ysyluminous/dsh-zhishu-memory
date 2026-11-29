# zhishu-memory-gate（OpenCode V2 插件）

把 DSH 插件的 `agent/pre-step` 门控搬到 OpenCode：每轮第一次模型调用前，调用本地 `zhishu-memory /gate`，把「规则/红线 → 事项 → 文档」注入 system prompt。

2026-11-27 起是**两段式**：gate 只给索引（标题 + 描述 + 路径），正文按需 `doc_get(path)`。

## 工作方式

- Hook: `ctx.session.hook("context", ...)`
- 取本轮最后一条 user 消息作为 query
- `POST http://127.0.0.1:41012/gate`，body 带 `mode: "fast"`
  - 服务端走 L1 内存索引（4497 篇 title+描述，2-gram IDF），实测 150–330ms
  - 返回 `context`：规则全文（截断）+ 事项卡 + 文档标题/描述/路径，约 2.5KB
- 同一轮：**第一条**注入全量索引；**后续每次模型调用**只注入一行规则提醒（约 150 字）
  - 原因：一轮平均 40 次模型调用，system 每次重建；只注入一次等于 39 次调用看不到规则
- 同一 query 不重复查 gate（进程内 Map + `ctx.storage` 兜底）
- checkpoint 摘要、子会话启动语不查记忆
- `/gate` 超时 1500ms；失败注入一条短提醒，不阻断会话，且**不写缓存**（下次可重试）

## 配置

不需要在插件里写密钥。运行时从 `~/.config/opencode/opencode.jsonc` 的 `zhishu-memory` MCP 条目读取 `url` 与 `x-api-key`；也可用环境变量覆盖：

```text
ZHISHU_MEMORY_URL=http://127.0.0.1:41012
ZHISHU_MEMORY_API_KEY=...
```

启用：`opencode.jsonc` 的 `plugins` 加入本目录绝对路径（当前：`D:/code/dsh-zhishu-memory/plugin/opencode`）。

## 日志

```text
~/.local/share/opencode/zhishu-memory-gate.log
```

事件：`injected` / `injected_light` / `injected_cached` / `failed` / `empty` / `idle_writeback_ok` / `idle_writeback_missing`。

## 回写

注入块末尾固定带「收尾必须 remember + review(pass)」。

`experimental.idle` 检查**本轮**（最后一条 user 消息之后）有没有 remember 调用：

- 判据 `remember\s*\(` 或 `zhishu-memory_remember`（本机 remember 都走 Code Mode，不会出现 `name="remember"`）
- 有 → 移除 `zhishu-memory-writeback` 指令
- 没有 → 写入一条 session instruction，提醒下一轮补写
- 子会话直接跳过（没有回写义务）
- 2026-11-27 二次修：只看本轮，不再固定取 last 120——长会话里上一轮的 remember 会一直留在窗口里，本轮没写也判 ok

## 与 DSH 的对应

| DSH | OpenCode |
|---|---|
| `agent/pre-step` 调 `/gate` 并 append 消息 | `session.hook("context")` push system part |
| `agent/turn-stopping` 双写 | `session.hook("experimental.idle")` 审计 + 指令提醒 |
| 插件注入 | 本插件 |
| 静态 md | `opencode.jsonc.instructions`（CLAUDE.md） |
