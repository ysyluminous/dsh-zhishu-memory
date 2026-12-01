-- 2026-12-01 用户定：多 AI 协作指挥台第二批——抗卡死 + 会救援。
-- 目标：把「派单/认领/心跳/超时改派/SOS/救援」从一次性动作升级为可追踪的任务与事件流。
--
-- 两张新表（mem schema，均带 user_id，幂等）：
--   mem.collab_task  协作任务：自动主控派单的最小工作单元（含心跳与重派次数）
--   mem.collab_event 事件流：dispatch/claim/heartbeat/handoff/timeout/reassign/sos/ack/rescue/escalate
--
-- 执行前需用户批红；回滚见 2026-12-01-collab-task-rollback.sql。
-- 任务与看板的关系：parent_card 冗余指向 mem.task_board.id，双向可对照（不建外键，避免锁竞争）。

-- ── 1) 协作任务 ─────────────────────────────────────────────────────────────
create table if not exists mem.collab_task (
    id           text primary key,                         -- t-<yyyymmdd>-<rand>
    user_id      text        not null default 'owner',
    title        text        not null,
    kind         text        not null default 'task',       -- task | rescue
    capability   text        not null default '',          -- 需求能力标签，供派单匹配
    requirement  text        not null default '',
    state        text        not null default 'pending',   -- pending|dispatched|claimed|running|done|failed|reassigned|escalated|cancelled
    ai_id        text        not null default '',          -- 当前承接 AI
    attempt      integer     not null default 0,
    max_attempt  integer     not null default 2,           -- 同一任务最多改派 2 次（沿用「两次即止」铁律）
    heartbeat_at timestamptz,                              -- 最后一次心跳
    claimed_at   timestamptz,
    finished_at  timestamptz,
    fail_code    text        not null default '',          -- timeout | handoff | crash
    fail_msg     text        not null default '',
    anchor       text        not null default '',          -- 完成证据（文件:行号 / session / 命令原文）
    parent_card  text        not null default '',          -- 关联 mem.task_board.id
    created_at   timestamptz not null default now(),
    updated_at   timestamptz not null default now()
);

alter table mem.collab_task drop constraint if exists collab_task_state_ck;
alter table mem.collab_task add constraint collab_task_state_ck
    check (state in ('pending','dispatched','claimed','running','done','failed','reassigned','escalated','cancelled'));
alter table mem.collab_task drop constraint if exists collab_task_kind_ck;
alter table mem.collab_task add constraint collab_task_kind_ck
    check (kind in ('task','rescue'));

create index if not exists idx_collab_task_state on mem.collab_task (user_id, state);
create index if not exists idx_collab_task_hb on mem.collab_task (heartbeat_at);

comment on table mem.collab_task is
'2026-12-01 多AI协作：协作任务（自动主控派单/心跳/超时改派）';

-- ── 2) 事件流 ───────────────────────────────────────────────────────────────
create table if not exists mem.collab_event (
    id       bigserial primary key,
    user_id  text        not null default 'owner',
    ts       timestamptz not null default now(),
    type     text        not null,                          -- dispatch|claim|heartbeat|handoff|timeout|reassign|sos|ack|ruling|rescue_start|rescue_done|escalate|note
    from_ai  text        not null default '',
    to_ai    text        not null default '',
    task_id  text        not null default '',
    payload  jsonb       not null default '{}'::jsonb
);

alter table mem.collab_event drop constraint if exists collab_event_type_ck;
alter table mem.collab_event add constraint collab_event_type_ck
    check (type in ('dispatch','claim','heartbeat','handoff','timeout','reassign','sos','ack','ruling',
                    'rescue_start','rescue_done','escalate','note'));

create index if not exists idx_collab_event_ts on mem.collab_event (user_id, ts desc);
create index if not exists idx_collab_event_task on mem.collab_event (task_id);

comment on table mem.collab_event is
'2026-12-01 多AI协作：事件流（谁派的、谁接的、何时 SOS/救援/升级）';

commit;

select 'collab_task' as t, count(*) from information_schema.tables
 where table_schema='mem' and table_name='collab_task'
union all select 'collab_event', count(*) from information_schema.tables
 where table_schema='mem' and table_name='collab_event';
