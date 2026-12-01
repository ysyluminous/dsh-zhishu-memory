-- 2026-12-01-collab 回滚：删除三张新表及其约束/索引。
-- 注意：会连同表内数据一起删掉（画像、名单、通知）。执行前请确认不需要保留。
-- 回滚同样幂等（if exists）。

drop index if exists mem.idx_sys_message_inbox;
drop index if exists mem.idx_sys_message_modal;
drop index if exists mem.idx_ai_roster_dispatch;
drop index if exists mem.idx_allow_deny_lookup;

drop table if exists mem.sys_message;
drop table if exists mem.ai_roster;
drop table if exists mem.allow_deny_rule;

commit;

select 'sys_message 剩余' as item, count(*) as n from information_schema.tables
 where table_schema='mem' and table_name='sys_message'
union all
select 'ai_roster 剩余', count(*) from information_schema.tables
 where table_schema='mem' and table_name='ai_roster'
union all
select 'allow_deny_rule 剩余', count(*) from information_schema.tables
 where table_schema='mem' and table_name='allow_deny_rule';
