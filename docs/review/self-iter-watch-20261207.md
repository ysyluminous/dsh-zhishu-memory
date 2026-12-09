# mem 连夜自我迭代·值守日志（2026-12-07）

> 只读监督：只记录，不删改 mem 数据，不重启服务，不动 zhishu-local-ai 控制台。
> 执行器命令：`python tools/self_iterate.py --all --loop --interval 900 --max-minutes 480 --batches 1`

## 值守 #1 · 2026-12-07 00:01 (GMT+8) / 2026-12-06 16:01 UTC

**结论：整体健康，无卡顿、无失败激增。有 1 项待账号主拍板（候选积压），已写 collab_task。**

### 各 job 进度（mem.self_iter_job）

| job | state | done/total | 进度 | 空闲时长 | tokens | last_error |
|---|---|---|---|---|---|---|
| cleanup_report | running | 1350/3580 | 37.7% | 2m14s | 0 | 空 |
| summarize_missing | running | 65/— | — | 2m14s | 39758 | 空 |
| extract_facts | running | 30/— | — | 2m14s | 0 | 空 |
| relation_gap | **done** | 50/— | 完成 | 1h13m | 0 | ⚠️ 有残留（见下） |

- 三个 running job 的 `last_run_at` 均为 15:58:53~54 UTC，距今约 2 分钟，远低于 40 分钟阈值，**无卡顿**；当前处于 15 分钟轮次间隔中，属正常。
- 日志尾部 12 条全部 `info`，最近一批：cleanup_report「扫描 200 条，新增候选 1 条」、summarize_missing「本批 10 成功 10 失败 0 token≈0」、extract_facts「本批 4 成功 4 失败 0」。**无 error/warn**。

### 异常核查

1. **relation_gap 的 last_error 非空**：`ValueError: not enough values to unpack (expected 2, got 1)`。
   - 但 `state=done`，且日志显示 14:47:41 已产出「共现对 5198，候选 795，本批新增 50，累计 50」，报告已落 `docs/review/mem-relation-gap-20261207.md`。
   - 判定：**job 已正常完成，last_error 是收尾时的残留字段**，不影响结果；建议后续版本在 job 成功收尾时清空 last_error（仅建议，未改代码）。

2. **agent_job 历史失败**：全量 74 条中 29 条 failed（23 条 HTTP 503 / 3 条超时 / 2 条 JSON 非法 / 1 条人工跳过）。
   - 近 2 小时 failed = **0**；近 24 小时 26 条。判定：属外部 local-ai 服务波动期的历史遗留，**当前无新增失败**，不构成激增。

3. **候选积压（需拍板）**：`mem.self_iter_candidate` 已累积 **336 条 proposed**——cleanup_report 286 条（垃圾会话候选）、relation_gap 50 条（关联缺口候选）。均**只提候选、未删改**，等账号主在 D1/D2 中拍板。已写 `mem.collab_task`。

### 产出侧（近 6 小时）

- mem.extract 新增 70 条，其中 kind=summary 32 条（对应 summarize_missing 补摘要）。
- mem.agent_job 新增 17 条：done 8 / review 9 / failed 0。

### 待拍板

- 见 `mem.collab_task` 新增决策卡（候选是否处理 / 关联缺口是否建边），AI 未自作主张。

## 值守 #2 · 2026-12-07 01:01 (GMT+8) / 2026-12-06 17:01 UTC

**结论：整体健康，无卡顿、无失败激增、双后端在线。候选积压 336 条仍待账号主拍板（沿用决策卡 ct-20261207-selfiter-01），本次无新增待拍板项。**

### 各 job 进度（mem.self_iter_job）

| job | state | done/total | 进度 | 空闲时长 | tokens | last_error |
|---|---|---|---|---|---|---|
| cleanup_report | running | 1950/3586 | 54.4% | 14m30s | 0 | 空 |
| summarize_missing | running | 95/— | — | 14m30s | 39758 | 空 |
| extract_facts | running | 42/— | — | 14m30s | 0 | 空 |
| relation_gap | **done** | 50/— | 完成 | 2h13m | 0 | ⚠️ 残留（同 #1） |

- 三个 running job 的 `last_run_at` 均为 16:46:37~38 UTC，距今约 14 分半，处于 15 分钟轮次间隔内，**无卡顿**。
- 进度较 #1 推进：cleanup_report 1350→1950（+600）、summarize_missing 65→95（+30）、extract_facts 30→42（+12）。
- 日志尾部 12 条全部 `info`：cleanup_report「扫描 200 条，新增候选 0 条」、summarize_missing「本批 10 成功 10 失败 0」、extract_facts「本批 4 成功 4 失败 0」。**无 error/warn**。

### 异常核查

1. **relation_gap 的 last_error 残留**（`ValueError: not enough values to unpack`）：与 #1 相同，job 已 done 且报告已出，不影响结果，仍建议后续版本收尾时清空。
2. **watchdog 日志近 13 分钟无新条目**（最新 16:48:08「pi-a 完成 t-10」）：但 `mem.agent_heartbeat` 中 watchdog 心跳为 17:00:02、status=guarding，判定 watchdog 进程存活，日志仅在有事件（任务完成/控制台拉起）时记录，**非停机**。
3. **失败任务**：近 2h failed=0，近 24h 26 条（历史外部 503 遗留），**无新增失败**。
4. **候选**：总量 336 条全部 proposed（cleanup_report 286 + relation_gap 50），近 2h 新增 89 条、近 6h 新增 336 条（即本轮迭代产生）。**未做任何删改**，等账号主在 ct-20261207-selfiter-01 中拍板。
5. **产出侧**：近 6h `agent_job` 新增 25 条（done 16 / review 9 / failed 0）。

### 待拍板

- 沿用 #1 已建决策卡 `ct-20261207-selfiter-01`（336 条候选：垃圾会话删不删 / 关联缺口建不建边），本次无新增。

## 值守 #3 · 2026-12-07 02:00 (GMT+8) / 2026-12-06 18:00 UTC

**结论：整体健康，无卡顿、无失败激增、双后端在线。候选积压增至 379 条仍待账号主拍板（沿用决策卡 ct-20261207-selfiter-01），本次无新增待拍板项。**

### 各 job 进度（mem.self_iter_job）

| job | state | done/total | 进度 | 空闲时长 | tokens | last_error |
|---|---|---|---|---|---|---|
| cleanup_report | running | 2750/3586 | 76.7% | ~13m | 0 | 空 |
| summarize_missing | running | 135/— | — | ~13m | 39758 | 空 |
| extract_facts | running | 58/— | — | ~13m | 0 | 空 |
| relation_gap | **done** | 50/— | 完成 | 3h13m | 0 | ⚠️ 残留（同 #1/#2） |

- 三个 running job 的 `last_run_at` 均为 17:47:00 UTC，距今约 13 分钟，处于 15 分钟轮次间隔内，**无卡顿**。
- 进度较 #2 推进：cleanup_report 1950→2750（+800）、summarize_missing 95→135（+40）、extract_facts 42→58（+16）。
- 日志尾部 12 条全部 `info`：cleanup_report「扫描 200 条，新增候选 0 条」、summarize_missing「本批 10 成功 10 失败 0」、extract_facts「本批 4 成功 4 失败 0」。**无 error/warn**。

