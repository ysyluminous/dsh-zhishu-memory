# mem 连夜自我迭代·执行方案与状态（2026-12-07 凌晨）

> 依据：`docs/review/mem-value-mining-20261206.md`（高价值内容挖掘报告）+ 账号主批准「连夜深挖」。

## 1. 目标（按 ROI）

1. **垃圾会话候选报告**——只出报告与候选，**不删**（待批准）。
2. **关联缺口候选**——找出「共现多次但无边」的高价值主题对，只出候选。
3. **缺摘要补摘要**——给无/短摘要的 conv 补 `mem.extract(kind='summary')`。
4. **全库事实/实体抽取**——增量把 conv 送入 `agent_job` 管线（带证据与置信度）。

## 2. 增量状态怎么记（方便续跑）

表 `mem.self_iter_job`：`watermark`（增量水位）+ `total/done/failed/tokens_used/state/last_run_at/last_error/report_path`。
- 每批只推进 `watermark`，随时可中断续跑；
- 过程写 `mem.self_iter_log`；候选写 `mem.self_iter_candidate`（**只提候选，绝不自动删改**）。

执行器：`tools/self_iterate.py`
```
python tools/self_iterate.py --all --loop --interval 900 --max-minutes 480 --batches 1
```
当前实例正在运行（8 小时上限，15 分钟一轮，每轮每 job 一批）。

## 3. 进度快照

（值守 automation 每小时追加到 `docs/review/self-iter-watch-20261207.md`）

## 4. 决策表（待账号主拍板，AI 不擅自处理）

| # | 决策 | 选项 | 建议 |
|---|---|---|---|
| D1 | 垃圾会话是否删除 | A 全删 / B 只删「0 条消息」+「消息≤2 且摘要过短」/ C 先导出备份再删 | **B**（先处理最安全的两类，备份另说） |
| D2 | 关联缺口是否自动建边 | A 自动建 / B 只出候选人工过 / C 建高置信（共现≥5）其余人工 | **B**（避免噪声边） |
| D3 | 摘要补齐是否覆盖全部 conv | A 全量 / B 只补 message_count≥3 的 | **B**（空会话补不出东西） |
| D4 | 全库抽取范围 | A 全部 conv / B 只抽高价值（被引用/近期） | **B**（省 token，先出成果） |

## 5. 日志（双侧，便于复盘）

- **mem 侧**：`mem.agent_job`（每个 job 的状态机/证据/置信度）+ `mem.agent_llm_call`（每次 LLM 调用的 prompt/response/token/耗时）+ `mem.self_iter_log`。
- **local-ai 侧**：`launcher.usage_event`（每次 HTTP 调用：首 token/速度/stop reason/上下文/缓存/request_id）+ `message`（按 `usage_id` 精确关联）。
- 交叉：mem 调用统一带 `x-session: mem:aj-<job_id>`，可在 `/node/{id}/api` 按 session 反查每次模型调用。

## 6. 红线

- 不删除、不修改任何既有 mem 数据（只新增 extract/edge 候选与报告）。
- 不重启服务、不动 zhishu-local-ai 控制台配置。
- 需要拍板的一律进决策表，不自作主张。

## 7. 监督

- 已建 automation：**每小时**一次（系统最小粒度为 1 小时，做不到 30 分钟），检查卡顿/失败/异常并追加值守日志；有决策写 `mem.collab_task`。
- 循环自带 8 小时上限与 15 分钟轮次，不会失控。
