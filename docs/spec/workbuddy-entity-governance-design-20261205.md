# WorkBuddy 实体治理设计 v1（C0 冻结稿）

> 卡：t-20261205-c2d8fa ｜ 父卡：t-20261205-5e3152 ｜ 执行：workbuddy（数据治理）
> 时间：2026-12-05 22:2x ｜ 状态：**设计冻结待评审**
> 依据拍板：账号主 2026-12-05 21:46（检索两通道 / 扩词表 / C1 先不删）、22:21（只加 project；五段用 extract.role）

---

## 0. 一句话结论

WorkBuddy 的 145 篇 md **不是散文堆，是"带结构的产物 + 叙事"**。治理策略：
**能复用就复用**——mem 现有 91 实体已覆盖 90% 落点；本次只新增 **1 个实体（workbuddy.project）+ 1 个字段（extract.role）**，
给 `mem.doc` 补 2 个溯源列（source_path/source_hash），其余全部走既有表。

---

## 1. 语料盘点（实测，可复算）

| 项 | 实测值 | 说明 |
|---|---|---|
| md 总数（排除 node_modules/.agents） | **145** | `find ~/WorkBuddy -name '*.md' ! -path '*/node_modules/*'` |
| 其中 pending-memory-\*.md | **1** | `pending-memory-20261128-k8v4.md` |
| 会话目录数 | ~60 | 时间戳目录 + Claw + spaces + automation-* |
| `.workbuddy/memory/*.md`（会话日志） | 10+ | 日期小节、叙事+数字+决策 |
| 全局 `~/.workbuddy` | MEMORY.md + 19 md | **不在 C1 迁移范围**（C2 注入处理） |
| 主要项目批次 | 4 | ① silk-scarf-film 视频工程 ② 2026-07-22 技能包 ③ 2026-11-19 伤寒论迁移+报告群 ④ 2026-11-23 方案群 |

### 1.1 四类典型小节模式