### 异常核查

1. **relation_gap 的 last_error 残留**（`ValueError: not enough values to unpack`）：与 #1/#2 相同，job 已 done 且报告已出，不影响结果，仍建议后续版本收尾时清空。
2. **watchdog 日志记录了一次控制台停机（已自愈）**：16:40:49「控制台停机，已拉起 pid=None」（首次拉起失败）→ 16:41:55「已拉起 pid=61324」（成功）。当前探测 `http://127.0.0.1:5173/api/backend` = **200**，控制台在线，**非当前风险**，仅作记录。watchdog 心跳 17:59:53、status=guarding，进程存活。
3. **失败任务**：近 2h failed=0，无新增失败。
4. **候选**：总量 **379** 条全部 proposed（cleanup_report **329** + relation_gap **50**），较 #2 的 336 增加 43 条——系 cleanup_report 持续扫描过程中新发现的垃圾会话候选（属正常累积，job 仍在跑）。**未做任何删改**，等账号主在 ct-20261207-selfiter-01 中拍板。
5. **产出侧**：`mem.agent_task` 全部 done（10 条），无 pending/running；`mem.agent_heartbeat` pi-a / pi-b = idle、watchdog = guarding，心跳均在 1 分钟内。
6. **双后端**：5173=200、8090=200，均在线。

### 待拍板

- 沿用 #1 已建决策卡 `ct-20261207-selfiter-01`（候选处理：垃圾会话删不删 / 关联缺口建不建边）。候选量已增至 379 条，卡片范围仍适用；本次无新增拍板项，AI 未自作主张。

## 值守 #4 · 2026-12-07 03:01 (GMT+8) / 2026-12-06 19:01 UTC

**结论：整体健康，无卡顿、无失败激增、双后端在线。cleanup_report 已跑到 99.0%（3550/3586，剩 36 条）。候选积压增至 640 条仍待账号主拍板（沿用决策卡 ct-20261207-selfiter-01），本次无新增待拍板项。**

### 各 job 进度（mem.self_iter_job）

| job | state | done/total | 进度 | 空闲时长 | tokens | last_error |
|---|---|---|---|---|---|---|
| cleanup_report | running | 3550/3586 | 99.0% | ~14m | 0 | 空 |
| summarize_missing | running | 175/— | — | ~14m | 66469 | 空 |
| extract_facts | running | 74/— | — | ~12m | 0 | 空 |
| relation_gap | **done** | 50/— | 完成 | 4h13m | 0 | ⚠️ 残留（同 #1~#3） |

- 三个 running job 的 `last_run_at` 为 18:47:00~18:49:13 UTC，距今 12~14 分钟，处于 15 分钟轮次间隔内，**无卡顿**。
- 进度较 #3 推进：cleanup_report 2750→3550（+800，逼近收尾，剩 36 条）、summarize_missing 135→175（+40，token 39758→66469）、extract_facts 58→74（+16）。
- 日志尾部 12 条全部 `info`：cleanup_report「扫描 200 条，新增候选 100 条」（18:47）、summarize_missing「本批 10 成功 10 失败 0 token≈26711」、extract_facts「本批 4 成功 4 失败 0」。**无 error/warn**。

### 异常核查

1. **relation_gap 的 last_error 残留**（`ValueError: not enough values to unpack`）：与 #1~#3 相同，job 已 done 且报告已出，不影响结果，仍建议后续版本收尾时清空。
2. **watchdog 日志**：最新 16:48:08「pi-a 完成 t-10」；16:41:55 控制台停机拉起成功（pid=61324）后无新增停机事件。当前 5173=200，**非风险**。watchdog 心跳 19:00:48、status=guarding，进程存活。
3. **失败任务**：近 2h error/warn = **0**；`mem.agent_task` 10 条全部 done，无 pending/running。**无新增失败**。
4. **候选**：总量 **640** 条全部 proposed（cleanup_report **590** + relation_gap **50**），较 #3 的 379 增加 261 条——系 cleanup_report 本轮高频扫描发现（单批「新增候选 100 条」），属正常累积，job 仍在跑。**未做任何删改**，等账号主在 ct-20261207-selfiter-01 中拍板。候选原因集中在「0 条消息 / 标题疑似测试 / 消息≤2 且摘要过短」等垃圾会话特征，关联缺口类仅 50 条。
5. **心跳**：`mem.agent_heartbeat` pi-a（19:00:53 idle）、pi-b（19:01:03 idle）、watchdog（19:00:48 guarding），均在 1 分钟内。
6. **双后端**：5173=200、8090=200，均在线。

### 待拍板

- 沿用 #1 已建决策卡 `ct-20261207-selfiter-01`（候选处理：垃圾会话删不删 / 关联缺口建不建边）。候选量已增至 640 条，卡片范围仍适用；本次无新增拍板项，AI 未自作主张、未动数据。

## 值守 #5 · 2026-12-07 04:00 (GMT+8) / 2026-12-06 20:00 UTC

**结论：整体健康，无卡顿、无失败激增、双后端在线。cleanup_report 本轮扫描已完成（done，3580/3586，failed=0），候选累积至 655 条，已新建刷新决策卡 `ct-20261207-selfiter-02`。**

### 各 job 进度（mem.self_iter_job）

| job | state | done/total | 进度 | 空闲时长 | tokens | last_error |
|---|---|---|---|---|---|---|
| cleanup_report | **done** | 3580/3586 | 完成 | 55m（已收尾） | 0 | 空 |
| summarize_missing | running | 205/— | — | ~17m | 247318 | 空 |
| extract_facts | running | 86/— | — | ~11m | 0 | 空 |
| relation_gap | **done** | 50/— | 完成 | 5h13m | 0 | ⚠️ 残留（同 #1~#4） |

- **cleanup_report 已 done**：日志 19:05:28「扫描完成，累计候选 605 条，报告已出」，本批扫描 30 条新增 15 条。3586 中 done 3580、failed 0（剩 6 条为跳过/不适用）。
- 两个 running job 的 `last_run_at` 为 19:43:35 / 19:49:15 UTC，距今 17m / 11m。summarize_missing 17 分钟略超 15 分钟轮次，但历史间隔为 17~21 分钟（18:47→19:05→19:26→19:43），属正常节奏，**无卡顿**。
- 进度较 #4 推进：summarize_missing 175→205（+30，token 66469→247318）、extract_facts 74→86（+12）。
- 日志尾部 12 条全部 `info`：summarize_missing「本批 10 成功 10 失败 0 token≈97165」、extract_facts「本批 4 成功 4 失败 0」、cleanup_report「扫描完成…」。**无 error/warn**。

### 异常核查

1. **relation_gap 的 last_error 残留**（`ValueError: not enough values to unpack`）：与 #1~#4 相同，job 已 done 且报告已出，不影响结果，仍建议后续版本收尾时清空。
2. **watchdog 日志**：最新 16:48:08「pi-a 完成 t-10」，此后无新增事件（约 3h12m），但 `mem.agent_heartbeat` watchdog=guarding（20:00:31 UTC），进程存活；日志仅在有事件时记录，**非停机**。
3. **失败任务**：近 2h 日志无 error/warn；`mem.agent_task` 10 条全部 done，无 pending/running。**无新增失败**。
4. **候选**：总量 **655** 条全部 proposed（cleanup_report **605** + relation_gap **50**），较 #4 的 640 增加 15 条（cleanup_report 收尾批新增）。**未做任何删改**。
5. **心跳**：pi-a（20:01:00 UTC idle）、pi-b（20:00:39 UTC idle）、watchdog（20:00:31 UTC guarding），均在 1 分钟内。
6. **双后端**：5173=200、8090=200，均在线。

