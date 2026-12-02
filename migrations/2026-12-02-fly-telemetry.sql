-- 上下文遥测 v1（t-20261202-f1701c · idea df527cb2）
-- 每轮 gate 收口一行（订阅点 app/service.py::_gate_log 尾部），只读观测、零干预。
-- 回滚：见 migrations/2026-12-02-fly-telemetry-rollback.sql

create table if not exists mem.fly_ctx_turn (
  id                   bigserial primary key,
  user_id              text        not null default 'owner',
  source               text        not null default 'gate',   -- gate 入口来源（gate/fast/search…）
  conversation_id      text        not null default '',       -- 会话锚（空=无会话，不做压缩观测）
  turn                 int,                                    -- 轮次号（fast 路径宿主不传，可空）
  prompt_chars         int         not null default 0,        -- 本轮输入字符数（清洗后；token 字符代理）
  injected_chars       int         not null default 0,        -- 注入上下文字符数（水位代理，同 gate_log）
  hit_count            int         not null default 0,        -- 注入条数（同 gate_log.count 口径）
  compress_ratio       numeric(10,3),                          -- 注入/输入比 = injected/prompt
  peak_prompt_chars    int         not null default 0,        -- 会话内此前 prompt 峰值（压缩基线）
  compaction_suspected boolean     not null default false,    -- prompt 腰斩于峰值(≥300字) → 疑似压缩；v1 启发式，短轮次（如「继续」）有误报可能，只观测不干预
  compression_ratio    numeric(10,3),                          -- 疑似压缩时 压后/峰前
  latency_ms           int         not null default 0,
  stage_ms             jsonb,                                  -- 阶段耗时（同 gate_log.stage_ms）
  recall_mode          text        not null default '',
  slow                 boolean     not null default false,
  ok                   boolean     not null default true,
  error                text        not null default '',
  gate_log_id          bigint,                                 -- 关联 mem.gate_log.id
  created_at           timestamptz not null default now()
);

create index if not exists idx_fly_ctx_turn_conv
  on mem.fly_ctx_turn (user_id, conversation_id, created_at desc);
create index if not exists idx_fly_ctx_turn_time
  on mem.fly_ctx_turn (created_at desc);

-- ── 近 20 轮窗口视图：水位 / 压缩比 / 耗时（按会话聚合，供水位/压缩比指标使用）──
create or replace view mem.fly_ctx_window as
with ranked as (
  select t.*,
         row_number() over (partition by user_id, conversation_id
                            order by created_at desc) as rn
  from mem.fly_ctx_turn t
)
select user_id,
       conversation_id,
       count(*)                                            as turns,
       round(avg(prompt_chars))::int                       as avg_prompt_chars,
       max(prompt_chars)                                   as peak_prompt_chars,
       round(avg(injected_chars))::int                     as avg_injected_chars,
       max(injected_chars)                                 as peak_injected_chars,
       round(avg(compress_ratio), 3)                       as avg_compress_ratio,
       count(*) filter (where compaction_suspected)        as compactions,
       min(compression_ratio)                              as deepest_compression,
       round(avg(latency_ms))::int                         as avg_latency_ms,
       max(latency_ms)                                     as peak_latency_ms,
       count(*) filter (where slow)                        as slow_calls,
       count(*) filter (where not ok)                      as failed_calls,
       max(created_at)                                     as last_turn_at
from ranked
where rn <= 20 and conversation_id <> ''
group by user_id, conversation_id;

-- 查询口径备忘：
-- ① 会话水位趋势（逐轮）：
--    select turn, prompt_chars, injected_chars, compress_ratio, created_at
--      from mem.fly_ctx_turn where conversation_id='<会话id>' order by created_at;
-- ② 压缩事件：
--    select conversation_id, prompt_chars, peak_prompt_chars, compression_ratio, created_at
--      from mem.fly_ctx_turn where compaction_suspected order by created_at desc;
-- ③ 近 20 轮均值/峰值：select * from mem.fly_ctx_window order by last_turn_at desc;
