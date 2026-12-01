-- mem.item_state 全库通用状态台账
-- 迁移日期：2026-11-30
-- 归属：memory-mcp（mem 库）· 需求方：用户 2026-11-30 拍板（七维量化评分 4.01/5）
-- 出处：docs/ops/item-state-decision-20261130.md
--       用户 2026-11-30：「选项 A，这个表作为全部通用状态和状态机以及标注表，加入全局规则，
--       比如方案淘汰的、文档过时的等」；并担心「联查麻烦 / 忘记标注」。
--
-- 边界铁律（写进 DDL，不只写文档）：
--   本表只记**流程账**——这条素材处理到哪一步、产出指向哪、为什么跳过。
--   **不抄** task_board.col / queue_item.status 的业务取值；产出用 output_type+output_id
--   指过去，指过去不复制正文。防「半年后两个状态源打架」。
--
-- 幂等：可重复执行；表/索引存在时原样跳过，CHECK 用 ADD CONSTRAINT ... IF NOT EXISTS 语义。
-- 回滚：见 2026-11-30-item-state-rollback.sql。
--
-- 状态机（单向推进，允许显式回退一级，不允许跳级）：
--   conv:   new → extracted → queued → done → merged        triaged_skip(判无价值) / stale(作废) 为旁路
--   doc:    new → superseded(方案淘汰) / outdated(文档过时) / archived   ← 用户要求的全局标注
--   prompt: new → draft → deprecated
--
-- 防双源：owns_states 影子表列出「该类型归本表管的状态集」，校验脚本强制原表不再出现这些值。

-- ─────────────────────────────────────────────────────────────
-- 1. 主表
-- ─────────────────────────────────────────────────────────────
create table if not exists mem.item_state (
  subject_type text        not null,               -- conv / doc / prompt / board_card / queue_item
  subject_id   text        not null,               -- 对应表主键（统一转 text）
  state         text        not null,               -- 见下方各类型状态机
  output_type  text,                              -- task_board / idea / todo / none（产出指向）
  output_id    text,                              -- 指向产出行的 id，指过去不复制正文
  reason       text,                              -- 跳过/推进的原因，旁路状态必填
  changed_by   text        not null default 'auto',
  changed_at   timestamptz not null default now(),
  primary key (subject_type, subject_id)
);

-- 待处理清单查询：只索引活跃状态（部分索引，不随总量退化）
create index if not exists item_state_active_idx
  on mem.item_state (subject_type, state)
  where state in ('new', 'extracted', 'queued', 'draft');

-- 逾期/审计查询：按类型+时间
create index if not exists item_state_changed_idx
  on mem.item_state (subject_type, changed_at desc);

-- ─────────────────────────────────────────────────────────────
-- 2. 状态合法性约束（每类型一套，互不干扰）
-- ─────────────────────────────────────────────────────────────
do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'item_state_conv_state_valid') then
    alter table mem.item_state add constraint item_state_conv_state_valid check (
      subject_type <> 'conv' or state in
        ('new','extracted','queued','done','merged','triaged_skip','stale')
    );
  end if;

  if not exists (select 1 from pg_constraint where conname = 'item_state_doc_state_valid') then
    alter table mem.item_state add constraint item_state_doc_state_valid check (
      subject_type <> 'doc' or state in
        ('new','superseded','outdated','archived')
    );
  end if;

  if not exists (select 1 from pg_constraint where conname = 'item_state_prompt_state_valid') then
    alter table mem.item_state add constraint item_state_prompt_state_valid check (
      subject_type <> 'prompt' or state in ('new','draft','deprecated')
    );
  end if;

  if not exists (select 1 from pg_constraint where conname = 'item_state_skip_requires_reason') then
    -- 旁路状态必须写原因，否则审计时看不出「为什么判它没价值」
    alter table mem.item_state add constraint item_state_skip_requires_reason check (
      state not in ('triaged_skip','stale')
      or (reason is not null and length(btrim(reason)) > 0)
    );
  end if;
end $$;

-- ─────────────────────────────────────────────────────────────
-- 3. 防双源：本表 owns_states 与原表状态列互斥
--    owns_states 里出现的取值，原表（task_board.col / queue_item.status ...）不许再用。
-- ─────────────────────────────────────────────────────────────
create table if not exists mem.item_state_boundary_guard (
  subject_type text primary key,
  owns_states  text[] not null
);

insert into mem.item_state_boundary_guard (subject_type, owns_states) values
  ('conv',        '{new,triaged_skip,extracted,queued,done,merged,stale}'),
  ('doc',         '{superseded,outdated,archived}'),
  ('prompt',      '{draft,deprecated}')
on conflict (subject_type) do update
  set owns_states = excluded.owns_states;

-- ─────────────────────────────────────────────────────────────
-- 4. 回填（关键！不做回填则每个查询都要 coalesce 兜底，回填后可去掉）
--    只插 state='new' 的占位行，不改任何既有行。已存在的不动。
-- ─────────────────────────────────────────────────────────────
--    mem.doc 主键是 path（不是 id），conv 主键是 id。
--
--    changed_at 回指素材本身的 updated_at（不是 now()）：
--    否则 8355 行全落今天，每日脚本算出的「停留天数」恒为 0，SLA 逾期永不触发，
--    等于台账没有时效。回填历史行 = 让停留天数从素材最后变更日起真实起算。
insert into mem.item_state (subject_type, subject_id, state, changed_at, changed_by)
select 'conv', id::text, 'new', coalesce(updated_at, created_at, now()), 'backfill-20261130'
from mem.conv
on conflict (subject_type, subject_id) do nothing;

insert into mem.item_state (subject_type, subject_id, state, changed_at, changed_by)
select 'doc', path, 'new', coalesce(updated_at, now()), 'backfill-20261130'
from mem.doc
on conflict (subject_type, subject_id) do nothing;