### 待拍板

- **新增刷新决策卡 `ct-20261207-selfiter-02`**（parent_card=ct-20261207-selfiter-01）：因 cleanup_report 已 done、候选量从 336 增至 655，原卡数量过期，本卡刷新范围待账号主拍板（A 建议：只删两类垃圾会话 + 关联缺口只出候选不自动建边）。AI 未自作主张、未动数据。

## 值守 #6 · 2026-12-07 05:00 (GMT+8) / 2026-12-06 21:00 UTC

**结论：整体健康，无卡顿、无失败激增、双后端在线、心跳正常。cleanup_report 与 relation_gap 均 done；summarize_missing / extract_facts 正常推进。候选积压 655 条仍全部 proposed，沿用决策卡 ct-20261207-selfiter-02，本次无新增拍板项。**

### 各 job 进度（mem.self_iter_job）

| job | state | done/total | 进度 | 空闲时长 | tokens | last_error |
|---|---|---|---|---|---|---|
| cleanup_report | **done** | 3580/3586 | 完成 | 5h55m（已收尾） | 0 | 空 |
| relation_gap | **done** | 50/— | 完成 | 6h13m | 0 | ⚠️ 残留（同 #1~#5） |
| summarize_missing | running | 235/— | — | ~10m | 423666 | 空 |
| extract_facts | running | 98/— | — | ~9m | 0 | 空 |

- 两个 running job 的 `last_run_at` 为 20:52:27 / 20:53:38 UTC，距今 9~10 分钟，处于 15 分钟轮次间隔内，**无卡顿**。
- 进度较 #5 推进：summarize_missing 205→235（+30，token 247318→423666）、extract_facts 86→98（+12）。
- 日志尾部 12 条全部 `info`：summarize_missing「本批 10 成功 10 失败 0 token≈15698」、extract_facts「本批 4 成功 4 失败 0」，最近 2 小时无任何 error/warn。

### 异常核查

1. **relation_gap 的 last_error 残留**（`ValueError: not enough values to unpack`）：与 #1~#5 相同，job 已 done 且报告已出，不影响结果，仍建议后续版本收尾时清空。
2. **watchdog 日志**：最新 16:48:08「pi-a 完成 t-10」，此后无新增事件（约 4h12m）；`mem.agent_heartbeat` watchdog=guarding（21:01:24 UTC），进程存活。日志仅在有事件时记录，**非停机**。16:40:49→16:41:55 的控制台停机已自愈，当前 5173=200。
3. **失败任务**：近 2h failed=0；近 24h 26 条（历史外部 503 遗留）。`mem.agent_task` 10 条全部 done，无 pending/running。
4. **候选**：总量 **655** 条全部 proposed（cleanup_report **605** + relation_gap **50**），与 #5 持平（cleanup_report 已 done，不再新增）。**未做任何删改**。垃圾会话类原因集中在「0 条消息 273」「标题疑似测试/空 103」「0 条消息;标题疑似测试/空 91」等；关联缺口类均为「共现 N 次但无 related/derives 边」（共现 5~19 次）。
5. **心跳**：pi-a（21:01:36 UTC idle）、pi-b（21:01:16 UTC idle）、watchdog（21:01:24 UTC guarding），均在 1 分钟内。
6. **双后端**：5173=200、8090=200，均在线。
7. **产出侧**：近 6h `mem.extract` 新增 224 条、近 2h 新增 157 条；近 6h `mem.agent_job` 新增 40 条（done 27 / review 13 / failed 0）。

### 待拍板

- 沿用 #5 已建决策卡 `ct-20261207-selfiter-02`（655 条候选：垃圾会话是否删 + 关联缺口是否建边，A 建议只删两类垃圾会话、关联缺口不自动建边）。本次候选量与卡片一致，无新增拍板项，AI 未自作主张、未动数据。

## 值守 #7 · 2026-12-07 06:00 (GMT+8) / 2026-12-06 22:00 UTC

**结论：整体健康，无卡顿、无失败激增、双后端在线、心跳正常。cleanup_report 与 relation_gap 均 done；summarize_missing / extract_facts 正常推进。候选积压 655 条仍全部 proposed，沿用决策卡 ct-20261207-selfiter-02，本次无新增拍板项。**

### 各 job 进度（mem.self_iter_job）

| job | state | done/total | 进度 | 空闲时长 | tokens | last_error |
|---|---|---|---|---|---|---|
| cleanup_report | **done** | 3580/3586 | 完成 | 6h55m（已收尾） | 0 | 空 |
| relation_gap | **done** | 50/— | 完成 | 7h13m | 0 | ⚠️ 残留（同 #1~#6） |
| summarize_missing | running | 275/— | — | ~4m | 423889 | 空 |
| extract_facts | running | 114/— | — | ~4m | 0 | 空 |

- 两个 running job 的 `last_run_at` 均为 21:56:02 UTC，距今约 4 分钟，处于 15 分钟轮次间隔内，**无卡顿**。
- 进度较 #6 推进：summarize_missing 235→275（+40，token 423666→423889）、extract_facts 98→114（+16）。
- 日志尾部 12 条全部 `info`：summarize_missing「本批 10 成功 10 失败 0 token≈0」（最近两批 token 近乎为零）、extract_facts「本批 4 成功 4 失败 0」，最近 2 小时无任何 error/warn。

### 异常核查

1. **relation_gap 的 last_error 残留**（`ValueError: not enough values to unpack`）：与 #1~#6 相同，job 已 done 且报告已出，不影响结果，仍建议后续版本收尾时清空。
2. **watchdog 日志**：最新 16:48:08「pi-a 完成 t-10」，此后无新增事件（约 5h12m）；`mem.agent_heartbeat` watchdog=guarding（21:59:59 UTC），进程存活。日志仅在有事件时记录，**非停机**。16:40:49→16:41:55 的控制台停机已自愈，当前 5173=200。
3. **失败任务**：近 2h failed=0，`self_iter_log` 近 2h 仅 info 14 条；`mem.agent_task` 10 条全部 done，pending/running=0。
4. **候选**：总量 **655** 条全部 proposed（cleanup_report **605** + relation_gap **50**），与 #6 持平（cleanup_report 已 done，不再新增）。**未做任何删改**。垃圾会话类原因分布：「0 条消息」273、「标题疑似测试/空」103、「0 条消息;标题疑似测试/空」91、「0 条消息;消息≤2 且摘要过短;标题疑似测试/空」61、「消息≤2 且摘要过短」61 等；关联缺口类为「共现 N 次但无 related/derives 边」（共现 5~38 次）。
5. **心跳**：pi-a（22:00:43 UTC idle）、pi-b（22:00:22 UTC idle）、watchdog（21:59:59 UTC guarding），均在 1 分钟内。
6. **双后端**：5173=200、8090=200，均在线。

