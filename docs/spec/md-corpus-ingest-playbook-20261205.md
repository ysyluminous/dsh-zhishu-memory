# Markdown 语料入库 mem · 复用手册（ingest_md_corpus）

> 来源：收编项目 C1（t-20261205-1f0882，WorkBuddy→mem）
> 通用化：本手册与 `tools/ingest_md_corpus.py` **不绑定 WorkBuddy**，任意机器/任意项目的 md 文档族都能用。
> 冻结设计：`spec/workbuddy-entity-governance-design-20261205.md`
> 时间：2026-12-05 ｜ 维护：数据治理线

---

## 1. 这套东西解决什么

任何 AI 工具都会在本地留一堆 markdown（会话产物、报告、方案、施工单、日志……）。
它们价值高但**不可检索、不可复用**。本工具把任意目录的 md 一次性/增量治理进 zhishu memory：

```
<任意根目录>/*.md
   │  ingest_md_corpus.py
   ▼
mem.doc          全文证据层（可搜，trgm 索引）
mem.extract      五段叙事结构化（role=symptom/root_cause/solution/outcome/reuse_note）
mem.workbuddy_file  增量水位（sha256，防重复）
```

---

## 2. 实体怎么沉淀（核心结论）

**不要一上来就新增实体。** 90% 的 md 就是「带结构的产物」，mem 现有实体已能承载。

| md 里的东西 | 落到哪个 entity_key | 表 |
|---|---|---|
| 报告/方案/施工单/产物全文 | `doc.report`/`doc.design`/`doc.plan`/`doc.artifact` | mem.doc |
| 版本链（-v1..v4） | 同上 + `doc.version`/`prev_id` | mem.doc |
| 现象/根因/解法/结果/复用要点 | `extract.fact/decision/summary` + **`role`** | mem.extract |
| 项目容器（多个会话/批次聚合） | `workbuddy.project` | mem.workbuddy_project |
| 会话 | `conv`（复用） | mem.conv |

### 2.1 新立实体的四问（防膨胀铁律）
1. 有独立生命周期？（不是别的实体的属性）
2. 会被独立查询/筛选/统计？
3. 有 ≥2 个自有属性？
4. 样本量 ≥3 个实例？

**四条全过才准登记**；不满足 → 降级为字段/属性；拿不准 → 进 review，账号主拍板。

---

## 3. kind 判定规则（可插拔）

见脚本 `RULES`（按文件名正则，顺序=优先级）：

| 特征 | kind |
|---|---|
| pending-memory / 复盘 | event |
| review-log / 审核记录 | review |
| storyboard / 分镜 / shot-prompts / frames | artifact |
| delivery / 交付 | report |
| 方案 / 蓝图 / 接入 | design |
| 报告 / 复检 / 核查 | report |
| 施工单 / 计划 / 清单 / todo | plan |
| `.workbuddy/memory/*.md`、`pending-memory` | event |
| 定稿 / story / 脚本 | artifact |
| README | doc |
| 规范/协议/原则/标准/流程/指南/说明/spec | spec |
| 其它 | doc |

> 换项目时一般只需调 `RULES` 与 `--prefix`。

---

## 4. 怎么用（3 步）

```bash
# ① 预览（不写库）
python tools/ingest_md_corpus.py --dry-run --root <你的目录>

# ② 正式写入（幂等；重复跑只处理变化的文件）
python tools/ingest_md_corpus.py --apply --root <你的目录> [--prefix mydocs]

# ③ 仅补拆五段叙事（不重写 doc）
python tools/ingest_md_corpus.py --apply --root <你的目录> --extract-narrative
```

参数：
- `--root`：任意绝对/相对路径（多电脑各自指向自己的语料目录）
- `--prefix`：mem.doc.path 前缀，默认 `workbuddy`；别的机器可用 `machineB`、`projectX`
- `--force`：忽略 hash 水位强制重解析（改了 kind 规则后用）

---

## 5. 字段映射（速查）

| mem.doc | 来源 |
|---|---|
| path | `<prefix>/<rel>` |
| title | 首个 `# 标题`，缺则文件名 |
| body | 全文 |
| hash / source_hash | sha256(原文) |
| version / prev_id | 文件名 `-vK`；前一版同前缀路径 |
| doc_key | `<项目>/<kind>/<stem>` |
| visibility | personal |

| mem.extract | 来源 |
|---|---|
| source_item_id | 对应 doc.path |
| role | symptom/root_cause/solution/outcome/reuse_note |
| kind | fact/fact/decision/fact/summary |

---

## 6. 安全边界（复用者必守）
- **只增不删源**：本工具永不删本地文件；删除走独立审核卡（复核→清单→reviewer 通过→同盘 .trash）。
- 禁 `docker compose down`/重建容器（会停 pg16）。
- 含中文路径**禁用 PowerShell** 读写（编码损坏），用 bash/python。
- 密钥不落明文，只写"在哪个库/哪张表"。
- 迁移内容仅 `visibility=personal`。

---

## 7. 本次落地记录（WorkBuddy 实例）
- 145 篇 md 入库；hash 零不一致；二次运行 0 变更；抽样 10/10 一致；版本链正确。
- registry 91→92（新增 workbuddy.project）；DDL：mem.workbuddy_project、extract.role、doc.source_path/source_hash。
