# Agentic 自维护记忆管线 · 方案冻结与排期（2026-12-05）

父卡：`t-20261205-56f0cd`（【记忆·智能体】Agentic 自维护记忆管线）
执行纲：`mem.doc:spec/agentic-memory-pipeline-v1-20261205.md`
冻结人：workbuddy（父卡负责人）｜冻结时间：2026-12-05
状态：**方案冻结（v1 定稿）＋ 三张子卡已排期**；实施未开始（A1/A2/A3 均 pending）

---

## 0. 一句话结论

spec v1 的架构方向（事件驱动 Agentic Loop + 工具化执行 + 实体目录驱动 + 人工复核）**通过冻结**；
但 spec 的「现状盘点」有 3 处与代码/库实际不符，必须先修正再开工（见 §2），否则 A1 会重复造轮子、
且 apiKey 明文风险被带到新管线。

---

## 1. 冻结的范围（v1 in / out）

**in**
- A1 配置层：面板 AI 供应商管理 + 连通性测试 + apiKey 加密 + `llm_config` 消费链接通。
- A2 管线核心：`mem.agent_job` + Planner（LLM 自主规划）+ Executor 工具集 + Guard + 幂等去重 + nightly 开关。
- A3 面板与验证：工作队列页（四态 + 重试/跳过/接管）+ 统计 + 20 条对照实验。

**out（v1 非目标，与 spec 一致）**
- 不追平 Hindsight 四层（Opinion 置信度演化 → v1.1）。
- 不做向量检索替换；**不动 MCP 检索行为**。
- 不删 `nightly_runner`，只改为开关（默认关，保留 fallback）。
- 不自动删数据（删除只产生「登记/处置建议」job）。

---

## 2. 现状核查与 spec 修正（重要，开工前必读）

spec 写于 2026-12-05 10:29，本次冻结前实测（2026-12-05 19:2x）发现：

| # | spec 说法 | 实测 | 处置 |
|---|---|---|---|
| C1 | `data/models/registry.json` 面板「模型服务台」已写 | **该文件不存在**（`data/` 已 gitignore，宿主与容器 `/data` 均无 `models/`）；`get_endpoint()` 第 3 档实际取不到 | A1 需二选一：① 让 `llm_config` 直接消费 `mem.llm_vendor/llm_model`（推荐，复用已有面板与表）；② 或保留 registry.json 并让面板写它。推荐 ①，避免两套真源 |
| C2 | 「供应商注册（registry.json）」 | **已有 `mem.llm_vendor` / `mem.llm_model` 表 + `app/org_supply.py` + 面板「组织与模型」页**：支持 vendor CRUD、`/models` 同步、免费/优先/排序、出口掩码 | A1 **不是新建 provider 体系**，而是：① 给 `llm_vendor.api_key` 加密；② 让 `llm_config` 消费 vendor/model；③ 补「连通性测试」与「设 default」语义 |
| C3 | apiKey 加密存储 | **`mem.llm_vendor.api_key` 当前明文入库**（`org_supply.py` 头部自述「明文入库（MVP）」）；出口已掩码，但库内是明文 | A1 必须迁移加密 + 回填旧行 + 全链路（库/日志/响应）零明文；验收 c 才算过 |
| C4 | 未提依赖 | A1→A2→A3 存在强依赖（A2 要用 A1 的端点；A3 要 A2 的 job 表） | 见 §5 排期；依赖未落库（无 API），靠执行顺序与父卡把关 |

**另注**：`app/llm_config.py` 已实现 `secret://name` 引用与本地 Strata 兜底、非法 JSON 降半重试、
`max_tokens` 兜底——A1/A2 直接复用，不要重写。

---

## 3. 复用清单（精确到函数/表，禁止另起炉灶）

- 端点：`app/llm_config.py` `get_endpoint()` / `local_strata_endpoint()` / `call_json()` / `parse_json_loose()`。
- 观察层：`app/observation.py` `decide()`（create/evidence/update/noop 四语义）/ `backfill()` / `relocate()` / `stats()`。
- 放置：`app/curator.py` `propose_placements()`（可作 planner 的参考实现）。
- 预算：`app/nightly_runner.py` `budget_left()`（管线预算直接复用其口径）。
- 写入：`app/console.py` 既有写 `mem.extract` 的事务风格。
- 表：`mem.extract` / `mem.graph_node` / `mem.edge` / `mem.queue_item` / `mem.entity_registry`（91 行）。
- 面板：`panel/src/pages/Org.jsx` + `panel/src/api.js`（vendor/model 接口已存在）。
- 密钥模式：`app/keys.py`（sha256 摘要 + 一次性明文）与 `app/keys_console.py`（登录会话 + 审计）。

---

## 4. 实体目录驱动契约（mem.entity_registry 为唯一词典）

- **Planner**：按 source 内容所属 `l1_category/l2_category` 携带候选 `entity_key`（**≤20 条**注入 prompt），
  模型**只许在候选里选**，禁止自由发明实体类型。