### 待拍板

- 沿用 #5 已建决策卡 `ct-20261207-selfiter-02`（655 条候选：垃圾会话是否删 + 关联缺口是否建边，A 建议只删两类垃圾会话、关联缺口不自动建边）。本次候选量与卡片一致，无新增拍板项，AI 未自作主张、未动数据。

## 值守 #8 · 2026-12-07 07:00 (GMT+8) / 2026-12-06 23:00 UTC

**结论：整体健康，无卡顿、无失败激增、双后端在线、心跳正常。cleanup_report 与 relation_gap 均 done；summarize_missing / extract_facts 正常推进。候选积压 655 条仍全部 proposed，沿用决策卡 ct-20261207-selfiter-02，本次无新增拍板项。**

### 各 job 进度（mem.self_iter_job）

| job | state | done/total | 进度 | 空闲时长 | tokens | last_error |
|---|---|---|---|---|---|---|
| cleanup_report | **done** | 3580/3586 | 完成 | 7h55m（已收尾） | 0 | 空 |
| relation_gap | **done** | 50/— | 完成 | 8h13m | 0 | ⚠️ 残留（同 #1~#7） |
| summarize_missing | running | 315/— | — | ~4m45s | 423889 | 空 |
| extract_facts | running | 130/— | — | ~4m45s | 0 | 空 |

- 两个 running job 的 `last_run_at` 均为 22:56:03 UTC，距今约 4 分 45 秒，处于 15 分钟轮次间隔内，**无卡顿**。
- 进度较 #7 推进：summarize_missing 275→315（+40）、extract_facts 114→130（+16）。
- 日志尾部 12 条全部 `info`：summarize_missing「本批 10 成功 10 失败 0 token≈0」、extract_facts「本批 4 成功 4 失败 0」，最近 2 小时无任何 error/warn。

### 异常核查

1. **relation_gap 的 last_error 残留**（`ValueError: not enough values to unpack`）：与 #1~#7 相同，job 已 done 且报告已出，不影响结果，仍建议后续版本收尾时清空。
2. **watchdog 日志**：最新 16:48:08「pi-a 完成 t-10」，此后无新增事件（约 6h12m）；`mem.agent_heartbeat` watchdog=guarding（23:00:51 UTC），进程存活。日志仅在有事件时记录，**非停机**。16:40:49→16:41:55 的控制台停机已自愈，当前 5173=200。
3. **失败任务**：近 2h failed=0，`self_iter_log` 近 2h 仅 info；`mem.agent_task` 10 条全部 done，pending/running=0。
4. **候选**：总量 **655** 条全部 proposed（cleanup_report **605** + relation_gap **50**），与 #6/#7 持平（cleanup_report 已 done，不再新增）。**未做任何删改**。
5. **心跳**：pi-a（23:00:50 UTC idle）、pi-b（23:01:00 UTC idle）、watchdog（23:00:51 UTC guarding），均在 1 分钟内。
6. **双后端**：5173=200、8090=200，均在线。

### 待拍板

- 沿用 #5 已建决策卡 `ct-20261207-selfiter-02`（655 条候选：垃圾会话是否删 + 关联缺口是否建边，A 建议只删两类垃圾会话、关联缺口不自动建边）。本次候选量与卡片一致，无新增拍板项，AI 未自作主张、未动数据。

## 值守 #9 · 2026-12-07 09:23 (GMT+8) / 2026-12-07 01:23 UTC

**结论：核心链路健康（job 无卡顿、双后端 200、心跳新鲜），但有 1 项需拍板（pi 挖掘任务反复超时，4/7 失败）+ 2 项需留意（relation_gap 候选被置 approved 来源不明；mem-app/panel 容器在 09:05、09:19 重建且工作树未提交）。**

### 各 job 进度（mem.self_iter_job）

| job | state | done/total | 进度 | 空闲时长 | tokens | last_error |
|---|---|---|---|---|---|---|
| cleanup_report | **done** | 3580/3586 | 完成 | 6h18m（已收尾） | 0 | 空 |
| relation_gap | **done** | 50/— | 完成 | 10h36m | 0 | ⚠️ 残留（同 #1~#8） |
| summarize_missing | running | 402/— | — | ~10m45s | 450884 | 空 |
| extract_facts | running | 166/— | — | ~10m45s | 0 | 空 |

- 两个 running job 的 `last_run_at` 均为 01:12:42 UTC，距今约 10 分 45 秒，处于 15 分钟轮次间隔内，**无卡顿**。
- 进度较 #8 推进：summarize_missing 315→402（+87）、extract_facts 130→166（+36）。
- 日志尾部 12 条：最新 01:12:43 `info`；3 条 `warn` 在 00:46（`ses_dde265d6…`/`ses_dd66d7ef…`/`ses_dd5bad1c…` 摘要 TimeoutError），近 2h 无 `error`。

### 异常核查

1. **pi 挖掘任务反复超时（新增，需拍板）**：`mem.agent_task` 中 t-01（复核关联缺口候选）、t-03（实体覆盖缺口）、t-05（垃圾会话候选分档）、t-06（event 归并 decision）**4 条 result 均为 `[pi 执行失败] TimeoutExpired`**（4/7 done 失败），仅 t-02/t-04/t-07 成功；t-08/t-09 running、t-10 pending。本机引擎 8090 `/health`=200 且 `loaded=true`（模型 Qwen4-35B-A3B-Balanced），但 pi CLI 推理超时。watchdog 记为「完成」但 result 是失败，存在「假完成」。已写决策卡 `ct-20261207-selfiter-03`。
2. **relation_gap 候选状态变化（需确认）**：50 条由 `proposed`→`approved`（#8 时仍为 proposed），但 `mem.graph_edge` 中对应边为 **0**（未建边）；`tools/self_iterate.py` 只会 insert `proposed`，代码中无自动置 `approved` 的逻辑 → 来源不明（疑似人工/SQL）。**未做任何删改**。
3. **mem-app / panel 容器重建（治理风险）**：`zhishu-mem-app`、`zhishu-mem-panel` 于 09:18:52 / 09:18:57 重新创建（RestartCount=0，非崩溃自动重启）；`logs/lifecycle-41012.jsonl` 记 09:05:04、09:19:02、09:19:15 三次 start，`code_sha` 连续变化（bac8b182→1f9b6b71→944cb999）；collector 报 `worktree_ahead`（`app/collab.py`、`app/mcp_server.py` 未提交）+ `unregistered_restarts=80`，且 `logs/restarts.log` 缺失。当前两容器 healthy，MCP `whoami`=owner 正常。
4. **控制台瞬时抖动（已自愈）**：watchdog 09:14:56 `warn`「控制台进程在但 5173 不响应，下一轮复检」，复检 5173=200；00:14:35 / 00:14:37 曾拉起控制台（pid=36476）与本机引擎（pid=57224）。
5. **relation_gap 的 last_error 残留**（`ValueError: not enough values to unpack`）：同 #1~#8，job 已 done、报告已出，不影响结果。
6. **心跳**：watchdog `guarding`（01:22:42 UTC，44s）、pi-a `running`（01:20:38，2m49s）、pi-b `running`（01:21:54，1m33s）——**均新鲜**。
7. **任务**：`mem.agent_task` done 7 / running 2（t-08、t-09）/ pending 1（t-10）。
8. **候选**：cleanup_report **605 proposed** + relation_gap **50 approved** = 655，**未删改**。
9. **双后端**：5173=200、8090=200，均在线。
10. **值守断档**：#8（07:00）后至本次（09:23）无值守记录，08:00 那次未运行（原因不明，非 mem 侧故障）。

