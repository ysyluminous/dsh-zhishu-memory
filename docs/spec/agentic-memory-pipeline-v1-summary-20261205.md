# Agentic 自维护记忆管线 · 汇总与收口（2026-12-05）

父卡：`t-20261205-56f0cd`｜子卡：A1 `t-20261205-f01c48`、A2 `t-20261205-9876c6`、A3 `t-20261205-ba5dd2`
执行：ai_id=workbuddy｜窗口：2026-12-05 → 2027-01-04（三阶段已提前完成）

## 一句话

dsh-zhishu-memory 已从「每晚固定提示词批处理」升级为「面板配置供应商后的事件驱动 Agentic 循环」：
新内容入队 → LLM 自主规划（工具白名单）→ 抽取/关联/观察写回（带证据与置信度）→ 低置信进人工复核；
旧 nightly 批处理保留为可切换 fallback。

## 三阶段交付

### A1 配置层（done）
- `app/apikey_crypto.py`：apiKey 静态加密（Fernet，`enc:v1:`；主密钥 env/`/data/secrets/apikey.key` 0600）。
- `app/llm_panel_source.py` + `llm_config.get_endpoint()` 第 3 档：面板默认端点（`mem.llm_vendor`/`llm_model`）。
- `org_supply`：api_key 加密入库 + 掩码出口 + `vendor_test` 连通测试 + 模型「默认」开关。
- `app/pipeline_config.py`：日预算/单 job 上限/合并窗口/复核阈值/attempts/工具白名单/增量水位列。
- 面板「组织与模型」新增「测连通」「默认」。
- 迁移：`2026-12-05-llm-vendor-apikey-encrypt.sql`（回填 3 行，明文置空）。
- 附带修复：`projects.py` 的 `ZHS_ROOT` 未配置不再 crash 整个服务。

### A2 管线核心（done）
- `mem.agent_job`（`2026-12-05-agent-job.sql` + `source_text` 快照补丁）。
- `app/agent_pipeline.py`：enqueue/plan_hash 去重、planner（LLM 自主规划 + 工具白名单）、executor（read_source/write_extract/link_graph/obs_act/verify_citation/request_review）、guard（置信度/attempts/预算/fail_code）、状态机 pending/running/review/done/failed。
- `tools/agent_job_runner.py`（--once/--loop/--dry-run）；`service.queue_add`、`tools/queue_ingest.py` 触发接入。
- `nightly_runner` 开关（event/nightly/fallback）+ `tools/pipeline_switch_drill.py`。
- `mem.entity_register_suggestion`（未登记类型 → 登记建议，不擅自扩类型）。
- 单测：`tests/test_agent_pipeline.py` 13 项。

### A3 面板与验证（done）
- `app/agent_jobs_api.py` + 面板「智能体队列」页：四态 + 统计 + 重试/跳过/接管（审计入 `mem.collab_event`）。
- 对照实验：`tools/agent_experiment.py` + 报告 `docs/review/agentic-vs-batch-20261205.md`（20 条冻结样本）。

## 验收对照（父卡 acceptance a~i）

| 项 | 结论 | 证据 |
|---|---|---|
| a) spec 冻结入库 | ✅ | `docs/spec/agentic-memory-pipeline-v1-freeze-20261205.md` |
| b) A1~A3 完成 | ✅ | 三卡均 done |
| c) 最小闭环可复现 | ✅ | queue_item `demo-a2-e2e-3` → job `aj-32876b3e835eaca8a9a1` done；extract(fact/decision/summary)+edge(derives/refs)+observation，均在 job.evidence |
| d) 对照实验报告 | ✅（人工抽检待验收人） | `docs/review/agentic-vs-batch-20261205.md` |
| e) nightly 开关回滚预案 | ✅ | 演练记录 `/data/pipeline/switch-drill.json`；报告第 6 节回滚 |
| f) 面板队列页可运营 | ✅ | 三项动作实测通过 + 审计 3 条 |
| g) 汇总 doc + 父卡 done | ✅ | 本文件 |
| h) 关联均标注 entity_key 且在 registry | ✅ | extract.coverage.entity_key；link_graph 强制校验 registry |
| i) 至少 1 条登记建议 | ✅ | `xnew.pipeline_metric` 等 3 条，未写 extract |

## 对照实验要点（20 条）

- 新管线：38 条 extract，entity_key 覆盖 100%，证据覆盖 100%，关联 33 步/观察 25 步，平均置信度 0.78，token 18,274。
- 旧批处理（同批 queue_item 的既有 extract）：316 条，entity_key 覆盖 0%，无 evidence/edge/obs。
- 状态：done 6 / review 12 / failed 2；复核率 60%。
- **结论：暂不切换默认路径**（人工抽检未完成 + 复核率偏高 + 2 条非法 JSON 失败）。当前 `mode=fallback`。

## 风险与 v1.1 backlog

1. planner 长文偶发「模型输出非合法 JSON」→ 需重试/降级（规则档或分段规划）。
2. 复核率偏高（60%）→ 调 review 阈值 / prompt 引导「非必要不 request_review」。
3. CMS 章节/资源样本不可用（status=excluded 且 summary 只有文件名）→ 下一轮纳入文档类样本。
4. Opinion 置信度演化（spec 非目标）→ v1.1。
5. 明文 API key 已清零，但历史会话内容中残留 `sk-*` 字样（非本次泄漏）→ 建议单独治理。

## 回滚

1. `python tools/pipeline_switch_drill.py --set fallback`（事件为主、批处理兜底）或 `--set nightly`（全回旧批处理）。
2. 只改 `/data/pipeline/switch.json`，不动代码与数据，可逆。
3. 库结构回滚脚本：`migrations/*-rollback.sql`（agent_job / source_text / entity_register_suggestion / llm-vendor-apikey-encrypt）。
