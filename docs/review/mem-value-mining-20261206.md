# mem 记忆库·高价值内容挖掘报告

- 日期：2026-12-06
- 方式：**只读**查询（`tools/mem_ro.py`，仅放行 SELECT/WITH/SHOW/EXPLAIN）
- 执行：WorkBuddy agent（pi 长任务两次停摆，见文末「附：pi 运行状态」）
- 口径：全部结论可追溯到表名/行 id 或 SQL

---

## 0. 库规模（快照 2026-12-06 20:47）

| 表               | 行数    | 说明                                                                       |
| --------------- | ----- | ------------------------------------------------------------------------ |
| conv            | 3577  | 会话                                                                       |
| conv_message    | 97030 | 消息                                                                       |
| doc             | 5574  | 文档（event 3250 / artifact 874 / decision 587 / rule 138 / postmortem 41…） |
| graph_node      | 9271  | 图节点                                                                      |
| graph_edge      | 9316  | 图边                                                                       |
| edge            | 5077  | 所有者知识边（topic 4441 / derives 187 / refs 175…）                             |
| extract         | 1122  | 抽取（fact 770 / decisio<u>n</u> 264 / summary 88）                          |
| entity          | 1845  | 实体（topic 1498 / note 120 …）                                              |
| entity_registry | 92    | 实体词典                                                                     |
| agent_job       | 57    | 新管线作业                                                                    |
| idea            | 92    | 想法                                                                       |

---

## 1. Top 高价值事实/决策（confidence ≥ 0.98，节选 10 条）