| 类型 | 判别特征 | 样例 |
|---|---|---|
| 产物型（占 ~85%） | 有标题+表格/分镜/清单/交付参数 | story-v4、storyboard、shot-prompts、frames-manifest、delivery |
| 报告型（~15%） | 现状表+数据+结论+证据 | zhishu-mcp 接入方案、模型改造施工单、复检报告 |
| 叙事型（1 篇） | kind/title/topics/source/anchor + 现象/根因/解法/结果/回退 | pending-memory-k8v4 |
| 日志型 | `# YYYY-MM-DD 工作日志` + `## 主题` | .workbuddy/memory/*.md |

---

## 2. 实体映射总表（WorkBuddy → mem）

| # | 本地实体 | 数量级 | entity_key | 物理表 | registry 动作 |
|---|---|---|---|---|---|
| 1 | 项目批次（silk-scarf-film…） | ~10 | **workbuddy.project** | mem.workbuddy_project | ✅ **新增（已登记，92 行）** |
| 2 | 会话/时间戳目录 | ~60 | conv（复用） | mem.conv | 复用 |
| 3 | 故事/分镜/提示词定稿 | ~36 | doc.artifact | mem.doc | 复用，version 串链 |
| 4 | 审核记录 | ~3 | doc.review | mem.doc | 复用 |
| 5 | 帧清单/交付单 | ~6 | doc.artifact / doc.report | mem.doc | 复用 |
| 6 | 方案/设计 | ~20 | doc.design | mem.doc | 复用 |
| 7 | 报告 | ~15 | doc.report | mem.doc | 复用 |
| 8 | 施工单/计划 | ~5 | doc.plan | mem.doc | 复用 |
| 9 | 脚本/SQL/py 产物 | ~30 | doc.artifact | mem.doc + mem.entity | 复用 |
| 10 | 叙事五段 | 1 篇×5 段 | extract.fact/decision（**+role**） | mem.extract | 复用，**加 role 列** |
| 11 | 会话工作日志 | ~10 | doc.event | mem.doc | 复用 |
| 12 | 技能包文档 | 36 | doc.skill / doc.doc | mem.doc | 复用 |

### 2.1 新增实体登记（已入库）

```sql
INSERT INTO mem.entity_registry (id,entity_key,name_cn,l1_category,l2_category,sort_order,
  description,primary_table,primary_key_col,lifecycle_cols,relations,is_source_of_truth,retention)
VALUES ('workbuddy.project','workbuddy.project','WorkBuddy 项目','内容','项目',50,
  'WorkBuddy 会话目录聚合出的项目容器，承载该项目全部产物与版本链',
  'mem.workbuddy_project','id',
  '{"project_kind":"video/migration/spec/report","session_count":"int","artifact_count":"int"}',
  '["part-of->conv","refs->doc.artifact","derives->doc.report"]','f','长期');
```

---

## 3. DDL（幂等，可整表回滚）

### 3.1 新表 mem.workbuddy_project

```sql
CREATE TABLE IF NOT EXISTS mem.workbuddy_project (
  id           text PRIMARY KEY,
  name         text NOT NULL,
  session_id   text,                       -- 关联 mem.conv.id（首个会话）
  project_kind text NOT NULL DEFAULT 'misc',-- video/migration/spec/report/misc
  summary      text NOT NULL DEFAULT '',
  source_dir   text NOT NULL,              -- 本地根目录（相对/绝对）
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now()
);
```
回滚：`DROP TABLE IF EXISTS mem.workbuddy_project;`

### 3.2 mem.extract 增加 role（承载五段叙事）

```sql
ALTER TABLE mem.extract ADD COLUMN IF NOT EXISTS role text NOT NULL DEFAULT '';
COMMENT ON COLUMN mem.extract.role IS '叙事段落角色：symptom/root_cause/solution/outcome/reuse_note（空=通用提取）';
CREATE INDEX IF NOT EXISTS extract_role_idx ON mem.extract (role);
```
回滚：`ALTER TABLE mem.extract DROP COLUMN IF EXISTS role;`

### 3.3 mem.doc 增加溯源列（C1 ETL 回溯用）

```sql
ALTER TABLE mem.doc ADD COLUMN IF NOT EXISTS source_path text NOT NULL DEFAULT '';
ALTER TABLE mem.doc ADD COLUMN IF NOT EXISTS source_hash text NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS doc_source_path_idx ON mem.doc (user_id, source_path);
```
回滚：两列 `DROP COLUMN IF EXISTS`。

> 注：`mem.doc.version`/`prev_id`/`doc_key` **已存在**，v1→v4 版本链直接复用，无需新增。

---

## 4. 字段级映射规范（C1 按图施工，不读代码）

### 4.1 通用列

| mem.doc 列 | 来源 |
|---|---|
| path | `workbuddy/<relpath>`（如 `workbuddy/2026-11-09-10-02-34/silk-scarf-film/01-story-v4.md`） |
| kind | 见 4.2 判定表 |
| title | 文件首行 `# 标题`，缺失取文件名 |
| body | 全文（含 frontmatter） |
| hash | sha256(原文) |
| visibility | `personal` |
| version | 文件名 `-vK` → K；无则 1 |
| prev_id | 同目录同前缀的 v(K-1) 路径（可空） |
| doc_key | `<project>/<artifact-type>/<name>`（如 `silk-scarf-film/story`） |
| source_path / source_hash | 本地绝对路径 + sha256 |

### 4.2 kind 判定表（按文件名/内容特征）

| 特征 | kind |
|---|---|
| `NN-story*` / `*定稿*` | artifact |
| `NN-storyboard*` / `分镜` | artifact |
| `NN-shot-prompts*` / `提示词` | artifact |
| `04-review-log` / `审核` | review |
| `05-frames-manifest` / `frames` | artifact |
| `06-delivery` / `交付` | report |
| `*方案*` / `*蓝图*` / `*接入方案*` | design |
| `*报告*` / `*复检*` / `*核查*` | report |
| `*施工单*` / `*todo*` / `*清单*` | plan |
| `SKILL.md` / `README*.md` | skill / doc |
| `.workbuddy/memory/*.md` | event |
| `pending-memory*` | （不入 doc 为主，拆 extract；如需留证据再入 doc=event） |

### 4.3 叙事五段 → mem.extract

| 段落 | role | kind |
|---|---|---|
| 现象 | symptom | fact |
| 根因 | root_cause | fact |
| 解法 | solution | decision |
| 结果 | outcome | fact |
| 复用要点 | reuse_note | summary |

每条 extract：`source_item_id = workbuddy:<doc.path>`，confidence 由抽取置信度填。

### 4.4 版本链（v1→v4）

同 `doc_key` 下，`version` 递增、`prev_id` 指向上一版 path；`mem.doc.version` 已有 CHECK？无，应用层保证。

---

## 5. 串联模型（边词全在已扩白名单内）

已扩 `_EDGE_RELATIONS`（规格卡 t-20261205-4602a2）：derives/plan/splits-to/governed-by/depends-on/refs/references/related/evidence/implements/executed-by/part-of/blocks + **solved_by/yields/reused_as/belongs_to/contains**。

```
conv (会话)
  └─ part-of ──> workbuddy.project
       ├─ contains ──> doc.artifact (story/storyboard/prompts/frames)
       │                 └─ derives ──> doc.report (delivery)
       ├─ yields ──> doc.review (04-review-log)
       ├─ solved_by ──> extract.decision(role=solution)
       ├─ reuses ──> extract.summary(role=reuse_note)
       └─ evidence ──> extract.fact(role=symptom/root_cause/outcome)
```
顶级实体（session/project）与知识条目全部可标 `entity_key`，满足 registry 强制条款第 5 条。

---

## 6. 混合检索方案（v1 两通道，向量留位）

**决策 1A**：本实例 pgvector 不可用（pg_available_extensions 无 vector），Qdrant 无 collection 且服务未接入。

- **通道 1 关键词**：`mem.doc` 已有 GIN trgm（body/title/path）；`mem.extract` 走 btree+trgm。
- **通道 2 图谱**：`mem.graph_edge` 沿边扩展（part-of/derives/contains…）。
- **合并公式（草案）**：`score = 0.6*trgm + 0.4*graph_hop_decay`， hop_decay=0.8^depth。
- **向量通道**：仅预留（未来加 vector 列/HNSW 或 Qdrant 接入），不进 v1 召回。
- **评测集**：20 条人工问题（C3 建），先冻结口径。

---

## 7. 防膨胀规则（建议升为 rule，本次随 C0 落地）

**新立实体四问**（全过才准登记）：
1. 有独立生命周期？（非他实体属性）
2. 会被独立查询/筛选/统计？
3. 有 ≥2 个自有属性？
4. 样本量 ≥3 个实例？

不满足 → 降级为字段/属性；拿不准 → 进 review，由账号主拍板。

---

## 8. 待拍板项

| # | 事项 | 建议 |
|---|---|---|
| 1 | 本设计是否冻结 | 冻结后 C1 才动正式库 |
| 2 | session 是否独立立实体 | 暂复用 conv，若 C1 发现目录≠conv 再议 |
| 3 | 检索权重 0.6/0.4 | C3 用评测集调优 |