### 待拍板

- **新增 `ct-20261207-selfiter-03`**：pi 挖掘反复超时（A 建议：pi 默认模型切云模型 / 调大本地超时；B：超时加倍+减批；C：关闭 pi mining 改云模型）。AI 未自作主张。
- **候选处理沿用 `ct-20261207-selfiter-02`**；其中 relation_gap 50 条已变 `approved`，请确认是否本人操作、是否要建边。
- **未做**：未删改 mem 数据（仅新增 1 条决策卡）、未重启服务、未动 local-ai 控制台。

## 值守 #10 · 2026-12-07 10:09 (GMT+8) / 2026-12-07 02:09 UTC

**结论：核心链路健康（job 无卡顿、双后端 200），但有 1 项需拍板升级（pi 挖掘超时 6/10 失败 + 控制台 5173 间歇无响应），已新增刷新决策卡 `ct-20261207-selfiter-04`（parent=`ct-20261207-selfiter-03`）。**

### 各 job 进度（mem.self_iter_job）

| job | state | done/total | 进度 | 空闲时长 | tokens | failed | last_error |
|---|---|---|---|---|---|---|---|
| cleanup_report | **done** | 3580/3586 | 完成 | 已收尾 | 0 | 0 | 空 |
| relation_gap | **done** | 50/— | 完成 | 已收尾 | 0 | 0 | ⚠️ 残留（同 #1~#9） |
| summarize_missing | **done** | 414/— | 本轮完成 | 26m（已收尾） | 450884 | **3** | 空 |
| extract_facts | running | 178/— | — | ~12m28s | 0 | 0 | 空 |

- `summarize_missing` 由 running 转 **done**（414 条，较 #9 +12），但 failed=3（00:46 摘要 TimeoutError）。
- `extract_facts` last_run 01:57:43 UTC，距今约 12 分 28 秒，处于 15 分钟轮次内（预计 10:12 左右下一批），**无卡顿**。
- 日志尾部 12 条：最新 01:57:43 `info`；近 2h 统计 `info 16 / warn 3`，无 `error`（3 条 warn 均为 00:46 summarize 超时）。

### 异常核查

1. **pi 挖掘超时升级（需拍板，刷新 #9）**：`mem.agent_task` t-01..t-10 全部 done，但 **6 条 result=`[pi 执行失败] TimeoutExpired`**（t-01/t-03/t-05/t-06/t-08/t-10），仅 t-02/t-04/t-07/t-09 成功 → **6/10 失败**（#9 为 4/7，更差）。watchdog 仍记「完成」，存在「假完成」。已写刷新卡 `ct-20261207-selfiter-04`。
2. **控制台 5173 间歇无响应（新增观察）**：watchdog 近 3h 共 **32 条 warn**，其中 **10 条**「控制台进程在但 5173 不响应，下一轮复检」，最新 02:10:35 UTC（10:10:35）仍在报；但手动 curl 5173=200（当前在线），属**间歇抖动**、watchdog 每轮复检中。watchdog 02:00:51 重启并杀掉 1 个重复 `rsi_loop`。
3. **新增 RSI 任务**：01:58:14 UTC 新派 3 条 `rsi` 任务（1 pending + 2 running），pi-a/pi-b 心跳 01:58:40 UTC（~11.5 分钟，偏久但在跑长任务）。
4. **心跳**：watchdog `guarding` 02:09:02 UTC（~1 分钟，新鲜）；pi-a/pi-b `running` 01:58:40 UTC。
5. **任务**：done 10 / running 2（rsi-rp-592189d2a3、rsi-rp-2ffdca5ea7）/ pending 1（rsi-rp-973e807d69）。
6. **候选**：cleanup_report **605 proposed** + relation_gap **50 approved** = 655，与 #9 持平，**未删改**。
7. **双后端**：5173=200、8090=200，均在线。
8. **relation_gap 的 last_error 残留**（`ValueError: not enough values to unpack`）：同 #1~#9，job 已 done、报告已出，不影响结果。
9. **值守断档**：#9（09:23）后至本次（10:09）无记录，10:00 那次未运行（原因不明，非 mem 侧故障）。

### 待拍板

- **新增 `ct-20261207-selfiter-04`**（parent=`ct-20261207-selfiter-03`）：刷新证据为 pi 挖掘 6/10 超时 + 5173 间歇抖动。A 建议：pi 默认模型切云模型 / 调大本地超时；B：超时加倍+减批；C：关闭 pi mining 改云模型。AI 未自作主张。
- **候选处理沿用 `ct-20261207-selfiter-02`**；relation_gap 50 条仍 `approved` 且 graph_edge 对应边为 0，请确认是否本人操作、是否要建边。
- **未做**：未删改 mem 数据（仅新增 1 条决策卡）、未重启服务、未动 local-ai 控制台。

## 值守 #11 · 2026-12-07 11:00 (GMT+8) / 2026-12-07 03:00 UTC

**结论：核心链路健康（job 无卡顿、三服务 200、双后端 healthy=node、心跳新鲜、备份正常），但有 1 项新增待拍板（预删除台账 170 条会话未处理）+ 1 项持续观察（5173 间歇抖动）。**

### 各 job 进度（mem.self_iter_job）

| job | state | done/total | failed | last_run (UTC) | 距今 | last_error |
|---|---|---|---|---|---|---|
| cleanup_report | **done** | 3580/3586 | 0 | 19:05 前一日 | 已收尾 | 空 |
| relation_gap | **done** | 50/— | 0 | 前一日 14:47 | 已收尾 | ⚠️ 残留（同 #1~#10） |
| summarize_missing | **done** | 414/— | 3 | 01:42 | 已收尾 | 空 |
| extract_facts | running | 194/— | 0 | 02:57:47 | **5m25s** | 空 |

- `extract_facts` last_run 距今 5 分 25 秒，处于 15 分钟轮次内，**无卡顿**；近 1 小时 mem.extract 新增 6 条。
- `cleanup_report`/`summarize_missing`/`relation_gap` 三个 job 已收尾，无 running 长任务，属正常。

### 飞轮指标（mem.rsi_metric 最新）

| 指标 | 值 | 备注 |
|---|---|---|
| conv_total | 3203 | — |
| entity_count | 1850 | — |
| graph_nodes / edges | 9474 / 9316 | 近 6h 新增边 10 条 |
| graph_isolated_pct | 2.89 | — |
| conv_zero_pct | 1.44 | — |
| extract_total / entity_cov | 1441 / 27 | — |
| llm_calls_24h / tokens_24h | 113 / 202824 | — |
| pi_tasks_total / ok_rate | 13 / **76.92%** | 见异常 1 |
| candidates_total | 655 | 605 proposed + 50 approved |
| agentjob_backlog | 37 | — |
| sysdelete_pending | **170** | 见新增待拍板 |

### 异常核查