| id                   | kind     | conf | 摘要                                                                          |
| -------------------- | -------- | ---- | --------------------------------------------------------------------------- |
| a189618661594c4d827e | decision | 0.99 | 本次任务的操作边界：严格只读，不改文件、不建议实现                                                   |
| d27068c35a5d4124a45c | fact     | 0.99 | 用户拥有 `ai-video-low-reroll` Skill，路径 `D:\code\yunxiao\x-creator\open-skills` |
| c5cb6166023b471286c2 | fact     | 0.99 | 用户反复提出的核心问题：MausBot 与 DeepSeek/Grok/OpenCode 的区别                            |
| 0cfe212164dd4dc599be | fact     | 0.99 | 用户要求分析 `x-creator` skill 能否帮助其成为 X 大 V                                      |
| 77b6e07e22a54c36906a | fact     | 0.99 | 丝巾项目材料位于 `C:\Users\asywr\WorkBuddy\2026-11-09-10-02-34\silk-scarf-film\`    |
| c87b901315e04265892c | decision | 0.98 | 复核范围与约束：只读复核，一个字都不改、不 commit                                                |
| 4ba0a36afc814809984b | decision | 0.98 | 是否允许改 gx 目录：不做任何修改，仅只读调查                                                    |
| 9e2ad62dd94743099083 | fact     | 0.98 | 5 张首尾帧方案尚未补画，不得因缺图判不通过                                                      |
| ae907497315241ef8835 | fact     | 0.98 | 所有 5 页首行均为 `'use client'`                                                   |

> 观察：高置信 extract 里大量&#x662F;**「操作边界/约束」类决策**（只读、不改、不 commit），说明用户把「AI 别乱动」这类红线反复写进了记忆——这是最高价值的沉淀方向。

---

## 2. 枢纽实体

### 2.1 所有者知识图谱（`mem.edge`，src=`cloud/owner/*.md`）

| topic                     | 被引用次数 |
| ------------------------- | ----- |
| owner:topic:**docs**      | 691   |
| owner:topic:tech          | 102   |
| owner:topic:audit         | 95    |
| owner:topic:zhishu        | 83    |
| owner:topic:复盘            | 45    |
| owner:topic:飞轮            | 43    |
| owner:topic:cms           | 41    |
| owner:topic:flywheel      | 40    |
| owner:topic:规则            | 35    |
| owner:topic:zhishu-memory | 34    |

### 2.2 领域知识图谱（`mem.graph_edge`）

| 节点                 | 类型            | 入边   |
| ------------------ | ------------- | ---- |
| cms_book:**ydzl**  | book          | 1180 |
| cms_book:56yd      | book          | 215  |
| cms_book:fdds      | book          | 98   |
| term_category:3006 | term_category | 92   |
| cms_book:byxswd    | book          | 75   |

**关系分布**：part_of 3013 / quiz 2044 / teach 876 / path 867 / component 845 / question_term 741。

> 结论：图谱明显分两层——**所有者知识**（docs/tech/audit/zhishu/复盘）与**领域知识**（CMS 题库/书籍）。前者是决策与规则，后者是内容。两层之间目前**几乎没有跨层边**。

---

## 3. 反复出现的主题/痛点

### 3.1 `extract.body` 高频词（英文词干）

code 81 / api 80 / skill 78 / tcm 66 / ysy 63 / yunxiao 57 / probe 56 / data 47 / tsx 45 / zhishu 42 / observe 35 / creator 34

### 3.2 文档类型结构（`mem.doc.kind`）

event **3250（58%）** / artifact 874 / decision 587 / note 202 / rule 138 / postmortem 41

### 3.3 高被引用文档类型（owner 边）

decision **1508** / event 803 / rule 582 / artifact 377 / **postmortem 135** / redline 39

### 3.4 复盘点（标题样例）

- 经验如何沉淀成「最高权重、每个 AI 都优先搜到」（2026-11-19 实测）
- zhishu 仓库分支合并复盘报告
- TCM 入库存档一致性复盘报告（卡 t-20261204-7942d1）
- 【复盘】orchestrator.py 被周期性删除：五个对照实验全阴性，元凶指向挂死 compose 进程
- 夜间 mem 摘要值守事故复盘（2026-12-04）：7 问题 / S1-S7 方案

> 结论：**「复盘 → 规则」的飞轮已经跑起来**（postmortem 135 次被引用），但产物主要落在 doc/event 流水里，尚未结构化成可检索的规则库。

---

## 4. 缺口

1. **实体目录覆盖率极低**：extract 1122 条中 **1052 条（93.8%）无 `coverage.entity_key`**，只有 70 条（新管线产物）有。→ 历史 extract 基本游离在 entity_registry 之外。
2. **注册表大面积「空转」**：entity_registry 92 类中，`doc.*` 系列（redline/artifact/spec/rule/skill/state/report/review/plan…）在 extract/entity 中覆盖**全为 0**。
3. **证据链字段缺失**：`mem.extract` 表无 evidence/source 列（仅新管线把 `job_id` 放进 coverage）。高价值结论难以回溯到原始出处。
4. **流水占比过高**：doc 中 event 占 58%，决策/规范占比低；知识「存得下」但「找不到」。
5. **两层图谱断裂**：所有者知识与领域知识（CMS）之间无跨层关联。

---

## 5. 可执行建议（按 ROI）

1. **历史 extract 实体回填**：对 12-02/12-03 的 1047 条历史 extract 跑一次离线「实体打标签」（复用新管线 planner 或批量规则），把 entity_key 覆盖率从 6% 拉起来。收益最大、代价可控。
2. **把 event 流水归并进 decision/rule**：用主题聚类把 3250 条 event 收敛成可检索的规则/决策条目，直接改善「找不到」。
3. **给 extract 增加 evidence 字段**（或强制 coverage.source_ref），让每条高价值结论可回溯；新管线已有 job_id，推广到全量即可。
4. **建「红线/规则」专库**：rule 138 + redline 39 被引用 621 次，是天然枢纽；单独治理成 gate 可直接消费的规则集。
5. **打通两层图谱**：给 owner:topic 与 cms_book/term_category 之间加跨层边（如「审计规则 ↔ CMS 内容合规」），让领域知识可被决策引用。

---

## 附：pi 运行状态（本次实测）

- pi 1.7.0，provider `zhishu-local-ai`（→ 控制台 5173 → 节点 Strata Qwen4-35B），`auth check` = ready。
- 只读链路可用：`-t read,bash` + `tools/mem_ro.py`，探针与 8 步挖掘均成功返回。
- **但长任务会停摆**：第一次长任务 0 次模型调用卡死；第二次 8 次调用后空转（无子进程、无输出、进程存活）。短任务（1~~2 步）稳定（约 45~~120s）。
- 另发现：pi 的 `zhishu-memory-gate` 扩展会把 mem 看板里**待拍板的请示**注入 prompt，曾把一次短测试带偏（pi 转去催用户拍板无关决策）。
- 结论：pi 适合「单步/少步只读查询」，**不适合**一次派几十步的自主长任务；长任务建议拆成多轮，或改用 mem 自己的 agent_job 管线（有 attempts/预算/状态机兜底）。
