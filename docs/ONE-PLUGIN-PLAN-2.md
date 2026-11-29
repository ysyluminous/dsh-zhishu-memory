# 方案补充：安装方式差异 / 一键安装向导 / ctx-panel 首版规格

对接 `ONE-PLUGIN-PLAN.md`。已拍板：包名 `@zhishu/dsh-zhishu-memory`；ctx-panel 首版 = 显示 + 「立即压缩」按钮。

## 一、plugin_manager 一条命令 vs install.ps1：到底差在哪

| 维度 | `plugin_manager install_bundle` | `install.ps1` |
|---|---|---|
| 本质 | DSH **官方安装器**：读包的 `dsh.bundle.patch`，写进 profile 的 loader 表，解析依赖，立刻生效 | 手工等价物：建 junction + 往 `cordis.patch.yml` 追加一条 insert |
| 谁执行 | DSH 进程内（有 GUI 时点一下就完） | 你的 PowerShell |
| 依赖安装 | 会跑包管理器（若包有依赖） | 不装依赖，只挂链接 |
| 生效时机 | 通常立刻（个别包需重启） | **必须重启 DSH**（patch 不热载） |
| 失败表现 | 返回结构化 nextStep / 报错 | 只能自己看目录和 patch |
| 适用 | 日常、给别人用 | 离线、无 GUI、脚本化、排障回退 |

**结论**：两者不是二选一，是"主路 + 备路"。README 主推官方一条命令；`install.ps1` 保留为**离线/排障/批量机**的等价实现，且必须能产出与官方安装相同的结果（一条 junction + 一条 patch）。

## 二、"别的插件装完就自动跑了，为什么我们不行"

别的插件装完即用，是因为它们**只有进程内的东西**。我们的套件多三个**进程外依赖**：

| 依赖 | 别的插件 | 我们 | 现状 |
|---|---|---|---|
| Python 记忆服务（41012） | 无 | 必要 | 已能由插件拉起（launch-mem-service.ps1 + 启动钩子） |
| PostgreSQL 16（41023，`mem` 库） | 无 | 必要 | docker 容器 `zhishu-mem-pg`，不在插件管辖内 |
| Qdrant（41024） | 无 | 必要（向量检索） | docker 容器 `zhishu-qdrant` |
| 控制口（41033） | 无 | 有 | 插件自己起 |

所以"装完自动跑"缺的不是插件机制，而是**把这三个外部依赖也纳入一键流程**。

## 三、一键安装向导（放进胶囊/工作台，不做成独立页面）

入口：右下角「记忆服务」胶囊 → 顶部按钮「一键安装 / 一键修复」。

状态机（每步幂等，可重复点）：

| 步 | 动作 | 失败时 |
|---|---|---|
| 1 | 检测包本身：`node_modules\@zhishu\dsh-zhishu-memory` 是否存在、patch 是否有条目 | 提示"用官方安装器装一次"并给命令 |
| 2 | 检测 docker 与容器 `zhishu-mem-pg` / `zhishu-qdrant`；不存在则 `docker run`（端口 41023/41024，卷挂本地） | 给"没装 Docker"的可读提示，不静默 |
| 3 | 等 PG 就绪（`select 1`），不存在 `mem` 库则创建 | 展示最后 20 行容器日志 |
| 4 | 检测 41012：`/health` 必须返回 `service=dsh-zhishu-memory` | 调 `launch-mem-service.ps1` 拉起，等 30s |
| 5 | 自检三项：`/health`、`mem.doc` 条数、`/search` 返回一条 | 失败项标红并给修复建议 |
| 6 | 全部绿 → 显示「已就绪」，把结果写进 `~/.dsh/zhishu-memory/settings.json` 的 `setupDone: true` | — |

UI 约束：单列步骤条，每步三态（待执行/进行中/成功或失败），**失败不整页报错**，只标当前步。

## 四、ctx-panel 首版规格（显示 + 立即压缩）

### 显示（挂在 `shell.bottom`，高 28px，可折叠）

```
上下文  ▶████████░░ 78%   下次压缩 @ 10% 前还需 ≈ 42K tok   预计 ↓ 约 6 轮
[立即压缩]  最近压缩：09:12（-71%，3.1s）  [历史]
```

数据来源（已核实）：
- `ctx.tokenMeter.contextPressure(session)` → `{ pressureTokens, contextWindow }`
- 阈值来自 profile 里 `compaction-basic.config.thresholdRatio`（本机 0.1）
- 预测：取最近 5 步的 pressureTokens 增量均值 → `(contextWindow*threshold - now) / 均值` 得轮数
- 最近压缩：从会话日志里 compaction 事件取（无事件则显示"—"）

### 立即压缩（需要 Host 侧 RPC）

| 层 | 实现 |
|---|---|
| Host | 注册 `ctx.remote.ctxPanel`：`read(agent)`、`compact(agent)` |
| `compact` | 调 `ctx.compaction.compactNow(agent, signal)`；返回 before/after 的 pressureTokens 与耗时 |
| Client | 按钮 → `remote.ctxPanel.compact(agent)`；进行中禁用并显示"压缩中"，完成后 toast + 刷新数字 |
| 失败 | 401/未挂载时保持禁用并 title 说明原因，不弹假成功 |

### 降级（必须有）

`tokenMeter` 未启用 → 显示 `—` 并 title「token-meter 未启用」；
`compaction` 未启用 → 「立即压缩」置灰并 title「compaction 未启用」。

## 五、落地顺序（修订）

| 步 | 内容 | 验收 |
|---|---|---|
| S1 | `package.json` 加 `./ctx-panel` 导出 + patch 第 5 入口 | `node --check`、patch 可解析 |
| S2 | `@ysysluminous` → `@zhishu` 全量改名（6 处） | 全仓 grep 无 `@ysysluminous` |
| S3 | ctx-panel Host RPC（`read` / `compact`）+ Client 底栏条 | 底栏显示真实百分比；点按钮真的压缩一次并回报 |
| S4 | 一键安装向导（胶囊内 6 步状态机） | 空机跑一遍能到"已就绪"；重复点不重复建容器 |
| S5 | `install.ps1` / `uninstall.ps1`（离线等价物，幂等） | 连跑两次一致；backup 存在 |
| S6 | 迁移 3 个 legacy junction，删 `@ysysluminous` | `check-plugin-paths.ps1` 全 OK |
| S7 | README（主推官方一条命令 + 一键安装向导截图） | 新人照做能装成 |
