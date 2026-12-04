# 使用数据口径（token / 用量 / 竞比 / 同步）

> 卡 t-20261204-2534a4。目的：把"用了多少、用得好不好"说清楚，避免各说各话。

## 1. 四组指标

| 组 | 表 | 粒度 | 关键字段 |
|---|---|---|---|
| **令牌用量** | `mem.token_daily` | 每天 × 每个 AI(bot) | `day, bot, calls, turn_calls, input_tokens, output_tokens, cache_read, cache_write, gate_calls, gate_chars, compactions, ctx_peak, ctx_peak_ratio` |
| **功能用量** | `mem.usage_counter` | 用户 × 指标 × 周期 | `user_id, metric, period, used` |
| **检索质量** | `mem.race_metric` | 每次评测(run) × 计划(plan) | `day, plan, run_id, q_total, hit3/hit10, mrr, ndcg10, p50_ms, p95_ms, gate_inject_rate, gate_false_rate, gate_miss_rate, subjective_avg` |
| **同步位点** | `mem.sync_state` | 每个同步任务一行 | `name, cursor, updated_at` |

## 2. 字段口径

### token_daily
- `calls`：当天模型调用次数；`turn_calls`：会话轮次调用数。
- `input_per_turn = input_tokens / turn_calls`；`cache_ratio = cache_read / (input_tokens + cache_read)`。
- `gate_chars / gate_calls`：记忆门控注入的字符数与次数，`gate_chars_per_turn` 是平均每轮注入量。
- `ctx_peak_ratio`：当天上下文峰值占上限的比例——**持续 > 0.8 就该考虑压缩/裁剪**。

### usage_counter
- `period` 建议 `day` 或 `month`；同一 `(user_id, metric, period)` 只有一行，累加即可。
- 该表**当前为空**：需要先在调用处埋点（见 §4）。

### race_metric
- `hit3_rate / hit10_rate`：前 3 / 前 10 命中率；`mrr`、`ndcg10`：排序质量。
- `gate_inject_rate`：门控注入比例；`gate_false_rate`：不该注入却注入；`gate_miss_rate`：该注入却没注入。
- `p50_ms / p95_ms`：召回延迟分位。`subjective_avg`：人工主观分（配合 `subjective_n` 计数）。
- `docs_gap_pct`：语料快照与线上文档的差口百分比。

### sync_state
- `cursor`：同步位点；`updated_at`：最近成功时间。**断链看这张表**：`updated_at` 距今越久，断得越久。

## 3. 查询示例

```sql
-- 最近 7 天：每 AI 的调用量与缓存命中率
select day, bot, calls, input_tokens, output_tokens,
       round(cache_read::numeric / nullif(input_tokens + cache_read, 0), 3) as cache_ratio
from mem.token_daily
where day >= current_date - 7
order by day desc, calls desc;

-- 哪几天上下文吃紧
select day, max(ctx_peak_ratio) as peak
from mem.token_daily
group by day having max(ctx_peak_ratio) > 0.8 order by day desc;

-- 同步是否断链
select name, cursor, updated_at, now() - updated_at as lag
from mem.sync_state order by updated_at;

-- 检索质量趋势（有数据时）
select day, plan, hit3_rate, hit10_rate, mrr, p95_ms
from mem.race_metric order by day desc limit 20;
```

## 4. 现有数据快照（2026-12-04）

| 表 | 行数 | 说明 |
|---|---|---|
| `token_daily` | 43 | 已有采集 |
| `usage_counter` | **0** | **未开启采集** |
| `race_metric` | **0** | **未开启评测** |
| `sync_state` | 3 | 3 个同步任务有位点 |

**开启方式**：
- `usage_counter`：在功能调用处 `insert ... on conflict (user_id,metric,period) do update set used = usage_counter.used + 1`；
  或跑一次性的埋点脚本回填。
- `race_metric`：跑检索评测（固定 query 集 + 语料快照）后写入，见 `docs/retrieval-lessons-2026-11-30.md`。
- `sync_state`：由同步脚本在每次成功后 upsert `cursor` 与 `updated_at`。

## 5. 相关

- [best-practices-and-pitfalls.md](best-practices-and-pitfalls.md)（坑 4：同步断链）
- [preset-import.md](preset-import.md)
