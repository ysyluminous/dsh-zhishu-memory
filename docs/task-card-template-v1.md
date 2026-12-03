# 任务卡模板 v1（字段级规范）

> 目的：任何 AI 拿到一张卡，无需额外上下文即可低阻力、高质量完成；面板认领页直接呈现全部关键信息。
> 状态：v1 定稿 2026-12-03（用户拍板方向）；落地方式=应用层校验，不改表结构。

## 一、数据建模结论（为什么不需要加列）

- `mem.collab_task.brief` 已是 `jsonb`，天然支持任意字段扩展；现有键覆盖统计（149 张卡）：
  background 145、acceptance 143、do 101、dont 100、handoff_hint 86、constraints 107、references 80，
  而 **handoff_script 仅 7**、goal 35、clues 3——**问题不是表缺字段，而是键名不统一、必填项无人把关**。
- 因此遵循 TABLE_REUSE_FIRST：**不新增列、不加 PG CHECK**（避免 ALTER 生产表与写入路径风险）。
  采用「jsonb schema 规范 + 应用层校验脚本 + 派单/建卡前置校验」三件套；校验结果写入 mem.doc 报告，供治理追踪。
- 表头列已足够：id / state / want_ai / want_post / importance / urgency / roi_score / kind / parent_card / requirement。

## 二、字段级模板（brief JSON Schema）

### 必填键（11 项，缺失即「不合格」）

| 键 | 类型 | 要求 |
|---|---|---|
| `role_prerequisite` | string | 身份（post:xxx）+ 开工前动作：重开会话/拉规则记忆/读契约 `docs/org/collab-contract-v1.md`，确认 role 后再 claim |
| `background` | string | 背景与动机；线上问题写现象+时间；含来源锚点（卡/文档/日志） |
| `goal` | string | 一句话可验证目标（禁止"优化一下"这类不可验收表述） |
| `steps` | array[string] | 编号步骤，≥3 条；第 1 步固定为「读契约→认领核验（claim 冲突停手）→写 run_log claim(seq=1)」 |
| `clues` | array[string] | 线索/现状证据：仓库路径、库表、提交号、接口名、命令，带 文件:行号 |
| `constraints` | array[string] | 红线：禁重启容器、禁 force/reset、含中文源码禁用 PowerShell、密钥掩码、产物落位等 |
| `acceptance` | array[string] | 验收标准，可逐条勾选；必须含「交独立验收（reviewer，勿自验自结）」 |
| `deliverables` | array[string] | 交付物清单 + 落位（mem.doc 路径/D:/temp/ai/...） |
| `writeback` | array[string] | 写回四件套：collab_event finish + remember decision(anchor) + 状态 done+run_log finish + 产物落位 |
| `reply_format` | string | 回复格式：①产物位置 ②验证证据 ③留痕位置 ④缺口或副作用 |
| `handoff_script` | string | **面板依赖键**：完整可复制话术全文（≥400 字），须含上述全部要素原文；缺它面板只能显示兜底三段式 |
| `verify_tool` | string | **验证工具必填**（t-20261203-c11b38）：写明验证手段与凭据获取路径。浏览器类验收必须写 `ego-browser`（规则 `cloud/owner/20261202-cf6b0d0b`、`cloud/owner/20261203-ego-browser-mandatory.md`）；不可用则降级上报，**禁换工具** |

### 可选增强键（有则更好）

`priority`(P0/P1/P2) · `estimate`(分钟) · `deadline_window` · `risk_rollback` · `references`(array) · `waiting_on` · `roi_judged`

### 旧键兼容映射（重构时合并，不保留旧键）

`do→steps`、`dont/redlines→constraints`、`task→goal`、`handoff_brief→role_prerequisite+background`、`handoff_hint→reply_format`、`acceptance_check→acceptance`、`deliverable(s)→deliverables`、`scope_do/scope_not→steps/constraints`、`workflow→steps`、`evidence/clues→clues`、`reference_docs→references`、`type/priority→priority`。

## 三、面板依赖（重要）

`panel/src/pages/TaskCenter.jsx` 认领弹窗**只渲染 `brief.handoff_script`**（缺失时用拼接函数兜底三段式，故历史卡"内容很少"）。
本轮治理把 handoff_script 补全即可根本改善面板内容；后续增强（结构化分区渲染 background/steps/acceptance）作为二期卡。

## 四、校验脚本

`tools/task_card_validate.py`：
- 用法（dsh-zhishu-memory 容器内 `PYTHONPATH=/app`）：`python tools/task_card_validate.py --check <card_id>` 或 `--coverage`。
- `--check`：单卡输出缺失键/弱项（handoff_script 长度、steps 首条是否含认领、acceptance 是否含独立验收）。
- `--coverage`：全库必填键覆盖率 + 不合格卡清单，写 mem.doc review/task-card-coverage-<date>.md。
- 只读校验，不做批量更新。

## 五、落地流程（防批量事故）

1. 逐卡重构：一次只处理一张卡 → 读原 brief → 按映射重组 → `jsonb_set` 多键写入 → `task_run_log` progress 留痕 → 再下一张。
2. 每张重构后立即 `--check` 验证；**禁止一条 UPDATE 改多卡**。
3. 顺序：active 优先（escalated/blocked → dispatched → claimed → running → pending），done 历史卡二期按需。
4. 重构不改变卡片 state/归属；只动 brief（保持语义，不编造事实；拿不准的项标注「待补」并报告）。
5. 附带修复：`docs/org/collab-contract-v1.md` 实际缺失（全库 find 无果），需随治理补建，否则所有话术第一步落空。
