-- rollback: 2026-12-07-live-table-recipe-job.sql（只拆结构，不动数据）
-- 幂等：drop ... if exists。先拆依赖（唯一约束/索引），再拆列。
begin;

-- agent_job：先拆索引、唯一约束，再拆列（唯一约束引用 recipe_key，必须先拆）
drop index if exists mem.agent_job_claimed_at_idx;
drop index if exists mem.agent_job_recipe_state_idx;
drop index if exists mem.agent_job_state_priority_idx;
alter table mem.agent_job drop constraint if exists agent_job_recipe_dedup_uniq;
alter table mem.agent_job drop column if exists progress;
alter table mem.agent_job drop column if exists output_ref;
alter table mem.agent_job drop column if exists model;
alter table mem.agent_job drop column if exists batch_id;
alter table mem.agent_job drop column if exists recipe_key;

-- prompt_template：先拆取值约束，再拆 6 列
alter table mem.prompt_template drop constraint if exists prompt_template_agent_post_ck;
alter table mem.prompt_template drop column if exists retry_max;
alter table mem.prompt_template drop column if exists output_target;
alter table mem.prompt_template drop column if exists concurrency;
alter table mem.prompt_template drop column if exists batch_size;
alter table mem.prompt_template drop column if exists agent_post;
alter table mem.prompt_template drop column if exists selector_sql;

commit;
