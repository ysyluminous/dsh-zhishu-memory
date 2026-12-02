-- 2026-12-02 任务依赖前置校验（t-20261202-b2f346）。
--
-- 目标：claim/dispatch 在 depends-on 前置非 done 时拒绝，并把「被阻塞」写进
-- mem.task_run_log。原有 event 白名单没有 blocked/强制旁路类事件，故扩展之。
-- 口径来源：t-20261202-7169f3（depends-on / blocks 边）。
--
-- 执行前需用户批红；回滚见 2026-12-02-task-deps-rollback.sql。
-- 幂等：drop + add，可重复执行。

alter table mem.task_run_log drop constraint if exists task_run_log_event_ck;
alter table mem.task_run_log add constraint task_run_log_event_ck
    check (event in ('claim','heartbeat','progress','finish','fail','timeout','handoff',
                     'reassign','escalate','import',
                     'blocked','claim_forced','dispatch_forced','timeout_skip',
                     'audit_pass','audit_conditional_pass','audit_reject','review_missing',
                     'task_update'));

-- 事件流同步扩展（blocked 等事件进 collab_event）。
alter table mem.collab_event drop constraint if exists collab_event_type_ck;
alter table mem.collab_event add constraint collab_event_type_ck
    check (type in ('dispatch','claim','heartbeat','handoff','timeout','reassign','sos','ack',
                    'ruling','rescue_start','rescue_done','escalate','note',
                    'blocked','claim_forced','dispatch_forced','timeout_skip',
                     'audit_pass','audit_conditional_pass','audit_reject','review_missing',
                     'task_update'));

commit;

select 'task_run_log_event_ck' as c, pg_get_constraintdef(oid)
  from pg_constraint
 where conrelid = 'mem.task_run_log'::regclass and conname = 'task_run_log_event_ck';
