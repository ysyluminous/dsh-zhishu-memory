-- t-20261202-0311d5 回滚：只删本次新增的告警表，不碰 mem.queue_item 与 collab_event。
begin;
drop index if exists mem.queue_alert_open_idx;
drop table if exists mem.queue_alert;
commit;
