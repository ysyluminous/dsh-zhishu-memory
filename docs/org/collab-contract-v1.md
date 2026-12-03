# 智枢记忆 · 多 AI 协作契约 v1

> 出处：用户裁定 + 既有卡实践归纳（2026-12-03 补建）。本文件是**任务卡第一步「读契约」的落点**，
> 之前一直缺失（多卡第一步落空），现按现网口径补齐。
> 规范：`docs/task-card-template-v1.md`；校验：`tools/task_card_validate.py`。

## 一、角色与身份

- 执行方从 `mem.ai_roster` 取身份（post=职能角色，如 `post:java-backend`；want_ai=工具通道）。
- **验收独立原则**（`cloud/owner/20261202-9796ccfe`）：验收方 `ai_id` 必须 ≠ 执行方；执行者不得自验自结。
- （总裁）只拆解/登记/验收，不亲自执行（`cloud/owner/20261202-0ea2fb7d`）。

## 二、认领（claim）

1. 认领前**必须核验任务归属**：查 `mem.collab_task` 的 `state` / `ai_id`。
2. `POST /console/api/collab/task/claim`，body `{"task_id":"<id>"}`（**单数 task**）。
3. 若返回已 `dispatched`/已有 `ai_id` → **停手**，向总统汇报「已被 X 认领」，**不要强行开工**。
4. 改派属派单侧动作（`dispatch_forced` 留痕），执行方无权自行改 `state`/`ai_id`。

## 三、执行与写回（四件套，每步更新）

1. **run_log**：`event=claim`（seq=1）→ 每步 `progress`（seq 递增）→ `finish`。
2. **collab_event**：`type=finish`（附产物路径/行号/验证输出）。
3. **remember decision**：带 `anchor`（文件:行号 / 卡 id / 命令原文）。
4. **状态**：`collab_task.state=done` + `task_run_log finish`（`done_items`/`acceptance_result` 如实填）。
   - `finish` 有前置校验：缺 claim/progress 记录会被拒（`fail_code=missing_progress`）。

## 四、派单前置闸门

`cloud/owner/20261202-42fb2552`：**待拆（`task_board col='plan' and closed=false`）非 0 时禁止直出新卡**，
除非 P0（`importance≥5 且 urgency≥5`）或用户主动给思路；派单回执必须列 backlog 计数。

## 五、通用红线

- 禁重启四容器（`zhishu-mem-app` / `panel` / `pg` / `qdrant`）。
- 含中文源码**禁用 PowerShell 读写**（编码损坏文件名）。
- 密钥/口令一律掩码，只写「在哪个加密库/哪张表」。
- 产物落 `D:/temp/ai/dsh-zhishu-memory/`，勿落项目工作树。
- 历史卡不回溯批量补写；禁止一条 UPDATE 改多卡。

## 六、任务卡模板 v1 必填键（11）

`role_prerequisite` · `background` · `goal` · `steps` · `clues` · `constraints` ·
`acceptance` · `deliverables` · `writeback` · `reply_format` · `handoff_script`(≥400 字)

面板认领弹窗**只渲染 `brief.handoff_script`**，缺它则内容稀薄——故 `handoff_script` 是面板依赖键。
