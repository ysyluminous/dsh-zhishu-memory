# 一个 compose 管三个容器

```
<repo>\
├─ app/            Python 服务（MCP + REST + /console 接口）  → 容器 app
├─ panel/          前端（Vite + React + antd）                → 容器 panel
├─ dsh-plugin/     DSH 插件（不进容器，装在宿主 DSH 里）
├─ docker/         ← 本目录：编排、镜像、nginx、env
├─ tools/ migrations/ watchdog/ ...
```

| 容器 | 镜像 | 宿主端口 | 说明 |
|---|---|---|---|
| `zhishu-mem-pg` | postgres:16-alpine | 127.0.0.1:41023 | 复用现有数据卷 `zhishu-mem-pgdata`，不用迁数据 |
| `zhishu-mem-app` | 本地构建 `zhishu-mem-app:1` | 127.0.0.1:41012 | 沿用旧端口，DSH 插件和 MCP 客户端不用改 |
| `zhishu-mem-panel` | 本地构建 `zhishu-mem-panel:1` | 127.0.0.1:41013 | nginx：静态产物 + `/console/api` 反代 |
| `zhishu-qdrant` | qdrant/qdrant:latest | 127.0.0.1:41024 | 复用卷 `zhishu-qdrant-storage`；python 不查它，只是归口管理 |

全部只发布到回环地址。`restart: unless-stopped` + 健康检查 = 进程挂了自动拉起，不再靠 WMI / cmd 窗口 / watchdog 脚本互相抢着重启。

## 为什么这么切

1. **PG 单独一个容器**：数据卷、initdb、备份恢复不跟应用绑死；应用崩了库还在，库升级走 pg_upgrade 而不是重建。
2. **python 只做服务**：单进程无状态，所有状态在 PG + 挂载卷里，容器随时可删可重建。
3. **前端独立容器**：改页面不用重启 python，构建产物换一版就生效；后端只留 API，不再把 36KB 的 `console.html` 塞在服务里。
4. **端口不变**：41012 / 41023 沿用，客户端、插件、备份脚本零改动。
5. **不再有黑窗口**：没有 `.ps1` / `.cmd` 拉起 python，没有 WMI 定时探活；容器由 Docker Desktop 托管。

## 首次迁移（有顺序，别跳）

> **2026-11-26 17:50 已完成切换**：旧 python（41012 / 41016）、watchdog、旧 PG / Qdrant 容器已停；
> 四个容器在跑，数据卷沿用，验收通过。下面的步骤保留作复盘与新机器部署用。

```powershell
# 0) 先备份。停写后的安静备份 + 逐表零差异验证：
#    <backup-dir>\20261126-175024-quiet\mem.dump（354,578 行，恢复比对 COUNTS_IDENTICAL）
#    更早那份带并发写入的：<backup-dir>\20261126-173516\

# 1) 停掉所有在抢 41012 的东西：旧 python、watchdog、DSH 里的「自动拉起」
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
  Where-Object { $_.CommandLine -match 'run_41012|run_41016|watchdog\.py' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force }

# 2) 停掉旧容器（数据在命名卷里，不会丢）
docker stop zhishu-mem-pg zhishu-qdrant
docker rm -f zhishu-mem-pg zhishu-qdrant   # 容器名要和 compose 里的对齐

# 3) 起新栈
cd <repo>\docker
docker compose up -d --build

# 4) 验收
docker compose ps
curl http://127.0.0.1:41012/health
curl http://127.0.0.1:41013/healthz
# 前端：http://127.0.0.1:41013   旧控制台：http://127.0.0.1:41013/console
```

`docker/.env` 已按现有 `settings.json` 生成（口令、业务库 DSN、数据目录都在里面，已被 `.gitignore` 忽略）。

## 回滚

```powershell
cd <repo>\docker
docker compose down            # 只停容器，不删卷（pgdata / qdrantdata 都是 external）
# 库还在：可以用 compose 单独把 pg16 起回来
docker compose up -d pg16

# 要让旧方式跑起来（需要宿主 python 环境）：
cd ..
$env:HOST='127.0.0.1'; $env:PORT='41012'
python run.py
```

旧容器名已被 compose 接管，回滚不再有 `docker start zhishu-mem-pg` 这一步；数据卷没动，随时能再切回来。

