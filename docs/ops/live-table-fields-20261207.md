# 活表字段说明：prompt_template（recipe）+ agent_job（活表）

> 卡：`t-20261207-1481f3`（活表 R1）· 迁移：`migrations/2026-12-07-live-table-recipe-job.sql`（回滚同名 `-rollback.sql`）· 落地：2026-12-07 本机 41023 实跑
>
> 结论：**不新建表**（TABLE_REUSE_FIRST）。`mem.prompt_template` 已是准 recipe（template/model/output_schema/version 齐全），`mem.agent_job` 已是准活表（source/kind/state/hash/attempts/cost/evidence 齐全），本轮只补「recipe 的执行参数」和「job 的归属 + 产物指针」，两张表配合即可做到「配一个 prompt/model 就自己跑」。

---

## 一、两表分工

| 表 | 角色 | 一句话 |
|---|---|---|
| `mem.prompt_template` | **recipe（配方）** | 一个 key+version 描述「选什么、怎么选、用哪个岗位/模型、多大批、重试几次、产物落哪」 |
| `mem.agent_job` | **活表（执行台账）** | 每一行是一次物化出来的待办/在办任务，记录归属哪个 recipe、哪一批、用哪个模型、产物指针、进度 |

数据流：`prompt_template.selector_sql` 选出目标行 → 按 `batch_size / concurrency` 物化出若干 `agent_job`（带 `recipe_key` + `batch_id` + `source_hash`）→ 执行时写 `model / output_ref / progress` → 失败按 `retry_max` 重试。唯一键保证「同一份源 + 同一 recipe + 同一 hash 只物化一次」（幂等增量）。

---

## 二、`mem.prompt_template` 新增 6 列（recipe 执行参数）

已有列：`key / version / source_type / title / description / template / output_schema / model / temperature / enabled / created_at`。

| 列 | 类型 / 默认 | 拥有者（谁写） | 用法 |
|---|---|---|---|
| `selector_sql` | `text`，可空 | 配 recipe 的人（人工/编排工具） | 选材 SQL：从活表/实体挑本批要处理的行，返回 id 列表。空=由调度按 `source_type` 决定 |
| `agent_post` | `text`，可空，约束 `auditor/worker/scout/batch` | 配 recipe 的人 | 该 recipe 绑定哪个岗位执行；空=不限 |
| `batch_size` | `integer not null default 20` | 配 recipe 的人 | 每批物化条数 |
| `concurrency` | `integer not null default 1` | 配 recipe 的人 | 并发度（同时跑几个 job） |
| `output_target` | `text`，可空 | 配 recipe 的人 | 产物落点口径（表/字段/路径）；空=由调度决定 |
| `retry_max` | `integer not null default 2` | 配 recipe 的人 | 单项失败重试上限 |

- `agent_post` 有取值约束 `prompt_template_agent_post_ck`：`null or in ('auditor','worker','scout','batch')`，旧数据为 null 不受影响。
- 数值列带默认：旧 recipe 补列后自动取 `20 / 1 / 2`，不破坏既有行；文本列保持可空（旧数据 allowed 为空）。

## 三、`mem.agent_job` 新增 5 列（归属与产物）

已有列：`id / user_id / source_type / source_id / kind / state / priority / plan / plan_hash / source_hash / confidence / tokens / cost / attempts / evidence / fail_code / fail_msg / claimed_at / started_at / finished_at / created_at / updated_at / source_text`。

| 列 | 类型 / 默认 | 拥有者（谁写） | 用法 |
|---|---|---|---|
| `recipe_key` | `text`，可空 | 调度（物化 job 时） | 归属 recipe，对应 `prompt_template.key`（逻辑关联，非硬 FK，允许历史 job 为空） |
| `batch_id` | `text`，可空 | 调度（物化 job 时） | 同一轮物化的批次标识，便于按批复盘/回滚 |
| `model` | `text`，可空 | 执行器（跑 job 时） | 本 job 实际使用的模型（可与 recipe 的默认 `model` 不同） |
| `output_ref` | `text`，可空 | 执行器（跑 job 时） | 产物指针：行/文件/表记录的定位 |
| `progress` | `jsonb not null default '{}'` | 执行器 | 执行进度结构化数据（步数/阶段/百分比等由执行侧约定） |

- 文本列可空：历史 145 条 job 补列后为 null，不回填、不拦截。
- `progress` 非空带默认 `{}`，旧行自动取空对象，读路径无需判空。

## 四、幂等唯一键（防重复物化）

- 约束：`agent_job_recipe_dedup_uniq` = `unique (source_type, source_id, recipe_key, source_hash)`。
- 建前已查重：`select source_type,source_id,recipe_key,source_hash,count(*) ... having count(*)>1` → **0 重复**（145 行，source_hash 无空），故建完整唯一约束（未改部分索引方案）。
- 语义：同一份源（`source_type/source_id`）+ 同一 `recipe_key` + 同一内容 `source_hash` 只允许一行 → 重复物化被数据库直接拒。
- 注意：`recipe_key` 为 `NULL` 的历史行按 Postgres 默认「NULL 各自不同」不参与去重，不会回拦旧数据；要参与去重必须显式写 `recipe_key`。
- 与旧唯一索引 `agent_job_dedup_idx (user_id, source_type, source_id, plan_hash)` 并存，互不冲突（作用维度不同）。

## 五、索引

| 索引 | 列 | 用途 |
|---|---|---|
| `agent_job_state_priority_idx` | `(state, priority)` | 按状态+优先级拉待办 |
| `agent_job_recipe_state_idx` | `(recipe_key, state)` | 按 recipe 看各状态分布 |
| `agent_job_claimed_at_idx` | `(claimed_at)` | 认领超时/心跳回收扫描 |

## 六、幂等与回滚

- 迁移全程 `add column if not exists` + `create index if not exists` + `do $$ ... pg_constraint` 判存在，可重复执行。
- 本机 41023 连跑两次（再连续两次）：列签名 `md5` 恒为 `79fb74947356911708a07bab25373334`，行数恒 145，无报错。
- 回滚：`migrations/2026-12-07-live-table-recipe-job-rollback.sql`，先拆索引/唯一约束/取值约束再拆列；已在本机事务内跑通并 `ROLLBACK` 验证，列齐全保留（未真删）。
- `install/init.sql` 同步：`prompt_template` 的 `CREATE TABLE` 补 6 列；`agent_job` 整表（含本轮 5 列 + `source_text`）追加进 base 快照末尾，便于全新安装直接得到完整结构。

## 七、边界

- 本轮**不改 app/ 代码**（调度执行逻辑属 R2）。
- 不动 `mem.collab_task` / `mem.rsi_plan` / 其它表。
- 列语义只增不改：既有列定义、既有唯一索引 `agent_job_dedup_idx`、`state` 取值约束均保持原样。
