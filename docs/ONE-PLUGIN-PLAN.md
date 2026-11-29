# 一个仓库 · 一个插件 · 一条安装命令（方案 v1）

> 目标：用户 clone `D:\code\dsh-zhishu-memory`，照 README 走三步，装完所有能力自动起来。
> 不再有第二个插件目录、不再有 `@ysysluminous/*`、不再需要人肉拼 junction。

## 一、现状（为什么现在"像多个插件"）

`dsh-plugin/` 的根 `package.json` 已经是 **一个包**：`@ysysluminous/dsh-zhishu-memory` v2.1.0，
它的 `cordis.patch.yml` 里挂了 **4 个 loader 入口**：

| 入口 id | 子路径 | 作用 |
|---|---|---|
| `zhishu-memory` | `.` | 开工前查记忆、收工后写回 |
| `ctx-guard` | `./ctx-guard` | 上下文预算守卫（每 N 轮提醒） |
| `redline-guard` | `./redline` | 不可逆动作红线 |
| `mem-float` | `./mem-float` | 记忆服务悬浮开关 + 工作台（41033/41012） |

"像多个插件"的真实原因有三个，都不是代码结构问题：

1. **安装侧分裂**：profile 里 3 条 junction 指向 `~/.dsh/bot/workspace/plugins/*`（legacy），1 条指向本仓；来源不统一。
2. **命名分叉**：`@ysysluminous/*` 让人以为是某个人的私有包，且和旧目录同名不同源。
3. **新能力（底栏上下文面板）没归位**：我先建到了业务仓，已修正到 `dsh-plugin/ctx-panel/`，但还没并进入口表。

## 二、整合方案

### 2.1 一个包，五个入口

改名 + 并入新面板后：

```
@zhishu/dsh-zhishu-memory          根包（记忆闸门）
  ./ctx-guard                     子入口（上下文预算守卫）
  ./redline                       子入口（红线守卫）
  ./mem-float                     子入口（悬浮开关/工作台）
  ./ctx-panel                     子入口（底栏上下文面板，新增）
  ./client                        客户端模块（悬浮胶囊 + 底栏条统一注册）
```

**为什么保留 5 个入口而不是塞成 1 个**：它们是 4 个独立中间件，分别挂在
`agent/pre-step`、`tools/pre-execute`、`shell.overlay`、`shell.bottom` 上；
合成一个会导致"关掉上下文提醒连带关掉红线守卫"。入口多 ≠ 安装复杂——
用户只装一个包，入口由包的 `cordis.patch.yml` 自动展开，用户无感。

### 2.2 目录收敛（单一来源）

```
D:\code\dsh-zhishu-memory\            # 唯一仓库
├─ dsh-plugin\                        # 插件包根（= npm 包根）
│  ├─ package.json                    name: @zhishu/dsh-zhishu-memory
│  ├─ cordis.patch.yml               5 个入口，全部无本机绝对路径
│  ├─ index.js                       记忆闸门（host）
│  ├─ client.js                      客户端总模块（胶囊 + 底栏）
│  ├─ ctx-guard/ mem-float/ redline/ ctx-panel/   各入口
│  ├─ lib/ locale/ tools/
│  └─ README.md                      面向用户：怎么装、怎么用
├─ app/ …                            记忆服务本体（python，不动）
└─ docs/
```

legacy 目录 `~/.dsh/bot/workspace/plugins/dsh-*` **只做迁移来源，迁移后删除**。

### 2.3 安装方式（三选一见 2.4）

| 方式 | 命令 | 适用 |
|---|---|---|
| A. 一条命令（推荐） | `plugin_manager install_bundle` 传本仓路径 | 有 DSH 的人在 GUI/CLI 里装 |
| B. 脚本 | `pwsh -File dsh-plugin\install.ps1` | 纯命令行、可重复执行（幂等） |
| C. 手动 | junction + 一行 patch | 排障时用 |

