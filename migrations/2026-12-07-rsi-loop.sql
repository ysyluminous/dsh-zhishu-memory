-- 2026-12-07 持续 RSI 飞轮
-- rsi_metric：飞轮指标快照（每次评估一行），用于看趋势、判断该做什么
-- rsi_plan ：pi 生成的 RSI 行动项；由 pi-a/pi-b 领取执行，支持回写结果

create table if not exists mem.rsi_metric (
  id          bigint generated always as identity primary key,
  at          timestamptz not null default now(),
  metric      text not null,        -- structured_rate / entity_key_cov / isolated_pct / conv_zero_pct ...
  value       numeric not null,
  detail      jsonb not null default '{}'::jsonb,
  source      text not null default 'rsi'
);
create index if not exists rsi_metric_name_at on mem.rsi_metric(metric, at desc);

create table if not exists mem.rsi_plan (
  id          text primary key,     -- rp-<hex>
  agent_id    text not null default '',
  title       text not null,
  kind        text not null default 'improve',   -- improve / monitor / cleanup / link
  state       text not null default 'pending',   -- pending/running/done/failed/kept
  priority    int not null default 3,            -- 1 最高
  rationale   text not null default '',          -- 为什么做（引用指标）
  payload     jsonb not null default '{}'::jsonb,
  result      text not null default '',
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  claimed_by  text not null default ''
);
create index if not exists rsi_plan_state on mem.rsi_plan(state, priority, created_at);
