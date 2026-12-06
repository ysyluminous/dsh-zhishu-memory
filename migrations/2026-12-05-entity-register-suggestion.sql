-- 2026-12-05 · A2/A3 实体治理闭环：mem.entity_register_suggestion
--
-- 背景（spec 实体目录补丁）：planner 若提议未登记 entity_key，管线**不擅自扩类型**，
-- 只产出一条「登记建议」人工条目（不阻塞主流程），登记后自动可用。
-- 幂等：同 (user_id, proposed_key) 只留一条。
-- 回滚：drop table mem.entity_register_suggestion;
begin;
create table if not exists mem.entity_register_suggestion (
    id           text primary key,
    user_id      text not null,
    proposed_key text not null,
    reason       text not null default '',
    sample_job_id text not null default '',
    state        text not null default 'pending',
    created_at   timestamptz not null default now(),
    unique (user_id, proposed_key)
);
comment on table mem.entity_register_suggestion is '未登记实体类型·登记建议（人工流程）';
commit;
select 'entity_register_suggestion' as tbl, count(*) as rows from mem.entity_register_suggestion;