1. **pi 挖掘「假完成」持续（沿用 ct-20261207-selfiter-04）**：`mem.agent_task` t-01..t-10 全部 done，其中 **6 条 result=`[pi 执行失败] TimeoutExpired`**（t-01/t-03/t-05/t-06/t-08/t-10），pi_tasks_ok_rate=76.92%。近 1 小时**无新增 mining 超时**（最后一条 t-10 为 01:40 UTC），但失败存量未清。watchdog 仍记为「完成」，存在假完成。
2. **控制台 5173 间歇抖动持续（沿用 ct-20261207-selfiter-04）**：watchdog 近 1 小时 6 条 `warn`「控制台进程在但 5173 不响应，下一轮复检」，最新 03:04:34 UTC；手动 curl 5173=**200**，属间歇抖动、watchdog 每轮复检。02:52:59 watchdog 重启（interval=60s），02:53:16/19 拉起 pi-a（pid=30244）/pi-b（pid=17640）。
3. **新增待拍板：预删除台账 170 条会话（D4）**：`mem.sys_delete` state=pending **170 条**，全部 obj_type=conv、source_job=cleanup_report、同一批 created_at 01:05:32 UTC，其中 `manual_confirm` 109 条 + `human_review` 61 条；另有 435 条已 `direct_del`。真删不可逆，等账号主拍板。已写 `ct-20261207-selfiter-05`（parent=ct-20261207-selfiter-02）。
4. **relation_gap 候选状态待确认（沿用 #9）**：50 条 `approved` 且 `graph_edge` 近 6h 仅新增 10 条、对应边为 0；`tools/self_iterate.py` 无自动置 approved 逻辑，来源不明。**未做任何删改**。
5. **relation_gap 的 last_error 残留**（`ValueError: not enough values to unpack`）：同 #1~#10，job 已 done、报告已出，不影响结果。
6. **心跳**：pi-b `idle` 03:00:52 UTC、watchdog `guarding` 02:59:56 UTC（新鲜）；pi-a `running` 02:53:16 UTC（约 9 分钟，正在跑 rsi-rp-2ffdca5ea7，属长任务）。
7. **rsi_plan 行动项**：3 条全部 `pending`（rp-2ffdca5ea7 / rp-592189d2a3 / rp-973e807d69），**0 完成**；对应 agent_task 1 running + 2 pending，pi-a 正在处理 rp-2ffdca5ea7。
8. **服务**：5173=200、8090=200、41012=200；`backend_failover.py --json` → healthy=**node**（192.168.31.43:8080，status 200），local（127.0.0.1:8090）也 ok。
9. **备份**：`backups/` 有 mem-20261207-0013（00:14）、launcher-20261207-0013（00:14）、mem-20261207-0901（09:02）、launcher-20261207-0901（09:02），**当日有新文件**。
10. **容器**：zhishu-mem-app / panel / pg / qdrant 均 healthy（app/panel Up 49 分钟）。

### 待拍板

- **新增 `ct-20261207-selfiter-05`**（parent=`ct-20261207-selfiter-02`）：预删除台账 170 条会话是否真删。A 建议：先备份再删 manual_confirm 109 条、human_review 61 条留人工；B：全部备份后删；C：只出清单不删。AI 未自作主张。
- 候选处理沿用 `ct-20261207-selfiter-02`；pi 超时沿用 `ct-20261207-selfiter-04`。
- **未做**：未删改 mem 数据（仅新增 1 条决策卡 ct-20261207-selfiter-05）、未重启服务、未动 local-ai 控制台。

## 值守 #12 · 2026-12-07 12:08 (GMT+8) / 2026-12-07 04:08 UTC

**结论：核心 job 无卡顿、三服务 200、备份正常；但新增 1 项较重要异常——节点后端 192.168.31.43:8080 不可达导致双后端均不健康（failover healthy=null），且看门狗/指标采集约 27~32 分钟无更新（疑似停摆）。已写决策卡 `ct-20261207-selfiter-06`，未动数据、未重启服务。**

### 各 job 进度（mem.self_iter_job）

| job | state | done | failed | last_run (UTC) | 距今 | last_error |
|---|---|---|---|---|---|---|
| cleanup_report | done | 3580 | 0 | 前一日 19:05 | 已收尾 | 空 |
| relation_gap | done | 50 | 0 | 前一日 14:47 | 已收尾 | ⚠️ 残留 ValueError（同 #1~#11） |
| summarize_missing | done | 414 | 3 | 01:42 | 已收尾 | 空 |
| extract_facts | running | 202 | 0 | 03:27:49 | **39m40s** | 空 |

- `extract_facts` 为唯一 running job，last_run 距今约 40 分钟，超出历史 15~21 分钟轮次间隔；但该 job 的 failed=0、无 last_error，且 `mem.extract` 近 2h 无新增，**疑似随看门狗一起停摆**（见异常 1），非单纯卡顿。

### 飞轮指标（mem.rsi_metric 最新，采集时间 03:36:27 UTC）

| 指标 | 值 | 对比 #11 |
|---|---|---|
| conv_total | 3209 | +6 |
| entity_count | 1859 | +9 |
| graph_nodes / edges | 9474 / 9316 | 持平 |
| graph_isolated_pct | 2.89 | 持平 |
| conv_zero_pct | 1.43 | -0.01 |
| extract_total / entity_cov | 1442 / 27.05 | +1 |
| llm_calls_24h / tokens_24h | 125 / 204249 | +12 / +1425 |
| pi_tasks_total / ok_rate | 13 / **76.92%** | 持平（6/10 假完成） |
| candidates_total | 655 | 持平 |
| agentjob_backlog | 38 | +1 |
| sysdelete_pending | 170 | 持平 |

### 异常核查

1. **【新增·较重要】节点后端不可达 + 看门狗疑似停摆**：
   - `backend_failover.py --json` → `healthy=null`；`node`(192.168.31.43:8080) 与 `local`(127.0.0.1:8090) 探测均 `URLError`（注：同一时刻手工 curl 8090=200、`/v1/models`=401，脚本探测 local 失败属脚本/时序问题，但 node 拒连为实）。
   - 直接探测：`192.168.31.43:8080/health` 与 `/v1/models` 均 **000（URLError 10061 拒绝连接）**；本机 8090 引擎日志 `logs/local_engine.out` 显示 `ready`。
   - watchdog 自 03:27:57Z 起连续 8 条 `warn`「后端故障转移：->local」，但返回体 `backend.url` 仍是 `http://192.168.31.43:8080/v1`（mode=local 却仍指 node），**切换未生效**。
   - 之后 `mem.watchdog_log` 最后一条 03:41:03Z、`mem.rsi_metric` 最后一条 03:36:27Z、心跳 `watchdog=guarding` 停在 03:42:03Z —— **约 27~32 分钟无任何更新**（正常 1~20 分钟一次）。
   - 处置：**只记录、未重启**（遵守铁律）。已写 `ct-20261207-selfiter-06` 请账号主拍板是否切默认后端到本机 8090。
