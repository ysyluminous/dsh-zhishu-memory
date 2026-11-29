# 记忆检索飞轮（2026-11-19 设计）

## 现状问题

`gate` 原来把 `mem.doc` 和 `mem.conv` 放在同一个召回池里，按一个绝对/相对分数下限过滤：

- 会话分数通常比文档高，容易把结构化记忆挤掉；
- `_GATE_MIN_SCORE` 默认 2.0 是按旧分数尺度定的，新检索分数多在 0.3–1.2，导致大量 `count=0`；
- 规则/红线已单独注入，但普通决策、事实、文档没有“先于会话”的层；
- 文档没有稳定的 project/topic 元数据，无法按当前项目筛选。

## 目标分层

1. **L0 规则/红线**：`rule` / `redline`，已批准就无条件注入，优先级最高；不依赖 query。
2. **L1 结构化记忆**：`decision` / `postmortem` / `artifact` / `belief` / `metric` / `event` 文档；按 kind 权重、项目/主题元数据、时间衰减排序；先于会话。
3. **L2 历史会话兜底**：只有 L1 不足（<2 条）时才查 `mem.conv`；返回 session/seq/anchor，明确标记 `conversation_fallback`。
4. **L3 抽取回写**：用了 L2 的轮次，AI 必须把结论写成 `decision`；可复用的写成 `rule/redline`；带 anchor。下一轮 L1 就能命中，形成飞轮。

## 元数据

- 规则：`rules.jsonl` 已有 `project/topics/priority/pinned`。
- 普通文档：短期用 `mem.edge` 的 topic 实体 + path 前缀；中期给 `mem.doc` 加 `project/topics` 摘要（或 sidecar），`remember` 写入。
- 查询侧：`_projects.match(q)` 得到 project；规则按 project 排序，文档按 topic 命中加权；没有 project 命中时不强行过滤，避免漏召回。

## 指标（必须可观测）

- `recall_mode`：`structured` / `conversation_fallback` / `rules_only` / `empty`
- `structured_rate`：L1 命中的轮次占比
- `fallback_rate`：L2 兜底轮次占比（应逐周下降）
- `extraction_rate`：fallback 后写入 decision/rule 的比例
- `rule_reuse`：规则被 gate 注入后被引用/反馈的次数

## 本轮已实现的 v1

- `_KIND_WEIGHT` 增加 `redline/rule/postmortem`；
- `select_recall` 先选结构化文档，文档不足 2 条才用会话兜底；
- 文档/会话分数下限分开计算，避免会话挤掉文档；
- `gate` 返回 `recall_mode / fallback_used / extract_hint`；
- 规则命中时不再塞历史会话（规则优先）。

## 下一轮

1. 给普通文档补 project/topics 元数据（sidecar 或列），gate 按 project 过滤/加权。
2. ~~对 fallback 轮次做"抽取回写"检查：没有 decision/rule 的，gate 在下一轮提示。~~
   **已实现（2026-11-20）**：`mem.gate_log` 加 `recall_mode` 列（migration: `2026-11-20-gate-log-recall-mode.sql`，
   配 rollback）；`service._stale_writeback()` 找「最近 36h 内用了会话兜底且之后没有
   decision/rule/redline/postmortem 写回」的轮次（排除该轮 hit_ids 防 core touch 污染、
   排除 rejected/ 路径防"被拒写入清账"）；gate 返回体新增 `stale_writeback` 布尔，
   `extract_hint` 点名欠账轮次（query≈/时间），带兜底本轮时双提示拼接。
   端到端验证：欠账提示出现→被拒不清账→通过清账，三轮全过。
   **连带修复**：本地快照库 `mem.gate_log_id_seq`（落后 850）、`mem.live_event_id_seq`
   （落后 75,574）——快照恢复后序列没对齐，此前这两个表的写入一直在静默失败
   （`_gate_log` best-effort 吞错所以 gate 不报错，但日志全丢）。已 setval 对齐。
3. 用 `mcp-audit.jsonl` + `gate_log` 统计 structured/fallback 比例，按周看飞轮是否变好。
4. 会话摘要只在 L2 命中时生成，生成结果写 `decision`，不直接进规则；规则要再过 `review`/`rule_set`。
