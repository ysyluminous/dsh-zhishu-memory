-- t-20261202-ca3471：/ai/doc 文档版本化（阶段一：只读展示，不改历史行、不做编辑写回）
-- 只加字段：doc_key（同一逻辑文档稳定键，口径复用 app/doc_version.py::topic_key 归一标题，
-- 与 doc_current 视图分组同源，不另立轮子）；version/prev_id 按 doc_key 内 updated_at 序推导。
-- 回滚见 2026-12-02-ca3471-doc-versioning-rollback.sql。

begin;

-- ① 三列（有默认值，旧行不受损）
alter table mem.doc
    add column if not exists doc_key  text not null default '',
    add column if not exists version  int  not null default 1,
    add column if not exists prev_id  text not null default '';

comment on column mem.doc.doc_key  is '同一逻辑文档稳定键=lower(trim(title))（topic_key 口径，与 doc_current 视图同源）；空标题回落 path';
comment on column mem.doc.version  is 'doc_key 组内版本号（按 updated_at 升序 1..n）；阶段一为物化快照，编辑写回属阶段二';
comment on column mem.doc.prev_id  is 'doc_key 组内上一版 path；首版为空串';

-- ② 回填（幂等可重跑；窗口函数推导，不动 body/hash）
with ranked as (
    select path,
           row_number() over (partition by user_id, lower(trim(coalesce(title, ''))) order by updated_at, path) as rn,
           lag(path)    over (partition by user_id, lower(trim(coalesce(title, ''))) order by updated_at, path) as prev_path
    from mem.doc
)
update mem.doc d
   set doc_key  = case when coalesce(trim(d.title), '') = '' then d.path
                       else lower(trim(d.title)) end,
       version  = r.rn,
       prev_id  = coalesce(r.prev_path, '')
  from ranked r
 where d.path = r.path;

-- ③ 链查询索引（doc_key 聚合 + 组内取版本链）
create index if not exists doc_user_dockey_idx
    on mem.doc (user_id, doc_key, updated_at);

commit;