- **write_extract**：每条产物必须 mapping 到一个 `entity_key`；冲突按 `is_source_of_truth` 裁决。
- **link_graph**：边关系词必须 ∈ `registry.relations` ∩ `mem.edge` 词表；`parent_key` 决定挂载位置；
  跨 `l1` 分类的错误关联要拦截。
- **obs_act**：观察按 `entity_key` 归并（复用 `observation.decide`）。
- **新类型**：发现未登记类型 → 产出**「登记建议」人工 job**（不阻塞主流程），登记后自动可用。
- **增量水位**：读 `lifecycle_cols` 判断增量列。
- **证据**：`job.evidence` 记录每条边/抽取的 `entity_key` 依据与原文位置。

---

## 5. 排期与依赖（30 天窗口：2026-12-05 → 2027-01-04）

| 卡 | 阶段 | deadline | 依赖 | 状态 |
|---|---|---|---|---|
| `t-20261205-f01c48` | A1 配置层 | 2026-12-12 | — | pending |
| `t-20261205-9876c6` | A2 管线核心 | 2026-12-26 | A1（+ 已 done 的 `t-20261204-5e81eb`） | pending |
| `t-20261205-ba5dd2` | A3 面板与验证 | 2027-01-04 | A2 | pending |
| `t-20261205-56f0cd` | 父卡 | 2027-01-04 | A1+A2+A3 | claimed（进行中） |

里程碑：M1=12-12 供应商可配可用且密钥加密；M2=12-26 最小闭环 + 对照实验设计定稿；M3=01-04 面板运营 + 实验报告 + 父卡收口。

---

## 6. Guard / 失控防护（默认值，待账号主拍板项见 §8）

- `plan_hash = sha256(source_type | source_id | 规范化 plan JSON)`；同 source+plan_hash 唯一约束去重。
- `attempts ≤ 2`；超限 → `state=failed` + 结构化 `fail_code`。
- 置信度阈值：`confidence < 0.6` 或引用核验失败 → `state=review`（进人工队列，**不阻塞**后续 job）。
- 预算：单 job token 上限 + 每日预算（复用 `budget_left` 口径），超限转 pending 并记原因，**不静默丢弃**。
- 工具白名单：`read_source / write_extract / link_graph / obs_act / verify_citation / request_review`；
  **plan 之外的动作一律拒绝**。
- 并发：同 source 行锁/唯一约束，禁止重入。
- 开关：`nightly` 固定提示词路径默认关；事件管线为主，批处理 fallback 可一键切回。

---

## 7. 验收测试计划（逐条对应父卡 acceptance a~i）

- a) 本文件 + §2 修正即「冻结入库」证据。
- b) A1~A3 各自 acceptance 由父卡逐条验收（见各卡）。
- c) **最小闭环可复现**：一条 `queue_item` 从触发 → plan → 抽取 → 关联 → 观察合并 →
  `extract/graph` 写入 → `job=done`，全程 run_log/evidence 可查（A2 交付需附可复跑命令）。
- d) **对照实验报告**：20 条混合样本，指标定义先行（准确率=事实与原文一致性；覆盖=关键实体被关联比例；
  复核率=review 占比），旧 nightly vs 新管线，数字可复算；**未达标不许建议切默认**。
- e) nightly 开关两向切换演练记录 + 回滚步骤。
- f) 面板队列页可运营（重试/跳过/接管 + 审计）。
- g) 汇总 doc + 父卡 done。
- h) **每条关联均标注 `entity_key` 且存在于 `mem.entity_registry`**（A2 单测：未登记 entity_key 被拒写）。
- i) **至少 1 条「登记建议」示例**（构造未登记类型样本，验证不擅自扩类型）。

---

## 8. 风险与待拍板

**风险**
1. 供应商兼容：OpenAI 兼容 / OpenAI 原生 / Anthropic 格式差异（`mem.llm_vendor.meta` 已记 longcat 的 anthropic 端点）。
   对策：A1 连通性测试覆盖实际 `/chat/completions`；本地 Strata 兜底保留。
2. 循环失控：LLM 反复规划 → 用 plan_hash 去重 + attempts≤2 + token 预算 + 白名单。
3. 质量劣化：对照实验未达标 → 不切默认，nightly fallback 必须保留。
4. 安全：`llm_vendor.api_key` 明文（C3）→ A1 优先修复，避免新管线继续扩散。

**待拍板（父卡不代决）**
- 触发频率与合并窗口（建议：事件即时入队 + 5~10 分钟合并一跳；会话结束强制一跳）。
- review 阈值（建议 0.6）与每日 token 预算上限。
- A1 端点真源选 ①（llm_vendor）还是 ②（registry.json）——本文件推荐 ①。

---

## 9. 决策日志（decision_log）

- 2026-12-05 claim：父卡认领，note=已认领；冻结 spec v1 并修正 §2 四处现状偏差；三张子卡排期落库。
- 下一步：A1 开工（先修 C3 明文 + C1 消费链），父卡按 §7 逐条验收。
