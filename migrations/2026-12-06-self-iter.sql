-- 连夜自我迭代：增量状态与日志（2026-12-06）
-- 设计：每个 job 一行，watermark 记录增量水位，done/failed/tokens 记录进度；
-- 执行器按 batch 推进，随时可中断续跑。

CREATE TABLE IF NOT EXISTS mem.self_iter_job (
  id           text primary key,          -- cleanup_report / extract_facts / relation_gap / summarize_missing
  name_cn      text not null,
  state        text not null default 'pending',  -- pending/running/done/failed/paused
  target       text not null default '',         -- 作用域说明
  watermark    text not null default '',         -- 增量水位（最大 id / 时间）
  total        int  not null default 0,
  done         int  not null default 0,
  failed       int  not null default 0,
  batch_size   int  not null default 20,
  tokens_used  int  not null default 0,          -- 估算消耗（prompt+completion）
  report_path  text not null default '',
  last_run_at  timestamptz,
  last_error   text not null default '',
  sort_order   int  not null default 0,
  updated_at   timestamptz not null default now()
);

CREATE TABLE IF NOT EXISTS mem.self_iter_log (
  id     bigserial primary key,
  job_id text not null,
  at     timestamptz not null default now(),
  level  text not null default 'info',
  msg    text not null default ''
);
CREATE INDEX IF NOT EXISTS self_iter_log_job ON mem.self_iter_log(job_id, id);

-- 候选清单（清理/关联等"待人工批准"的产物，绝不自动删改）
CREATE TABLE IF NOT EXISTS mem.self_iter_candidate (
  id         bigserial primary key,
  job_id     text not null,
  ckey       text not null,          -- 候选对象标识
  reason     text not null,          -- 命中规则
  detail     text not null default '',
  state      text not null default 'proposed',   -- proposed/approved/rejected
  created_at timestamptz not null default now()
);
CREATE INDEX IF NOT EXISTS self_iter_cand_job ON mem.self_iter_candidate(job_id, id);

-- 预置 job（幂等）
INSERT INTO mem.self_iter_job(id,name_cn,state,target,batch_size,sort_order) VALUES
  ('cleanup_report','垃圾会话候选报告','pending','mem.conv（只读，出报告不删）',50,1),
  ('relation_gap','关联缺口候选','pending','mem.edge/graph_edge vs entity_registry（只读）',50,2),
  ('summarize_missing','缺摘要补摘要','pending','mem.conv 无摘要/摘要过短',15,3),
  ('extract_facts','全库事实/实体抽取','pending','mem.conv → agent_job 管线',10,4)
ON CONFLICT (id) DO NOTHING;
