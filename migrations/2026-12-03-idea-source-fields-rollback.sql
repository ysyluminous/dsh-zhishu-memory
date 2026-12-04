-- rollback: 2026-12-03-idea-source-fields.sql（只拆结构，不动数据）
drop index if exists idx_idea_task_created;
drop index if exists idx_idea_source_ai;
alter table mem.idea drop column if exists source_ai;
alter table mem.idea drop column if exists task_id;
alter table mem.idea drop column if exists run_log_ref;