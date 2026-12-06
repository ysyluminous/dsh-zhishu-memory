# Agentic 管线 vs 旧 nightly 批处理 · 对照实验报告（2026-12-05）

父卡 t-20261205-56f0cd / 子卡 t-20261205-ba5dd2 ｜ 执行 ai_id=workbuddy

## 1. 指标定义（先行）
| 指标 | 定义 |
|---|---|
| 复核率 | review / 全部 job |
| 关联覆盖率 | 新管线：产出中带 entity_key 的抽取比例（设计目标 100%）；旧批处理同口径 |
| 证据覆盖率 | 执行步骤中带证据/结论的比例 |
| 事实准确率 | **人工抽检**（AI 不自判），见第 5 节抽检表 |
| 成本 | job token 合计 |

## 2. 样本集（20 条，冻结于 data/pipeline/experiment-samples.json）
| # | 类型 | source_id | 标题 | sha256(前12) |
|---|---|---|---|---|
| 1 | conversation | `mausbot:2671be3a-b37e-4cb5-b9e3-279257fab265` | mausbot: D:\code\yunxiao\ysy-new\build 这 | `befa12657d7e` |
| 2 | conversation | `mausbot:2fce87cd-14df-477b-bd93-2c9a0b5d5069` | mausbot: 你能帮我运行Comfy 跑视频工作流吗， 我现在看到工作流头大 | `f4f60c7f0487` |
| 3 | conversation | `mausbot:3ddeae4a-6ea6-4b1a-bcbf-7ec46186b630` | mausbot: 别的ai给的回答： 可以参考 我的思路是我大量从网上手动筛选信 | `f29d5e491e00` |
| 4 | conversation | `mausbot:429e938a-42de-4fcc-bcc9-3cde5f8d35fa` | mausbot: 第二个场景太丑了，先按照之前降低抽卡的 md 文档里面的方案， | `c75e650e645e` |
| 5 | conversation | `mausbot:5c7cdd61-f437-460d-94af-3e617dc9c212` | mausbot: 你和 DeepSeek HarnessGrok Bot Ope | `fcd36bdf8395` |
| 6 | conversation | `mausbot:5fb8c82c-6d94-4031-b0fa-30c817a2551d` | mausbot: http://ddns.mingzhang.cc:28810/ | `e63dcdd1fd9c` |
| 7 | conversation | `mausbot:65f077cb-db11-425e-b9ea-8f34f318429c` | mausbot: 你会修改clash 的链式代理吗，我想实现只有x网站走住宅ip | `f9339ce5bdf6` |
| 8 | conversation | `mausbot:6e88bef9-5098-43a9-a057-c2cb691b9bbc` | mausbot: 根据D:\code\yunxiao\x-creator\kno | `5474c9312e93` |
| 9 | conversation | `mausbot:a4225e2a-b762-4011-a602-04bd1b12edfa` | mausbot: 继续推进之前本地27b的任务 补充内容 下载地址 ，ninfe | `a84168e7d8e0` |
| 10 | conversation | `mausbot:cb25a5d9-904e-4907-942c-192c0a1df716` | mausbot: https://agentusecases.ai/ 我想爬去这 | `ad6e919f5e45` |
| 11 | conversation | `mausbot:f364201e-dc3b-4e29-a016-774e2b8f1c21` | mausbot: 主题有一处更正，你那三块按这个口径来，其余不变。 原话是「iK | `ce8917508922` |
| 12 | conversation | `opencode:ses_e2c790587ffem89eEMBfs2PSDr` | opencode: New session - 2026-11-13T06:10 | `4b2fe951e5bf` |
| 13 | conversation | `opencode:ses_e2c840c7bffeW33f9YrCjqkm7f` | opencode: New session - 2026-11-13T05:57 | `52a98d01ef44` |
| 14 | conversation | `opencode:ses_e2c842ec4ffe3wjvQ3cZDFN3y3` | opencode: New session - 2026-11-13T05:57 | `205e7270b6fc` |
| 15 | conversation | `opencode:ses_e2c8c5df9ffeSessgy9vCS3A82` | opencode: New session - 2026-11-13T05:48 | `9f4466cb6b03` |
| 16 | conversation | `opencode:ses_e2c8d07bcffe3xiw9CIo2UFLSf` | opencode: New session - 2026-11-13T05:48 | `95d9355c6442` |
| 17 | conversation | `opencode:ses_e2c922d82ffeCIe0QD5Di00tw5` | opencode: New session - 2026-11-13T05:42 | `f5d0de8eeebf` |
| 18 | doc | `AGENTS.md` | AGENTS.md · 任何 AI 工具从这里开始 | `febbb9181560` |
| 19 | doc | `INDEX.md` | INDEX.md · 四目录总索引 | `6d9e178593e4` |
| 20 | doc | `INIT.md` | INIT.md · 新机器 / 新工具接入 | `233bb3532b94` |

