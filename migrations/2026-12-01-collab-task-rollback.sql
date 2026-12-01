-- 2026-12-01-collab-task 回滚：删除两张新表（含数据）。幂等。
drop index if exists mem.idx_collab_task_state;
drop index if exists mem.idx_collab_task_hb;
drop index if exists mem.idx_collab_event_ts;
drop index if exists mem.idx_collab_event_task;

drop table if exists mem.collab_task;
drop table if exists mem.collab_event;

commit;

select 'collab_task 剩余' as item, count(*) as n from information_schema.tables
 where table_schema='mem' and table_name='collab_task'
union all
select 'collab_event 剩余', count(*) from information_schema.tables
 where table_schema='mem' and table_name='collab_event';