B 脚本要做的事（幂等）：
1. 计算 `$repo = Split-Path $PSScriptRoot -Parent`（**相对路径，不写死盘符**）
2. 确保 `%USERPROFILE%\.dsh\profiles\desktop\node_modules\@zhishu\` 存在
3. 建 junction：`@zhishu\dsh-zhishu-memory` → `$repo`
4. 往 profile 的 `cordis.patch.yml` 追加一条 insert（已存在则跳过）：
   `- id: zhishu-memory-suite` / `name: '@zhishu/dsh-zhishu-memory'`
5. 清理 legacy junction（`@ysysluminous\*` 指向 `bot\workspace\plugins` 的那几条）——先备份 profile
6. 打印「重启 DSH 生效」+ 自检命令

### 2.4 装完自动起什么（用户视角）

| 能力 | 用户看到什么 | 触发方式 |
|---|---|---|
| 记忆闸门 | 开工会自动带 3 条相关记忆 | 无需操作 |
| 悬浮胶囊（mem-float） | 右下角「记忆服务」胶囊：已连接/一键启停/日志 | 常驻 |
| 上下文面板（ctx-panel，新） | 底栏一条：用量%、阈值、下次压缩预测、立即压缩、最近压缩记录 | 常驻 |
| 红线守卫 | 不可逆动作先弹确认 | 命中才出现 |
| 上下文提醒 | 每 8 轮一句极短自省提示 | 常驻（可关） |

**关键承诺**：install 之后不需要再进任何设置页——默认值全部可用
（全部相对 `homedir()`，无本机路径），只有想自定义的人才去工作台改。

### 2.5 改名清单（`@ysysluminous` → `@zhishu`）

| 位置 | 现在 | 改成 |
|---|---|---|
| `dsh-plugin/package.json` `name` | `@ysysluminous/dsh-zhishu-memory` | `@zhishu/dsh-zhishu-memory` |
| `cordis.patch.yml` 5 处 `name` | `@ysysluminous/dsh-zhishu-memory[/x]` | `@zhishu/...` |
| `client.js` 里的 `window.__ModuleLoader__.load({ id })` | `@ysysluminous/...` | `@zhishu/...` |
| profile 里的 junction 目录 | `@ysysluminous\` | `@zhishu\` |
| README / docs 中的引用 | `@ysysluminous` | `@zhishu` |

保留别名过渡可不做（本机只有一个使用者），但 `install.ps1` 要能清理旧的 `@ysysluminous\` junction。

## 三、README 怎么写（面向"打开就知道怎么用"）

固定 6 段，全部可复制粘贴：

```markdown
# zhishu-memory（DSH 记忆与上下文套件）

一个包，装完就有：开工前查记忆 / 收工写回 / 右下角记忆胶囊 / 底栏上下文面板 / 红线守卫。

## 1. 前提
- DSH Desktop 已装并能正常开会话
- 记忆服务：本地 41012（没起也没关系，胶囊里一键启动）

## 2. 安装（选一种）
### 方式 A：一条命令（推荐）
<命令>

### 方式 B：脚本（可重复执行）
pwsh -File dsh-plugin\install.ps1

### 方式 C：手动
<junction + patch 两行>

## 3. 验证（三条，全绿即成功）
1. 右下角出现「记忆服务」胶囊，点开显示「已连接」
2. 底栏出现上下文条，显示百分比（不是 "—"）
3. 重新开一个会话，首条消息应自动带「相关记忆 3 条」

## 4. 常用操作
- 启动/停止记忆服务：胶囊 → 启动/停止
- 立即压缩上下文：底栏 → 立即压缩
- 改端口/阈值：胶囊 → 配置（落在 ~/.dsh/zhishu-memory/settings.json）

## 5. 卸载
<一条命令或三步>

## 6. 常见问题
- 胶囊显示「控制器离线」→ 41033 没起，DSH 重启
- 底栏一直 "—" → token-meter 未启用（检查 profile 里 token-meter 行）
- 记忆一直 0 条 → 41012 未起或库连不上，看胶囊里的日志尾
```

## 四、落地顺序（每一步可独立验收）

| 步骤 | 内容 | 验收 |
|---|---|---|
| S1 | 把 `ctx-panel` 并进 `package.json` exports + `cordis.patch.yml` 第 5 个入口 | `node --check` 全过；patch 可解析 |
| S2 | `@ysysluminous` → `@zhishu` 全量改名（含 client.js id） | 全仓 grep 无 `@ysysluminous` |
| S3 | 写 `dsh-plugin\install.ps1` / `uninstall.ps1`（幂等、相对路径） | 连跑两次结果一致；backup 存在 |
| S4 | 迁移 3 个 legacy junction → 删除，只留一条指向本仓 | `check-plugin-paths.ps1` 全 OK |
| S5 | 写 README（上面 6 段） | 新人照做能装成（自测一次） |
| S6 | 装完自检：胶囊 + 底栏 + 记忆注入 | 三项全绿截图 |

## 五、风险与回退

| 风险 | 处理 |
|---|---|
| 改名后旧 profile 里 `@ysysluminous` 条目解析失败 → 插件不加载（静默） | `install.ps1` 先备份 profile，再删旧条目；失败可一键回滚 |
| 5 个入口任一报错拖垮整个包 | 入口间无共享状态；`ctx-panel` 读不到 token-meter 时降级显示 "—" |
| 底栏占用高度 | `shell.bottom` 空内容不占高；面板默认 28px，可折叠 |
| 迁移 junction 时 DSH 正在跑 | 只影响下次启动；迁移后必须重启一次 |

## 六、待你拍板的三件事

1. **包名**：`@zhishu/dsh-zhishu-memory`（稳妥）还是 `@zhishu/dsh`（短）？
2. **安装默认方式**：README 主推 A（plugin_manager 一条命令）还是 B（`install.ps1` 脚本）？
3. **ctx-panel 的首版范围**：只显示用量+阈值+预测（不加按钮），还是直接带「立即压缩」？
   —— 带按钮意味着要写 Host 侧 `@Remote`（`ctx.compaction.compactNow`），工作量多一天。
