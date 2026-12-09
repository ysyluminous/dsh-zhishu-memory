-- 2026-12-09 派单修复（t-20261209-87167d）：离线渠道不派单 + 超时回收 + 手动通道
--
-- 背景：worker 干完活，卡片被改派给 trae-cn（health_status 长期 ok 但实际离线、
--       无 last_seen），progress/finish 归属校验全部被拒，卡永远挂 dispatched
--       （真实发生 3+ 次；timeout_sweep 超时后 _fail_task 又用 _pick_ai 改派
--       给同一个离线渠道）。
-- 落地：ai_roster 加 manual_only（手动通道标记，true=不参与自动派单）
--       + last_seen_at（在线心跳时间，claim/heartbeat/progress 时刷新）；
--       _pick_ai 只派 health_status='ok' 且 last_seen_at 在 2h 内的渠道。
-- 应用侧改动：app/collab.py（_pick_ai/claim/heartbeat/progress/_fail_task/
--       timeout_sweep/finish force_close）+ app/mcp_server.py（finish 暴露 force）。
-- 幂等：add column if not exists，可重跑；不动存量数据。
alter table mem.ai_roster add column if not exists manual_only boolean not null default false;
alter table mem.ai_roster add column if not exists last_seen_at timestamptz;

comment on column mem.ai_roster.manual_only is
  '手动通道标记（t-20261209-87167d）：true=只允许人工指定派单，_pick_ai 自动派单排除';
comment on column mem.ai_roster.last_seen_at is
  '在线心跳时间（t-20261209-87167d）：claim/heartbeat/progress 时刷新；超过 2h 视为离线，不参与自动派单';

-- 事件约束扩（幂等 drop+add）：新代码会写 reclaim/force_close 事件，
-- 原约束不含会直接违反 check 约束崩掉。
alter table mem.task_run_log drop constraint if exists task_run_log_event_ck;
alter table mem.task_run_log add constraint task_run_log_event_ck
  check (event = ANY (ARRAY['claim','heartbeat','progress','finish','fail','timeout',
    'handoff','reassign','escalate','import','blocked','claim_forced','dispatch_forced',
    'timeout_skip','audit_pass','audit_conditional_pass','audit_reject','review_missing',
    'task_update','dispatch','reclaim','force_close']));

alter table mem.collab_event drop constraint if exists collab_event_type_ck;
alter table mem.collab_event add constraint collab_event_type_ck
  check (type = ANY (ARRAY['dispatch','claim','heartbeat','handoff','timeout','reassign',
    'sos','ack','ruling','rescue_start','rescue_done','escalate','note','blocked',
    'claim_forced','dispatch_forced','timeout_skip','audit_pass','audit_conditional_pass',
    'audit_reject','review_missing','task_update','finish','progress',
    'reclaim','force_close']));

