-- 回滚 2026-12-02-task-deps.sql：恢复原 event 白名单。

alter table mem.task_run_log drop constraint if exists task_run_log_event_ck;
alter table mem.task_run_log add constraint task_run_log_event_ck
    check (event in ('claim','heartbeat','progress','finish','fail','timeout','handoff',
                     'reassign','escalate','import'));

alter table mem.collab_event drop constraint if exists collab_event_type_ck;
alter table mem.collab_event add constraint collab_event_type_ck
    check (type in ('dispatch','claim','heartbeat','handoff','timeout','reassign','sos','ack',
                    'ruling','rescue_start','rescue_done','escalate','note'));

commit;
