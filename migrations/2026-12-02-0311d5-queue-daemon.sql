-- t-20261202-0311d5：记忆队列 daemon——断档告警表。
-- 不改 mem.queue_item 结构（卡上 scope_not）；这是新增的告警台账。
-- 消化事件复用 mem.collab_event(type='note', task_id='queue-daemon')，不新建事件表。

begin;
create table if not exists mem.queue_alert (
    id               bigint generated always as identity primary key,
    user_id          text    not null default 'owner',
    kind             text    not null default 'stall',   -- stall=消化断档
    pending_count    int     not null default 0,
    hours_since_last numeric not null default 0,      -- 距最近一次消化的小时数；从未消化按最老 pending 年龄
    detail           text    not null default '',
    raised_at        timestamptz not null default now(),
    resolved_at      timestamptz,
    resolved_note    text    not null default '',
    constraint queue_alert_kind_ck check (kind in ('stall'))
);
comment on table mem.queue_alert is '队列消化断档告警（t-20261202-0311d5）：同类 open 告警去重，恢复消化自动 resolve';
create index if not exists queue_alert_open_idx
    on mem.queue_alert (user_id, kind) where resolved_at is null;
commit;
