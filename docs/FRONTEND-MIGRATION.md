# 前端迁移方案：一页一搬，搬完再删旧控制台

## 原则

1. **后端不动**：`/console/api/*` 这一层继续由 python 服务提供，前端只消费，不新增接口。等页面全搬完、确认没人直接调这些接口，再谈把接口改成 `/api/panel/*`。
2. **一页一提交**：每页单独一次提交，带自己的验收清单；出错能单页回退。
3. **旧页面作对照**：`/console` 一直保留到最后一页验收通过，随时可以并排看。
4. **不做「顺手优化」**：迁页时只搬现有行为，交互改进另开一轮，免得「搬完发现哪都对不上」时说不清是谁改的。
5. **验收先于提交**：每页至少过「空数据 / 有数据 / 慢或错」三种状态。

## 页面清单与顺序

旧控制台 7 个导航项，当前 `panel/` 已搬 4 个：

| # | 旧导航 | 新页面 | 状态 | 接口 |
|---|---|---|---|---|
| 1 | 概览 | `/` 概览 | ✅ 已上 | `GET /console/api/overview` |
| 2 | 会话 | 会话 | ✅ 已上 | `GET /console/api/convs`、`/conv?id=` |
| 3 | 门控日志 | 门控 | ✅ 已上 | `GET /console/api/gate` |
| 4 | 记忆与题库 | 记忆（记忆块 + 题库两个 tab） | ✅ 已上 | `GET /console/api/docs`、`/doc?path=`、`/quiz` |
| 5 | MCP 服务 | MCP 服务 | ✅ 已上（2026-11-26） | `GET /console/api/mcp` |
| 6 | 上下文 | 上下文 | ✅ 已上（2026-11-26） | `GET /console/api/ctx`、`/ctx/detail?id=` |
| 7 | 兼容 AI | 兼容 AI | ✅ 已上（2026-11-26） | `GET /console/api/compat`、`/compat/preview`、`POST /compat/apply`、`GET/POST /compat/prompt` |

顺序理由：P1 只读且不依赖库（MCP 页读 JSONL），先做最容易验证的；P2 结构最复杂（门控 + 命中还原 + 上下文轨迹 + 前后对话）；P3 唯一带写操作，放最后，避免迁移期误点把线上配置改了。

---

## 第 5 页 · MCP 服务（P1）✅ 2026-11-26 已上

**数据**：`GET /console/api/mcp`，来源是 `logs/mcp-audit.jsonl`，库挂了也能用。返回按「客户端 + 用户 + key + IP」聚合的行：客户端名/版本、key 指纹、IP、`initialize` / `tools/call` 次数、成功/失败、耗时、最后活跃时间；另有事件明细。

**页面**：四张卡（在线客户端 / 今日调用 / 今日失败 / 暴露工具数）+ 服务入口信息 + 「客户端 / 最近事件」切换表。

**上线时踩到的坑（再做别的页要记住）**：`mcp_audit.py` 默认写 `BASE/logs/mcp-audit.jsonl`，容器里就是 `/app/logs`。compose 必须把这个目录也挂上（现在挂的是宿主 `../logs`），否则新容器起来审计是空的，这一页会显示 0 条——不是页面坏了，是文件没挂进去。

**验收**
- [x] 聚合口径：19 个客户端、3555 条审计、今日 161 次调用 / 6 次失败，与旧控制台一致
- [x] 同一客户端重连多次只算一行（key 里带 client+version+user+key_fp+ip）
- [x] 失败数非零时卡片变红、表格行有标记
- [x] 时间列本地时区显示
- [ ] 库停掉后页面仍能打开（按代码路径成立：该接口只读 JSONL + list_tools，不查库；尚未做破坏性验证）

## 第 6 页 · 上下文（P2）✅ 2026-11-26 已上

**数据**
- 列表：`GET /console/api/ctx` → 门控轮次（id、时间、来源、bot、会话、轮次、query、命中数、注入字数、耗时、ok）
- 详情：`GET /console/api/ctx/detail?id=` → 门控记录 + **命中还原**（`hit_ids`/`hit_scores` 翻成 doc/conv/entity 的标题与分数）+ `ctx_trace`（上下文占比、压缩、token）+ 该轮前后 6 条对话

**页面**：列表（可按会话 id 过滤、可只看失败）+ 详情抽屉：描述表 + 查询全文 + 命中表（可展开看 id）+ 上下文轨迹表 + 前后对话折叠。

**迁移时确认的四个事实（别再当 bug 修）**
1. **score 不是同一种量纲**：相似度是 0~1，规则命中给的是优先级（如 200）。页面对 ≤1 画进度条、>1 直接显示数值，不再统一乘 100。
2. **`around` 可能合法地是 0 条**：有些会话（如 `dsh:session-7d944834-…`）在 `mem.conv_message` 里 0 行，门控有记录但没有可对照的对话。页面写「这个会话没有可对照的消息」，不是加载失败。
3. **过滤只有 `conversation_id`**，没有 `q`/`source` 参数；「只看失败」在前端对当前 200 行筛，不是服务端过滤。
4. `created_at` 在列表里已经是格式化好的 `MM-DD HH:mm:ss`，别再按 ISO 解析。

**验收**
- [x] 命中项区分 doc / conv / entity，类型不明写「表中未命中」并给黄色提示
- [x] `ctx_trace` 为空显示「未采集」+ 库内总行数，不显示 0%
- [x] 详情前后对话与「会话」页同一条消息对得上（4774 实测 6 条）
- [x] 长 query 不撑破布局（详情里整段展示，列表里省略）

## 第 7 页 · 兼容 AI（P3，唯一带写）✅ 2026-11-26 已上