2. **pi 挖掘「假完成」持续（沿用 ct-20261207-selfiter-04）**：`mem.agent_task` 10 条 done 中 **6 条 result=`[pi 执行失败] TimeoutExpired`**（真实有产出仅 4 条），`pi_tasks_ok_rate=76.92%`；最后一条 mining 任务 01:40:38Z，近 2.5 小时**无新增 mining 任务**（与看门狗停摆一致）。watchdog 仍记为「完成」，存在假完成。
3. **5 张 decide 卡全部 pending**：`ct-20261207-selfiter-01`~`06`（01/02 候选、03/04 pi 超时、05 预删除、06 后端/看门狗），账号主均未拍板；卡状态 `attempt=0`、无 fail。
4. **预删除台账 170 条 pending 未处理**：`mem.sys_delete` = deleted 435 + **pending 170**（manual_confirm 109 + human_review 61，全 conv、source=cleanup_report）；沿用 `ct-20261207-selfiter-05`。
5. **relation_gap 候选待确认（沿用 #9~#11）**：50 条 `approved` 但 `graph_edge` 对应边为 0，来源不明；未做任何删改。
6. **relation_gap 的 last_error 残留**（`ValueError: not enough values to unpack`）：同 #1~#11，job 已 done、报告已出，不影响结果。
7. **心跳**：pi-a `idle` 03:42:14Z、pi-b `idle` 03:41:57Z、watchdog `guarding` 03:42:03Z，**三者均约 26 分钟未更新**（与异常 1 同源）。
8. **rsi_plan 行动项**：3 条全部 `pending`（rp-2ffdca5ea7 / rp-592189d2a3 / rp-973e807d69），**0 完成**；对应 agent_task 1 running + 2 pending。
9. **服务**：5173=200、41012=200、8090=200（连测 6 次全 200）；容器 zhishu-mem-app/panel/pg 均 healthy。**节点后端 8080 除外（见异常 1）**。
10. **备份**：`backups/` 有 mem-20261207-0013(00:14)、launcher-20261207-0013(00:14)、mem-20261207-0901(09:02)、launcher-20261207-0901(09:02)，**当日有新文件**。

### 待拍板

- **新增 `ct-20261207-selfiter-06`**（parent=`ct-20261207-selfiter-04`）：节点后端不可达 + 看门狗停摆，是否把默认后端切到本机 8090。A 建议：切 local 并排查看门狗停更；B：先查节点机 8080 为何拒连；C：暂不切换仅观察。AI 未自作主张、未重启任何服务。
- 候选处理沿用 `ct-20261207-selfiter-02`；pi 超时沿用 `ct-20261207-selfiter-04`；预删除沿用 `ct-20261207-selfiter-05`。
- **未做**：未删改 mem 数据（仅新增 1 条决策卡 ct-20261207-selfiter-06）、未重启服务、未动 local-ai 控制台。

## 值守 #13 · 2026-12-07 13:00 (GMT+8) / 2026-12-07 05:00 UTC

**结论：核心 job 与三服务正常、备份正常；#12 的「看门狗停摆」已自愈（日志/心跳/指标恢复更新）。仍存 2 项持续异常——① 节点后端 192.168.31.43:8080 不可达（本次 failover 已落在 local）；② pi 挖掘「假完成」持续且 `pi_tasks_ok_rate=100%` 为指标失真。本次无新增拍板类别，沿用既有决策卡。**

### 各 job 进度（mem.self_iter_job）

| job | state | done | failed | last_run (UTC) | 距今 | last_error |
|---|---|---|---|---|---|---|
| cleanup_report | done | 3580 | 0 | 前一日 19:05 | 已收尾 | 空 |
| relation_gap | done | 50 | 0 | 前一日 14:47 | 已收尾 | ⚠️ 残留 ValueError（同 #1~#12） |
| summarize_missing | done | 414 | 3 | 01:42 | 已收尾 | 空 |
| extract_facts | running | 218 | 0 | 05:02:01 | **约 1 分钟** | 空 |

- `extract_facts` 为唯一 running job，last_run 距今约 1 分钟，**已恢复 15 分钟轮次节奏**（#12 曾 40 分钟未动）；done 202→218（+16），failed=0。

### 飞轮指标（mem.rsi_metric 最新，采集时间 04:57:07 UTC）

| 指标 | 值 | 对比 #12 |
|---|---|---|
| conv_total | 3221 | +12 |
| entity_count | 1862 | +3 |
| graph_nodes / edges | 9475 / 9316 | +1 / 持平 |
| graph_isolated_pct | 2.9 | +0.01 |
| conv_zero_pct | 1.43 | 持平 |
| extract_total / entity_cov | 1444 / 27.15 | +2 / +0.10 |
| llm_calls_24h / tokens_24h | 126 / 200094 | +1 / -4155 |
| pi_tasks_total / ok_rate | 13 / **100** | 持平 / ⚠️ 假绿（见异常 2） |
| candidates_total | 655 | 持平 |
| agentjob_backlog | 39 | +1 |
| sysdelete_pending | 170 | 持平 |

### 异常核查

1. **【持续】节点后端 192.168.31.43:8080 不可达**：`backend_failover.py --json` → `node` 探测 `URLError`（拒连），`local`(127.0.0.1:8090) `ok=true`，`healthy=local`（#12 为 `healthy=null`，本次 local 探测已恢复）。三服务 5173=200 / 8090=200 / 41012=200。**沿用 `ct-20261207-selfiter-06`**（是否把默认后端切到本机 8090）。
2. **【持续·指标失真】pi 挖掘假完成**：`mem.agent_task` 13 条全 `done` 且 `length(result)>40` 均达标，故 `pi_tasks_ok_rate=100%`；但实际 **6 条 result=`[pi 执行失败] TimeoutExpired`**（t-01/03/05/06/08/10），另 3 条 `rsi-rp-*` 产出为 `Created workspace wks_...`（疑似跑偏去建临时工作区，非知识产出），**真实知识产出仅 t-02/04/07/09 共 4 条**。指标按「result 长度」判定，把失败文本也算成功 → 假绿。**沿用 `ct-20261207-selfiter-04`**。
3. **【已自愈】#12 的看门狗停摆**：`watchdog_log` 最新 05:04:59Z（0.004 分钟前）、`agent_heartbeat` watchdog=guarding 0.1 分钟 / pi-a=1.4 分钟 / pi-b=0.3 分钟、`rsi_metric` 采集 04:57:07Z —— 均已恢复更新，停摆解除。另 watchdog 04:16:57~04:17:12 曾依次拉起 `self_iterate`/`agent_loop`/`pi_a`/`pi_b`（进程退出后被自动重启），当前均在跑。
4. **6 张 decide 卡全部 pending**：`ct-20261207-selfiter-01`~`06`（01/02 候选、03/04 pi 超时、05 预删除、06 后端），账号主均未拍板；`attempt=0`、无 fail。
5. **预删除台账 170 条 pending 未处理**：`mem.sys_delete` = deleted 435 + **pending 170**；沿用 `ct-20261207-selfiter-05`。
6. **relation_gap 候选待确认（沿用 #9~#12）**：50 条 `approved` 但 `graph_edge` 对应边为 0，来源不明；未做任何删改。
7. **relation_gap 的 last_error 残留**（`ValueError: not enough values to unpack`）：同 #1~#12，job 已 done、报告已出，不影响结果。
8. **rsi_plan 行动项**：3 条全部 `running`（rp-2ffdca5ea7 补齐实体目录 / rp-592189d2a3 回填 entity_key / rp-973e807d69 消化 agent_job），`updated_at` 04:57:07Z（约 7 分钟前），**0 完成**；对应 agent_task 3 条 rsi-rp-* 已 done（产出见异常 2）。
9. **agent_job 积压**：共 127 条 = done 57 / review 39 / failed 25 / running 6；`agentjob_backlog=39`（+1）。
10. **服务**：5173=200、41012=200、8090=200；容器 zhishu-mem-app/panel/pg/qdrant 均 healthy。**节点后端 8080 除外（见异常 1）**。watchdog 04:47:29 一条 `warn`「控制台进程在但 5173 不响应」，属间歇抖动（curl 200）。
11. **备份**：`backups/` 有 mem-20261207-0013(00:14)、launcher-20261207-0013(00:14)、mem-20261207-0901(09:02)、launcher-20261207-0901(09:02)，**当日有新文件**。

