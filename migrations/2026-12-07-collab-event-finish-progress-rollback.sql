-- 回滚 2026-12-07 collab_event 枚举补 finish / progress（t-20261207-1a0c21）
--
-- 回到 2026-12-07 之前的口径：CHECK 只有原 22 项。
-- 先决条件：库里不得存在 type in ('finish','progress') 的行，否则 add constraint 会失败。
--   查：select type, count(*) from mem.collab_event where type in ('finish','progress') group by type;
--   处置（二选一，需人工确认）：删这些行，或先 update 成 'note' 再回滚。
-- 幂等：drop if exists + add，重复执行安全；注释同样回落到旧描述。

alter table mem.collab_event drop constraint if exists collab_event_type_ck;
alter table mem.collab_event add constraint collab_event_type_ck
    check (type in ('dispatch','claim','heartbeat','handoff','timeout','reassign','sos','ack','ruling',
                    'rescue_start','rescue_done','escalate','note',
                    'blocked','claim_forced','dispatch_forced','timeout_skip',
                     'audit_pass','audit_conditional_pass','audit_reject','review_missing',
                     'task_update'));

comment on column mem.collab_event.type is
  'dispatch|claim|heartbeat|handoff|timeout|reassign|sos|ack|ruling|rescue_start|rescue_done|escalate|note|blocked|claim_forced|dispatch_forced|timeout_skip|audit_pass|audit_conditional_pass|audit_reject|review_missing|task_update（2026-12-07 回滚到补 finish/progress 之前）';

-- task_run_log 一并回到没有 'dispatch' 的旧口径
-- （先决条件：库里不得有 event='dispatch' 的行，否则 add constraint 会失败）。
alter table mem.task_run_log drop constraint if exists task_run_log_event_ck;
alter table mem.task_run_log add constraint task_run_log_event_ck
    check (event in ('claim','heartbeat','progress','finish','fail','timeout','handoff','reassign',
                     'escalate','import','blocked','claim_forced','dispatch_forced','timeout_skip',
                     'audit_pass','audit_conditional_pass','audit_reject','review_missing',
                     'task_update'));
