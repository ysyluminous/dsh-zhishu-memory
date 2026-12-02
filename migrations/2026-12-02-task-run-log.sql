-- 2026-12-02 任务执行日志真源：mem.task_run_log + 状态机原子防重（t-20261202-6a183f）。
--
-- 目标：任何任务任意时刻可从日志回答「哪个模型/哪个AI/什么时间/执行方式/
-- 完成了哪些/未完成哪些/验收结果」。claim/finish/heartbeat/handoff/timeout_sweep
-- 全部联动写日志；claim 用条件 update + rowcount 判定做数据库层原子防重。
--
-- 执行前需用户批红；回滚见 2026-12-02-task-run-log-rollback.sql。
-- 幂等：全部 if not exists，可重复执行。

create table if not exists mem.task_run_log (
    id               bigserial primary key,
    user_id          text        not null default 'owner',
    task_id          text        not null,
    run_id           text        not null default '',
    seq              integer     not null default 0,
    ai_id            text        not null default '',
    model            text        not null default '',
    vendor           text        not null default '',
    tool             text        not null default '',
    via              text        not null default '',
    event            text        not null default '',
    state_before     text        not null default '',
    state_after      text        not null default '',
    done_items       jsonb       not null default '[]'::jsonb,
    undone_items     jsonb       not null default '[]'::jsonb,
    acceptance_result jsonb      not null default '{}'::jsonb,
    anchor           text        not null default '',
    note             text        not null default '',
    started_at       timestamptz not null default now(),
    ended_at         timestamptz
);

alter table mem.task_run_log drop constraint if exists task_run_log_event_ck;
alter table mem.task_run_log add constraint task_run_log_event_ck
    check (event in ('claim','heartbeat','progress','finish','fail','timeout','handoff',
                     'reassign','escalate','import'));

create index if not exists idx_task_run_log_task on mem.task_run_log (user_id, task_id, id);
create index if not exists idx_task_run_log_ai on mem.task_run_log (user_id, ai_id, started_at desc);

comment on table mem.task_run_log is
'2026-12-02 任务执行日志：谁/哪个模型/什么时间/执行方式/完成项/未完成项/验收结果';

commit;

select 'task_run_log' as t, count(*) from information_schema.tables
 where table_schema='mem' and table_name='task_run_log';