## 日常

```powershell
docker compose ps                 # 三个容器状态
docker compose logs -f app        # 服务日志（同时落盘到 ../logs 与 ~/.dsh/zhishu-memory/logs）
docker compose restart app
docker compose up -d --build app  # 改了 python 才需要重建
docker compose up -d --build panel
```

前端开发：`cd ..\panel && npm install && npm run dev`（41014，接口代理到 41012）。

## 备份（建议加到独立计划任务）

```powershell
$d = "<backup-dir>\$(Get-Date -f yyyyMMdd-HHmmss)"
New-Item -ItemType Directory -Force -Path $d | Out-Null
cmd /c "docker exec zhishu-mem-pg pg_dump -U postgres -d mem --no-owner --no-acl -Fc > `"$d\mem.dump`""
cmd /c "docker exec zhishu-mem-pg pg_dumpall -U postgres --globals-only > `"$d\globals.sql`""
```

注意用 `cmd /c "... > 文件"` 做二进制重定向；PowerShell 的 `>` 会把二进制转成文本，dump 直接废掉。
恢复验证：`pg_restore -l mem.dump` 能列出 400+ 条目录项，再 `restore` 到临时库比对行数。

## 手机扫码配对（MCP 页「手机接入」卡）

面板 Key 管理区多了一张「手机接入」卡：对**存了明文的新 key** 出二维码，手机智枢 App
扫一下就把服务地址 + API Key 填好。零后端改动（复用 `/console/api/keys`），协议见
[`panel/src/mem_pair.js`](../panel/src/mem_pair.js)。

- 服务地址优先级：**面板上手动记过一次 > 构建期 `PANEL_PUBLIC_BASE_URL` > 当前站点地址**。
- 构建期注入：`docker/.env` 里写 `PANEL_PUBLIC_BASE_URL=http://192.168.31.11:41012`，
  并给 panel 服务加 build args（`VITE_PANEL_PUBLIC_BASE_URL=${PANEL_PUBLIC_BASE_URL:-}`）。
  `panel.Dockerfile` 已声明该 ARG；compose 未接线是刻意的——开外网要改端口绑定与
  `PANEL_ALLOW_REMOTE`（HTTPS），这些属于「运维前置」那一批，接线时一起做。
- 只对本地面板验证过（`npm run build` 通过）；真机扫码与线上部署需另行授权。
- 安全：码里含 key 明文 = 交钥匙。卡上与弹窗都写了提示，key 在列表里默认掩码。

## 已知边界

- **Docker Desktop 没启动 = 四个容器全停**。开机自启要在 Docker Desktop 设置里开「Start Docker Desktop when you sign in」。
- **watchdog / launch-mem-service.ps1 已停用**：脚本留着当回滚手段，但不要再让它们定时拉起 python，否则又会和容器抢 41012。41016（本地快照实例）也一并停了 —— 它和 41012 连的是同一个库，没有独立数据。
- **DSH 插件的「自动拉起」已删除**（2026-11-26）：插件装载后不再 spawn python，面板上的启动/停止按钮已去掉，`POST /start`、`POST /stop` 改为返回 410 并提示用 compose。插件是 `link:<repo>/dsh-plugin`，改完要重启一次 DSH 才加载新代码。
- **旧控制台 `/console`** 暂时保留，前端页面按需迁到 `panel/`，迁完再删 `app/console.html`。迁移顺序与验收见 [`../docs/FRONTEND-MIGRATION.md`](../docs/FRONTEND-MIGRATION.md)。
- **文件型存储** `MEM_DATA_DIR` 仍指向 `<data-repo>/data`（bind mount），其他工具还在读这份目录。
- **兼容 AI 页要读写宿主家目录**：`compat.py` 用 `Path.home()`，容器里是 `/root`，所以 compose 把宿主已有的 6 个工具目录挂进来了（`.workbuddy` `.claude` `.codex` `.gemini` `.config/opencode` `.windsurf`）。宿主没建的目录（`.cursor/rules`、`.trae/rules`、`.github`）页面会如实显示「目录不存在」，要支持就先建目录再加一行 mount。路径前缀由 `COMPAT_HOME` 控制。