### 待拍板

- 本次**无新增拍板类别**，全部沿用既有决策卡：候选处理 `ct-20261207-selfiter-02`、pi 超时 `ct-20261207-selfiter-04`、预删除 `ct-20261207-selfiter-05`、节点后端/看门狗 `ct-20261207-selfiter-06`。
- **未做**：未删改 mem 数据、未重启服务、未动 local-ai 控制台。

## 值守 #14 · 2026-12-07 14:11 (GMT+8) / 2026-12-07 06:11 UTC

**结论：核心 job 与三服务在线、备份正常；但「5173 进程在但不响应」抖动在近 1 小时明显加剧（20 条 warn，05:23~06:13），curl 连测仍全 200，属间歇抖动而非停机。持续异常仍为 2 项：① 节点后端 192.168.31.43:8080 不可达；② pi 挖掘「假完成」指标失真。本次无新增拍板类别，沿用既有决策卡。**

### 各 job 进度（mem.self_iter_job）

| job | state | done | failed | last_run (UTC) | 距今 | last_error |
|---|---|---|---|---|---|---|
| cleanup_report | done | 3580 | 0 | 前一日 19:05 | 已收尾 | 空 |
| relation_gap | done | 50 | 0 | 前一日 14:47 | 已收尾 | ⚠️ 残留 ValueError（同 #1~#13） |
| summarize_missing | done | 414 | 3 | 01:42 | 已收尾 | 空 |
| extract_facts | running | 234 | 0 | 06:08:45 | **约 5.6 分钟** | 空 |

- `extract_facts` 为唯一 running job，last_run 距今约 5.6 分钟，处 15 分钟轮次内；done 218→234（+16），failed=0。
- 其余 3 个 job 均已 done。

### 飞轮指标（mem.rsi_metric 最新，采集时间 06:04:10 UTC）

| 指标 | 值 | 对比 #13 |
|---|---|---|
| conv_total | 3235 | +14 |
| entity_count | 1876 | +14 |
| graph_nodes / edges | 9478 / 9316 | +3 / 持平 |
| graph_isolated_pct | 2.93 | +0.03 |
| conv_zero_pct | 1.73 | +0.30 |
| extract_total / entity_cov | 1446 / 27.25 | +2 / +0.10 |
| llm_calls_24h / tokens_24h | 133 / 203508 | +7 / +3414 |
| pi_tasks_total / ok_rate | 13 / **84.62** | 持平 / ⚠️ 回落（新增 pending/running，见异常 2） |
| candidates_total | 655 | 持平 |
| agentjob_backlog | 41 | +2 |
| sysdelete_pending | 170 | 持平 |

### pi 任务（mem.agent_task）

| state | count | ok(>40 字符) |
|---|---|---|
| pending | 1 | 0 |
| done | 11 | 11 |
| running | 1 | 0 |

- 总计仍 13 条，但结构变化：#13 为 13 done，本次 **11 done + 1 pending + 1 running**，说明 pi 重新派发了 2 条（含 1 条 rsi-rp 重跑）。`pi_tasks_ok_rate` 由 100 回落到 84.62 即因此（pending/running 不计入 ok）。
- 既有假完成未变：t-01/03/05/06/08/10 仍 `TimeoutExpired`，真实知识产出仍仅 t-02/04/07/09。

### 异常核查

1. **【升级观察·非停机】控制台 5173「进程在但不响应」抖动加剧**：`watchdog_log` 近 1 小时 **20 条 warn**（05:23:36~06:13:30），全部为「控制台进程在但 5173 不响应，下一轮复检」；但 curl `http://127.0.0.1:5173/api/backend` **连测 6 次全 200**。判定：进程存活、HTTP 端点可达，warn 系看门狗探测路径（非 `/api/backend`）间歇失败，**不构成停机风险**；但频率较 #13（04:47 一条）明显上升，持续盯。沿用 `ct-20261207-selfiter-04`。
2. **【持续】节点后端 192.168.31.43:8080 不可达**：`backend_failover.py --json` → `node` `URLError`、`local`(8090) `ok=true`、`healthy=local`、`switched=null`。沿用 `ct-20261207-selfiter-06`。
3. **【持续·指标失真】pi 挖掘假完成**：`pi_tasks_ok_rate` 按 result 长度判定，6 条 `TimeoutExpired` 失败文本也算 ok → 假绿。**沿用 `ct-20261207-selfiter-04`**。
4. **6 张 decide 卡全部 pending**：`ct-20261207-selfiter-01`~`06`（01/02 候选、03/04 pi 超时/5173、05 预删除、06 后端），账号主均未拍板。
5. **预删除台账 170 条 pending 未处理**（manual_confirm + human_review）；沿用 `ct-20261207-selfiter-05`。
6. **relation_gap 候选待确认（沿用 #9~#13）**：50 条 `approved` 但 `graph_edge` 对应边为 0；未做删改。
7. **relation_gap last_error 残留**（`ValueError: not enough values to unpack`）：同 #1~#13，job 已 done、不影响结果。
8. **rsi_plan 行动项**：3 条全部 `running`（rp-2ffdca5ea7 补齐实体目录 / rp-592189d2a3 回填 entity_key / rp-973e807d69 消化 agent_job），**0 完成**；对应 `rsi-rp-*` agent_task 1 done（产出 `PatternError: unterminated character set`，异常）+ 1 running + 1 pending。
9. **服务**：5173=200、41012=200、8090=200；节点后端 8080 除外（异常 2）。容器 zhishu-mem-app/panel/pg/qdrant 均 healthy。
10. **心跳**：watchdog=guarding（1.0 分钟）、pi-a=running（1.7 分钟）、pi-b=idle（0.5 分钟），均新鲜。
11. **备份**：`backups/` 有 mem/launcher 各 2 份（00:14、09:02），**当日有新文件**（09:02）。

### 待拍板

- 本次**无新增拍板类别**，全部沿用既有决策卡：候选 `ct-20261207-selfiter-02`、pi 超时/5173 `ct-20261207-selfiter-04`、预删除 `ct-20261207-selfiter-05`、节点后端 `ct-20261207-selfiter-06`。
- 5173 抖动加剧已记入值守日志并持续盯，未达需新卡程度（curl 200、非停机）。
- **未做**：未删改 mem 数据、未重启服务、未动 local-ai 控制台。
