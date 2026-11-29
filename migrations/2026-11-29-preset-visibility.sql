-- 2026-11-29 预设在线化：mem.doc 加可见性列，公开预设随 init.sql 分发
-- 执行：docker exec -i zhishu-mem-pg psql -U postgres -d mem < migrations/2026-11-29-preset-visibility.sql

begin;

alter table mem.doc add column if not exists visibility text not null default 'personal';
alter table mem.doc drop constraint if exists doc_visibility_check;
alter table mem.doc add constraint doc_visibility_check check (visibility in ('public','personal'));

create index if not exists doc_visibility_idx on mem.doc (visibility, kind, updated_at desc);

-- 预设本体注册表：哪些 key 属于系统预设（在线管理入口用）
create table if not exists mem.preset_registry (
  key text primary key,
  kind text not null default 'doc',          -- doc | prompt_template | prompt_library
  ref text not null,                          -- doc path 或模板 key
  group_name text not null default 'general',-- flow | template | pack | prompt | rule
  enabled boolean not null default true,
  note text not null default '',
  updated_at timestamptz not null default now()
);

commit;