**数据**：`GET /compat` 工具清单；`GET /compat/preview` 预览；`POST /compat/apply` 应用；`GET /compat/prompt` 取提示词、`POST /compat/prompt` 保存。

**页面**：提示词版本卡（版本 / 字数 / 存储位置 / 编辑）+ 工具清单表（状态、文件里的版本、路径、预览/写入）+ 预览抽屉（将写入的块 + 变化说明）+ 提示词编辑器（保存即升版本）。

**容器化带来的前提**：`compat.py` 用的是 `Path.home()`，容器里是 `/root`。要读写宿主那 9 个固定文件，必须把它们的**父目录**挂进来。compose 现在挂了宿主已有的 6 个：

```
.workbuddy  .claude  .codex  .gemini  .config/opencode  .windsurf
```

`.cursor/rules`、`.trae/rules`、`.github` 在宿主本来就不存在，页面如实显示「目录不存在，不猜路径」且不可写 —— 这是**正确行为**，不是缺挂载。要支持就先在宿主建目录，再加一行 mount。

**验收**
- [x] 预览没变化时「写入」按钮禁用（`status=current` 时 disabled）
- [x] 写入前有二次确认，写明文件路径、只替换标记块、备份位置
- [x] 保存提示词失败时保留编辑内容（catch 里不清空）
- [x] `auto` 工具不可写（DSH 走插件钩子）
- [x] 扫描状态与宿主一致：4 个 `no_block`（可追加）、2 个可创建、3 个目录不存在
- [ ] **真实写入未实测**：只用 `id=dsh`（auto）走过一次 POST，返回 `written:false`；没有真的改任何人的指令文件。第一次实际点「写入」时要确认备份落在 `data/compat/backups` 且其它内容没被动。

## 第 4 页补 · 题库（P1）✅ 2026-11-26 已上

`GET /console/api/quiz` → qid / scope / pool / qtype / question / answer / difficulty / active / fact_as_of / evidence。

放在「记忆」页的第二个 tab（「记忆块 / 题库」），不单独占导航。20 题全部启用；行可展开看题目、答案、依据。

**验收**
- [x] tab 切换不重新拉整页数据（Tabs 默认保留已挂载面板）
- [x] 答案默认折叠，点开才显示
- [x] 有「只看启用」开关（当前 20/20 启用，切换后可验证）

---

## 每页的工作流

```powershell
# 1) 新页面搭好，dev 起来对照旧页
cd D:\code\dsh-zhishu-memory\panel
npm run dev            # 41014，接口代理到 41012

# 2) 旧页并排看
#    http://127.0.0.1:41013/console     旧
#    http://127.0.0.1:41014             新

# 3) 过验收清单（含空数据 / 慢 / 错三种状态）

# 4) 构建 + 上线
cd ..\docker
docker compose up -d --build panel
```

验收记录写进本文件对应页面的勾选框，一页勾完再开下一页。

## 进度与收尾判据

7 个导航项已全部在新前端有对应页（2026-11-26）：

| 旧导航 | 新页面 | 状态 |
|---|---|---|
| 概览 | 概览 | ✅ |
| 会话 | 会话 | ✅ |
| 上下文 | 上下文 | ✅ |
| 门控日志 | 门控 | ✅ |
| MCP 服务 | MCP 服务 | ✅ |
| 兼容 AI | 兼容 AI | ✅ |
| 记忆与题库 | 记忆（记忆块 / 题库） | ✅ |

**删旧控制台前还需确认**
- [ ] `app/console.html` 连续两周没有改动
- [ ] 真实点过一次「兼容 AI → 写入」，确认备份生成、其它内容未变
- [ ] 删除 `app/console.html` 与 `register_console` 里的 `_page` 路由，**保留** `/console/api/*`（还有别的消费者）
- [ ] 去掉 `panel/src/App.jsx` 顶栏的「旧控制台」链接
- [ ] 更新 `README.md` 的控制台地址

### 消费者盘点（2026-11-26 扫过一遍）

| 位置 | 原来请求什么 | 现在 |
|---|---|---|
| `dsh-plugin/client.js` iframe | `/console?embed=1#overview`、`#compat` | 已改成 `41013/?embed=1#overview` / `#compat`（`PANEL_PORT` 常量） |
| `dsh-plugin/client.js` 链接 | `mcpServer.endpoint` 推出 `/console` | 已改成 `41013/#mcp` |
| `dsh-plugin/mem-float` | `/console/api/mcp`、`/console/api/overview`、`/console/api/docs` | **不改**，是 API，不属于旧页面 |
| `panel/src/App.jsx` 顶栏 | 「旧控制台」链接 | 待删旧页时一起去掉 |
| `docs/`、`README` | 文档描述 | 删页时统一改 |

插件那三处要**重启 DSH** 才生效；所以顺序是：先重启验证 iframe 正常 → 再删 `console.html`。

配套改动：前端加了 hash 路由（`#overview` / `#compat` / `#mcp` …）和 `?embed=1`（隐藏自己的顶栏，避免和宿主头部重复）。nginx 没有设 `X-Frame-Options`，允许被 iframe 嵌。

**已验证**（Edge headless `--dump-dom`，真实浏览器引擎跑完 JS）：
- `http://127.0.0.1:41013/#ctx` → 渲染上下文页（筛选框 + 门控总数），顶栏在
- `http://127.0.0.1:41013/?embed=1#compat` → 渲染兼容 AI 页（提示词卡 + WorkBuddy「可追加」+ 挂载路径 `/root/.workbuddy/MEMORY.md`），顶栏隐藏
- `http://127.0.0.1:41013/` → 概览（会话总数等卡片），顶栏在
