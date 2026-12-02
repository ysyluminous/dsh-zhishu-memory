-- t-20261202-ca3471 回滚：只删本次加的三列与索引，不碰任何业务行。
begin;
drop index if exists mem.doc_user_dockey_idx;
alter table mem.doc
    drop column if exists doc_key,
    drop column if exists version,
    drop column if exists prev_id;
commit;
