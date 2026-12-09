-- 2026-12-07 · 活表 R1（t-20261207-1481f3）：prompt_template 扩成 recipe、agent_job 扩成活表
-- 口径：不新建表（TABLE_REUSE_FIRST）；只补列 + 幂等唯一约束 + 索引。
-- 幂等：add column if not exists；约束/索引 do-block 判存在或 if not exists。回滚见同名 -rollback.sql。
-- 背景：账号主要「配一个模型/prompt 就能自己跑」的活表——prompt_template 已是准 recipe，
--       agent_job 已是准活表，缺的是 recipe 的执行参数和 job 的归属/产物指针，故补列复用。
begin;

-- ① prompt_template 补 6 列（recipe 执行参数）
alter table mem.prompt_template add column if not exists selector_sql  text;
alter table mem.prompt_template add column if not exists agent_post    text;
alter table mem.prompt_template add column if not exists batch_size    integer not null default 20;
alter table mem.prompt_template add column if not exists concurrency   integer not null default 1;
alter table mem.prompt_template add column if not exists output_target text;
alter table mem.prompt_template add column if not exists retry_max     integer not null default 2;

comment on column mem.prompt_template.selector_sql  is '选材 SQL（recipe 用）：从活表/实体里挑本批要处理的行，返回 id 列表';
comment on column mem.prompt_template.agent_post    is '该 recipe 绑定的岗位：auditor/worker/scout/batch（空=不限）';
comment on column mem.prompt_template.batch_size    is '每批条数（默认 20）';
comment on column mem.prompt_template.concurrency   is '并发度（默认 1）';
comment on column mem.prompt_template.output_target is '产物落点（表/字段/路径口径，空=由调度决定）';
comment on column mem.prompt_template.retry_max     is '单项重试上限（默认 2）';

-- agent_post 取值约束（幂等：先删再建；旧数据为 null 不拦截）
alter table mem.prompt_template drop constraint if exists prompt_template_agent_post_ck;
alter table mem.prompt_template add constraint prompt_template_agent_post_ck
  check (agent_post is null or agent_post in ('auditor','worker','scout','batch'));

-- ② agent_job 补 5 列（活表归属与产物指针）
alter table mem.agent_job add column if not exists recipe_key text;
alter table mem.agent_job add column if not exists batch_id   text;
alter table mem.agent_job add column if not exists model      text;
alter table mem.agent_job add column if not exists output_ref text;
alter table mem.agent_job add column if not exists progress   jsonb not null default '{}'::jsonb;

comment on column mem.agent_job.recipe_key is '归属 recipe（mem.prompt_template.key）';
comment on column mem.agent_job.batch_id   is '批次号（同一轮物化的批次标识）';
comment on column mem.agent_job.model      is '本 job 实际使用的模型';
comment on column mem.agent_job.output_ref is '产物指针（行/文件/表记录的定位）';
comment on column mem.agent_job.progress   is '执行进度（jsonb，默认 {}）';

-- ③ 幂等唯一约束：同 (source_type, source_id, recipe_key, source_hash) 只物化一次
-- 已于 2026-12-07 跑查重：dup_by_3 = 0（source_type/source_id/source_hash 无重复），故建完整唯一约束。
-- 注：recipe_key 为 NULL 的旧行按 Postgres 默认「NULL 各自不同」不参与去重，不会回拦历史数据。
do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'agent_job_recipe_dedup_uniq'
      and conrelid = 'mem.agent_job'::regclass
  ) then
    alter table mem.agent_job
      add constraint agent_job_recipe_dedup_uniq
      unique (source_type, source_id, recipe_key, source_hash);
  end if;
end $$;

-- ④ 索引
create index if not exists agent_job_state_priority_idx on mem.agent_job (state, priority);
create index if not exists agent_job_recipe_state_idx   on mem.agent_job (recipe_key, state);
create index if not exists agent_job_claimed_at_idx     on mem.agent_job (claimed_at);

commit;

-- 自检回读：应各返回 6 / 5
select 'prompt_template.recipe_cols' as chk, count(*) as n
  from information_schema.columns
 where table_schema = 'mem' and table_name = 'prompt_template'
   and column_name in ('selector_sql','agent_post','batch_size','concurrency','output_target','retry_max')
union all
select 'agent_job.live_cols', count(*)
  from information_schema.columns
 where table_schema = 'mem' and table_name = 'agent_job'
   and column_name in ('recipe_key','batch_id','model','output_ref','progress');
