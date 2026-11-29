-- mem.supersede / mem.doc_version / mem.doc_current
-- 迁移日期：2026-11-29
-- 归属：memory-mcp（mem 库）· 需求方：用户 2026-11-29「记忆写回要做版本管理：以后查询先查最新，
--       历史版本也要查得到、能过滤；选 B 档（显式 supersedes 登记，不做全局强制）」
-- 方案与取证：docs/ops/version-scheme-20261129.md（mem.doc 4642 篇 / 标题完全重复 27 组 /
--       旧条被接替的登记只有 16 条）· 提案 cloud/owner/pending/20261129-ed820203.md
-- 幂等：可重复执行；表 / 视图 / 索引存在时原样跳过，投影行按主键 upsert，不重复插。
-- 回滚：见 2026-11-29-doc-version-rollback.sql。回滚只丢这两张投影表和一个视图，
--       数据源 supersede.jsonl / doc_history.jsonl 一条不丢，重跑投影即可复原。
--
-- 口径（用户 2026-11-29 定，写在这里是因为它决定了读侧默认行为）：
--   1. **默认只出最新**：检索默认不返回被 supersede 的旧条（沿用 app/visibility.py 那套，
--      本来就只隐藏不删除），命中项额外带 is_current / superseded_by / newer 三个字段，
--      让 AI 知道「后面还有更新的」，先查最新再动手；
--   2. **历史要查得到**：显式 include_history=true 才把旧条放回来，列表面板同一个开关；
--   3. **不静默删内容**：本迁移不新增任何自动判定。同一标题谁算最新，由 supersede 登记说话
--      （tools/version_triage.py 只出候选清单，用户确认后才登记），视图里的 ver_n / is_latest
--      是提示字段，不参与检索过滤；
--   4. **到期复审**：mem.doc_version.review_on 记「这条什么时候要复审」，夜间巡检列出到期项；
--   5. 不存凭据：这几张表只有路径、事件、日期、 actor，没有任何 key / token / 口令。

-- ---------------------------------------------------------------- 接替关系（投影）
-- 数据源 data/audit/supersede.jsonl（app/supersede.py 写的，append-only，幂等）。
-- 读侧仍走 app/visibility.py（它读 JSONL）；这张表是给 SQL 侧 JOIN 与面板显示用的，
-- 两边同源，投影可重跑，不产生第二份事实。

create table if not exists mem.supersede (
  superseded_id text primary key,                    -- 被接替的旧条（mem.doc.path）
  user_id       text        not null default 'owner',
  by_id         text        not null default '',     -- 接替它的新条
  reason        text        not null default '',
  actor         text        not null default '',     -- user | ai | admin
  ts            text        not null default '',     -- JSONL 里的原时间串，投影不改写
  source        text        not null default '',     -- 出处，不含凭据
  projected_at  timestamptz not null default now()   -- 这次投影的时间
);

comment on table mem.supersede is
  '接替关系投影：数据源 supersede.jsonl，只隐藏不删除（2026-11-29 版本管理 B 档）';

create index if not exists supersede_user_idx
  on mem.supersede (user_id, superseded_id);

-- ---------------------------------------------------------------- 版本链与复审到期
-- 数据源：doc_history.jsonl 里 event in (update, supersede)（实测 25 行）
--       + remember 显式登记的新行（event = register）。

create table if not exists mem.doc_version (
  id          bigserial primary key,
  user_id     text        not null default 'owner',
  new_id      text        not null,                  -- 新版（mem.doc.path）
  old_id      text        not null default '',       -- 被接替的旧版；首版为空
  event       text        not null default 'register',
  title       text        not null default '',
  kind        text        not null default '',
  at          timestamptz,                           -- 该版本产生时间（取 JSONL 的 ts / 本次写入时间）
  review_on   date,                                  -- 到期复审日；空=不需要定期复审
  actor       text        not null default '',
  source      text        not null default '',
  note        text        not null default '',
  projected_at timestamptz not null default now(),
  constraint doc_version_event_ck check (event in ('update','supersede','register','rollback')),
  constraint doc_version_pair_ck  check (old_id = '' or old_id <> new_id)
);

comment on table mem.doc_version is
  '版本链 + 到期复审投影：数据源 doc_history.jsonl 与 remember 显式登记（2026-11-29）';

create unique index if not exists doc_version_pair_uk
  on mem.doc_version (user_id, new_id, event, old_id);
create index if not exists doc_version_new_idx
  on mem.doc_version (user_id, new_id);
create index if not exists doc_version_review_idx
  on mem.doc_version (review_on) where review_on is not null;

-- ---------------------------------------------------------------- 当前版视图
-- 一条文档的「当前版」= 没被 supersede 登记接替；
-- ver_n / is_latest 按「同用户 + 同标题（去空格转小写）」算，只用于列表折叠与提示，
-- **不参与检索过滤**：同一标题的旧条可能是当时有效的结论，隐藏它要用户确认，不能靠猜。

create or replace view mem.doc_current as
with g as (
  select d.user_id,
         d.path,
         d.kind,
         d.title,
         d.updated_at,
         count(*)        over w as ver_n,
         max(d.updated_at) over w as latest_at
  from mem.doc d
  window w as (partition by d.user_id, lower(trim(coalesce(d.title, ''))))
)
select g.user_id,
       g.path,
       g.kind,
       g.title,
       g.updated_at,
       (s.superseded_id is null)      as is_current,
       s.by_id                        as superseded_by,
       g.ver_n,
       (g.updated_at = g.latest_at)   as is_latest,
       v.review_on                    as review_on,
       v.old_id                       as prev_id
from g
left join mem.supersede s on s.superseded_id = g.path and s.user_id = g.user_id
left join lateral (
  select dv.review_on, dv.old_id
  from mem.doc_version dv
  where dv.user_id = g.user_id and dv.new_id = g.path
  order by dv.id desc
  limit 1
) v on true;

comment on view mem.doc_current is
  '每条文档是否当前版 + 同标题版本数 + 复审到期日（2026-11-29 版本管理 B 档）';

-- 版本标记和「同标题有几篇」都按 (user_id, 归一标题) 匹配。mem.doc 没有这个表达式索引时，
-- 每次检索都要顺扫整表：现在 4643 行几百毫秒能忍，涨到几万篇就是检索头上的一笔固定税负，
-- 所以随本迁移一起建（app/doc_version.py:_flag_index 兜底，代码与迁移同一口径）。
create index if not exists doc_user_title_idx
  on mem.doc (user_id, lower(trim(coalesce(title, ''))));
