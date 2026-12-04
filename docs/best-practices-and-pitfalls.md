# 最佳实践与踩坑集

> 卡 t-20261204-2534a4。素材来自 `docs/ops/night-reports/*` 与既有事故记录，每条含 **现象 / 原因 / 正确姿势**。

## 一、密钥与连接串

### 坑 1：把明文连接串写进源码（最高频、最危险）
- **现象**：测试/探针脚本里硬编码 `postgresql://postgres:<真实口令>@<公网 host>:<prod-port>/zhishu`；一旦提交，
  `git log -S '<口令片段>'` 能把它挖出来，且**公开后必须轮换**。
- **原因**：图省事；以为"只是测试文件"。
- **正确姿势**：一律 `os.environ["ZHISHU_DSN"]`，缺失就 **skip 并打印怎么设**；
  本仓库已把该探针改为「无 DSN 即 skip」。生产地址同理：脚本用 `ZHISHU_DB_HOST` 等环境变量，**不内置**。

### 坑 2：用 `make_key` 之类的脚本把明文打到屏幕
- **现象**：`make_key.py` 会把 key 明文打印到终端，曾被截图/日志带出去（11-26 泄过一次）。
- **正确姿势**：只用 `tools/issue_key.py --out .secrets/keys/<名字>.key`——屏幕只出 **name + sha8 指纹 + 落盘路径**，
  明文只落 `.secrets/`（已在 .gitignore）。

### 坑 3：密钥"收口不彻底"
- **现象**：`.env` 与面板各存一份，改一处另一处静默用旧值。
- **正确姿势**：口令只存一处（`.secrets/` 或 docker `.env`），其余地方只放**引用名**（如 `secret://name`）。

## 二、数据同步

### 坑 4：远端同步断链多日不自知
- **现象**：`push.mjs` 报 `connection to server at "<prod-host>", port <prod-port> failed: database "mem" does not exist`，
  语料写进了本地 vault 文件、**PG 那一步一直失败**，连续 ≥8 天；副作用是 `decisions/*.md` 没进 `mem.doc`，
  别的 AI 在 mem 里检索不到最近的决定。
- **原因**：`MEM_PG_DSN` 指向一个**没有 mem 库**的生产实例；而脚本默认值其实是 `127.0.0.1:5432/mem`（对不上）。
- **正确姿势**：① 启动前用一条 `select 1` 验证 DSN 真的能连且库存在；
  ② 把同步做成**每日对账**（vault 文件数 vs `mem.doc` 数），断链超 N 天就报警；
  ③ 不要把"下次会补上"当承诺——要么当日告警，要么明确停掉远端只留本机。

## 三、脚本与测试

### 坑 5：覆盖率/统计脚本崩了没人知道
- **现象**：一次性统计脚本依赖本机绝对路径或某个临时文件，换台机器就崩；因为没有测试兜着。
- **正确姿势**：脚本参数化（环境变量 + 默认空 + 失败即报错），关键脚本进 `tests/`；
  凡是"跑一次就删"的脚本，先问它下次还能不能跑。

### 坑 6：在容器里用错包管理器
- **现象**：在 pnpm workspace 的容器里跑 `npm install`，会扰动共享 `node_modules`，
  导致**同机其他服务**编译变慢甚至解析失败。
- **正确姿势**：本仓库统一 **pnpm**（`pnpm install` / `pnpm build`）。

## 四、任务与协作

### 坑 7：误派任务卡
- **现象**：把任务卡派给了不具备该能力（capability）的 AI，或 `want_ai/want_model` 与实际不符，卡片长期停在 `claimed`。
- **正确姿势**：派卡前先 `claim` 并核对 `capability` 与 `requirement`；
  卡片必须带 **验收标准 / 回复格式 / 线索** 三要素（见 `docs/task-card-template-v1.md`）。

### 坑 8：跳过调研直接施工
- **现象**：没读手册/没跑盘点 SQL 就动手，结论与现状不符。
- **正确姿势**：**调研先行**——先只读取证（表/枚举/行数），出设计交确认，再改。

## 五、文档与发布

### 坑 9：文档里带生产 IP / 本机路径
- **现象**：night-report 与方案文档明文写生产 `host:port`、`C:\Users\<你>\...`。
- **正确姿势**：文档统一用 `<prod-host>` / `<host-home>`；发布前跑一次敏感复扫（见 README「发布前自检」）。

### 坑 10：公开仓库里的"占位符"不象占位符
- **现象**：`.env.example` 写真实目录、README 里 key 举例像真的。
- **正确姿势**：占位符一律 `change-me` / `<...>`；示例 DSN 用 `127.0.0.1` + `change-me`。

---

相关：[preset-import.md](preset-import.md) · [usage-data.md](usage-data.md) · [agents-onboarding.md](agents-onboarding.md)
