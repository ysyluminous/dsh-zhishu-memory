-- 2026-12-07 collab_event 枚举补 finish / progress（t-20261207-1a0c21，写回基建 F1）
--
-- 背景：审计 t-20261203-2a7c00 实测 mem.collab_event 的 CHECK 只有 22 项，
--       没有 finish / progress；app/collab.py 的 finish() 只能退化成
--       _event("note", {"done": true})，progress() 干脆不写事件。
--       「写回四件套」第 1 项（事件流可查）因此在物理上做不到。
-- 落地：只放宽 CHECK 白名单，补两个已存在语义的事件类型（不改表结构、不动历史行）。
--       枚举顺序沿用现有定义，新类型追加在末尾，便于和旧定义逐项比对。
-- 附带：mem.task_run_log 的 event CHECK 同样缺 'dispatch'（实测 dispatch 写 run_log
--       直接被 constraint 拒），本迁移一并补上——否则 F1 第 2 项物理上做不到。
-- 幂等：先 drop 后 add，重复执行安全。
-- 执行：psql -f 本文件（批红后执行）；回滚见同名 -rollback.sql。

alter table mem.collab_event drop constraint if exists collab_event_type_ck;
alter table mem.collab_event add constraint collab_event_type_ck
    check (type in ('dispatch','claim','heartbeat','handoff','timeout','reassign','sos','ack','ruling',
                    'rescue_start','rescue_done','escalate','note',
                    'blocked','claim_forced','dispatch_forced','timeout_skip',
                     'audit_pass','audit_conditional_pass','audit_reject','review_missing',
                     'task_update',
                     'finish','progress'));

comment on column mem.collab_event.type is
  'dispatch|claim|heartbeat|handoff|timeout|reassign|sos|ack|ruling|rescue_start|rescue_done|escalate|note|blocked|claim_forced|dispatch_forced|timeout_skip|audit_pass|audit_conditional_pass|audit_reject|review_missing|task_update|finish|progress（2026-12-07 补最后两项，t-20261207-1a0c21）';

alter table mem.task_run_log drop constraint if exists task_run_log_event_ck;
alter table mem.task_run_log add constraint task_run_log_event_ck
    check (event in ('claim','heartbeat','progress','finish','fail','timeout','handoff','reassign',
                     'escalate','import','blocked','claim_forced','dispatch_forced','timeout_skip',
                     'audit_pass','audit_conditional_pass','audit_reject','review_missing',
                     'task_update','dispatch'));

