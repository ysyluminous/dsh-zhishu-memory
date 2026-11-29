-- 2026-11-29 预设在线化 回滚
begin;
drop table if exists mem.preset_registry;
drop index if exists mem.doc_visibility_idx;
alter table mem.doc drop constraint if exists doc_visibility_check;
alter table mem.doc drop column if exists visibility;
commit;
