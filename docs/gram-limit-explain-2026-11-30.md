# `_GRAM_LIMIT=12` 那条 SQL 的执行计划（2026-11-30）

## 一、目的

要求：谈索引之前，先用 `EXPLAIN (ANALYZE, BUFFERS)` 把那条「每 gram 一个 ilike」
的 SQL 打出来，确认耗时在**扫描**还是**解析/拼接**。本文只做这一步，不改任何代码、
不建任何索引。

## 二、方法

在临时容器 `mem-gram-verify`（镜像 `zhishu-mem-app:20261130` + 当前 HEAD 的
`service.py`/`query_clean.py`，连同一 pg16）里，用游标包装捕获 `search_personal`
真实执行的 SQL 与参数，再原样跑 `EXPLAIN (ANALYZE, BUFFERS)`。只读。

取样：定锚集里最长的两条 query（575 字 / 68 gram、551 字 / 80 gram）。

## 三、数据

### Q1：575 字 / 68 gram

| 表 | 阶段 | 计划 | 实际耗时 | Buffers(shared hit) |
|---|---|---|---|---|
| `mem.doc` | cover | Seq Scan doc（rows 13） | **699.6 ms** | 17988 |
| `mem.conv` | cover | Seq Scan conv（rows 1） | **137.6 ms** | 638 |

### Q2：551 字 / 80 gram

| 表 | 阶段 | 计划 | 实际耗时 | Buffers(shared hit) |
|---|---|---|---|---|
| `mem.doc` | cover | Seq Scan doc | **694.7 ms** | 19080 |
| `mem.conv` | cover | Seq Scan conv | **165.5 ms** | 638 |
| `mem.doc` | **OR 兜底** | Seq Scan doc，**4702 行全保留** | **8635.7 ms** | 83010 |
| `mem.conv` | OR 兜底 | Seq Scan conv（rows 2360） | **2241.7 ms** | 638 |

Planning Time 全程只有 1.7–13.1 ms。合计约 **12.5 s**，与单条检索 p90 11.2 s 吻合。

## 四、结论

1. **账在扫描，不在解析/拼接**：Planning 1.7–13 ms，Execution 数百毫秒到 8.6 秒；
   计划节点全是 `Seq Scan`，没有任何索引路径被选中。
2. **也不是 IO**：`Buffers: shared hit` 全程命中（83010 ≈ 650MB 缓冲），没有读盘。
3. **最大头是 `search_personal` 的 OR 兜底轮**（`service.py:577` `if len(out) < 3 and
   len(terms) > 1`）：cover 轮只召回 1 条 → 触发 OR，而 OR 是「任一 gram 命中」，
   4702 行**全保留**，然后对每一行算 80 个 gram 的 `word_similarity`×2 + `density`，
   8.6 秒就花在这里。
4. **纯建 `pg_trgm` GIN 索引预期收益有限，不作为主方案**（2026-11-30 批复确认，
   写死在此，避免日后有人翻出这份 EXPLAIN 说「当初不是要建索引吗」）：OR 条件的选择性
   极差（4702/4702 全命中），索引能少扫的行本来就少；而 WHERE 之后对每行算完整排序表达式
   这段，索引帮不上。影子索引的四组数照量，量完若确实收益有限，就记「不建」，不为做而做。

## 五、下一步（按四步，未开工）

1. 影子索引只在**临时库/临时容器**建，不碰 `mem` 生产库；
2. 同时量「两阶段查询」——先按 ilike 粗筛候选并限行数，再对候选算 score——
   这是 EXPLAIN 指出的真正杠杆，比单纯加索引更直接；
3. 交四组数再报批：建索引耗时、索引大小、改前改后 p50/p90、召回不变；
4. **`_GRAM_LIMIT=12` 在修法确定前保持不动**，不一边量一边改。

出处：临时容器 `mem-gram-verify`（41096）；捕获脚本 `explain_probe2.py`；
`service.py:577`（OR 兜底触发）、`:395-454`（排序表达式）。
