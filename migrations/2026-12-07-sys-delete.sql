-- 2026-12-07 预删除台账 sys_delete
-- 用途：记录「待人工确认」的删除候选；panel 可查看该对象全部内容，并提供两个选项：
--      确认删除（从原表物理删除，记录归档到本表）/ 保留（标记为 kept）。
-- 设计：类型 + 类型 id 唯一定位对象；状态与档位分离；payload 存删除前的完整快照（JSON）。

create schema if not exists sys;

create table if not exists mem.sys_delete (
  id           text primary key,                -- sd-<随机>
  obj_type     text not null,                   -- conv / entity / doc / extract ...
  obj_id       text not null,                   -- 2242154 / conv:uuid / doc.decision:标题
  title        text not null default '',        -- 便于列表展示
  state        text not null default 'pending', -- pending(待确认) / deleted(已删) / kept(已保留) / expired
  bucket       text not null default 'manual_confirm', -- direct_del / manual_confirm / human_review
  reason       text not null default '',        -- 命中规则/来源 job
  source_job   text not null default '',        -- cleanup_report / relation_gap / manual ...
  payload      jsonb not null default '{}'::jsonb,  -- 删除前完整快照（原表行 + 关联统计）
  refs         jsonb not null default '{}'::jsonb,  -- 关联引用统计 {table: count}
  user_id      text not null default 'owner',
  created_at   timestamptz not null default now(),
  decided_at   timestamptz,
  decided_by   text,
  note         text not null default ''
);

comment on table mem.sys_delete is '预删除台账：待确认删除候选 + 已执行记录';
comment on column mem.sys_delete.state is 'pending=待人工确认 / deleted=已从原表删除 / kept=确认保留';

create unique index if not exists sys_delete_type_id_state
  on mem.sys_delete(obj_type, obj_id) where state = 'pending';
create index if not exists sys_delete_state on mem.sys_delete(state, created_at desc);
create index if not exists sys_delete_bucket on mem.sys_delete(bucket, created_at desc);

-- 面板可见性
grant select, update on mem.sys_delete to public;
