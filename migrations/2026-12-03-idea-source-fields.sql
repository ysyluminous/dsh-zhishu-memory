-- 2026-12-03 思路沉淀闭环：mem.idea 加来源三字段（t-20261203-7e39f4）
-- 规则 cloud/owner/20261203-95c45e64；TABLE_REUSE_FIRST（只扩 mem.idea，不新建平行表）

alter table mem.idea add column if not exists source_ai text not null default '';
alter table mem.idea add column if not exists task_id text not null default '';
alter table mem.idea add column if not exists run_log_ref text not null default '';

create index if not exists idx_idea_task_created on mem.idea (task_id, created_at desc);
create index if not exists idx_idea_source_ai on mem.idea (source_ai);

commit;