## 3. 结果对比
| 指标 | 新 Agentic 管线 | 旧 nightly 批处理 |
|---|---|---|
| 处理样本数 | 20 | 20（同一样本集） |
| 产出条数 | 38（extract） | 316（extract） |
| entity_key 覆盖率 | 100% | 0% |
| 证据覆盖率 | 100% | 0%（旧流程不产 evidence） |
| 关联步数 / 观察步数 | 33 / 25 | 0 / 0 |
| 复核率 | 60% | —（无复核态） |
| 平均置信度 | 0.78 | 未记录 |
| token 成本 | 18274 | 未记录 |

状态分布：{'done': 6, 'review': 12, 'failed': 2}

## 4. 结论与建议
- 新管线在**实体目录覆盖率、证据链、关联与观察合并**上结构性优于旧批处理（旧流程不产 entity_key/evidence/edge/obs）。
- 旧批处理胜在稳定、零复核态；新管线会主动把低置信/含糊内容转人工复核（复核率见上），这是设计而非缺陷，但当前复核率偏高，需调 threshold / prompt 引导。
- **结论：暂不切换默认路径**。理由：① 人工抽检尚未完成；② 复核率偏高；③ 出现 2 条「模型输出非合法 JSON」失败（doc 类长文）。按红线「未达标不切默认」，当前 mode=fallback（事件为主、批处理兜底），保留回滚。
- v1.1 调优项：planner 非法 JSON 重试/降级、review 阈值与 prompt 引导、长文分段规划。

## 5. 人工抽检表（验收人填）
抽样 ≥20%（建议 4~6 条），逐条核对「事实与原文一致 / 关联合理 / 证据可核」。

| # | source_id | 准确(✓/✗) | 关联(✓/✗) | 证据(✓/✗) | 备注 |
|---|---|---|---|---|---|
| 1 | `mausbot:2671be3a-b37e-4cb5-b9e3-279257fab265` |  |  |  |  |
| 2 | `mausbot:2fce87cd-14df-477b-bd93-2c9a0b5d5069` |  |  |  |  |
| 3 | `mausbot:3ddeae4a-6ea6-4b1a-bcbf-7ec46186b630` |  |  |  |  |
| 4 | `mausbot:429e938a-42de-4fcc-bcc9-3cde5f8d35fa` |  |  |  |  |
| 5 | `mausbot:5c7cdd61-f437-460d-94af-3e617dc9c212` |  |  |  |  |
| 6 | `mausbot:5fb8c82c-6d94-4031-b0fa-30c817a2551d` |  |  |  |  |

## 6. 回滚步骤（若建议切换）
1. `python tools/pipeline_switch_drill.py --set fallback`（事件为主、批处理兜底）；
2. 或 `--set nightly` 完全回到旧批处理；
3. 切换只改 data/pipeline/switch.json，不动代码与数据，可逆。

生成时间：2026-12-05T12:58:47.682162+00:00