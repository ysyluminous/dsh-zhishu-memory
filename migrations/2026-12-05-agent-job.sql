-- 2026-12-05 · A2 管线核心：mem.agent_job（事件驱动 Agentic 循环的任务表）
-- 父卡 t-20261205-56f0cd / 子卡 t-20261205-9876c6
--
-- 语义：一条 queue_item / doc / conv 进来 → 生成一个 job（pending，带 source 快照 hash）
--       → planner 生成 JSON plan → executor 工具化执行 → guard 决定 done/review/failed。
-- 幂等：同 (user_id, source_type, source_id, plan_hash) 只允许一条 job。
-- 回滚：drop table mem.agent_job;
begin;

create table if not exists mem.agent_job (
    id          text primary key,
    user_id     text not null,
    source_type text not null,
    source_id   text not null,
    kind        text not null default 'queue_item',
    state       text not null default 'pending',
    priority    integer not null default 2,
    plan        jsonb not null default '{}'::jsonb,
    plan_hash   text not null default '',
    source_hash text not null default '',
    confidence  numeric,
    tokens      integer not null default 0,
    cost        numeric not null default 0,
    attempts    integer not null default 0,
    evidence    jsonb not null default '[]'::jsonb,
    fail_code   text not null default '',
    fail_msg    text not null default '',
    claimed_at  timestamptz,
    started_at  timestamptz,
    finished_at timestamptz,
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now()
);

create unique index if not exists agent_job_dedup_idx
    on mem.agent_job (user_id, source_type, source_id, plan_hash);

create index if not exists agent_job_state_idx
    on mem.agent_job (user_id, state, priority, created_at);

alter table mem.agent_job drop constraint if exists agent_job_state_ck;
alter table mem.agent_job add constraint agent_job_state_ck
    check (state in ('pending', 'running', 'review', 'done', 'failed'));

comment on table mem.agent_job is 'Agentic 管线任务表：事件触发→planner→executor→guard 的状态机';

commit;

select 'agent_job' as tbl, count(*) as rows from mem.agent_job;
