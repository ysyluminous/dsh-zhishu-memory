-- mem.task_board / mem.task_event
-- 迁移日期：2026-11-28
-- 归属：memory-mcp（mem 库）· 需求方：用户 2026-11-28「审计整改拆成最小点卡片，四栏看板显示在 41013 面板，状态写回记忆」
-- 批红：用户 2026-11-28 四项批红之①（见 cloud/owner/pending/20261128-4d93d0ea.md）：
--       准许在**现有 mem 库**新建 mem.task_board（带 -rollback.sql）+ 3 个 /console/api/tasks* 端点；
--       不复用 mem.task（外部定时任务注册表）、mem.queue_item（摄取队列）、mem.todo（0 行，真待办在远程 growth.time_entry）。
-- 幂等：可重复执行；表 / 索引存在时原样跳过，已灌的种子行不重复插。
-- 回滚：见 2026-11-28-task-board-rollback.sql。回滚会丢掉看板卡片与卡片操作留痕，
--       卡片正文在记忆库（mem.doc）和 audit-20261128/05-整改工单.md 里都有一份，回滚不丢信息。
--
-- 口径（用户 2026-11-28 定）：
--   1. 四栏固定 running(运行中) / waiting(等你处理) / attention(需要关注) / done(完成)；
--      plan(计划) 是右上角「添加计划」的落点，不算第五栏，前端单独显示成一条横条；
--   2. done 用 done_at 支持「过去 7 天」筛选；attention 一直留到用户处理或关闭，不自动过期；
--   3. 卡片是最小点：一张卡一件事，wo 列写它属于哪张工单（WO-A1…），batch 列写批次 A–F；
--   4. 只存卡片本身，不复制正文全文；详情里放一句话目标 + 出处 anchor，需要细节回审计报告读；
--   5. 不存任何凭据：token / DSN / 口令不进列、不进 payload，只写「位置 + 类型 + 已脱敏」；
--   6. 写入方走 /console/api/tasks*（写端点带 x-review-token），每次写都往 mem.task_event 落一行审计；
--      console 路径历史上不写 logs/auth-events.jsonl，所以操作留痕只能落库，这一张表就是为此存在。

-- ---------------------------------------------------------------- 看板卡片

create table if not exists mem.task_board (
  id             bigserial primary key,
  user_id        text        not null default 'owner',
  card_key       text        not null,                      -- 稳定业务键，种子幂等与跨工具对账用
  kind           text        not null default 'task',       -- task(工单卡) | plan(用户的想法)
  title          text        not null,
  detail         text        not null default '',           -- 一句话目标 / 这一步具体做什么
  batch          text        not null default '',           -- A 暴露面 B 发布 C 注入 D 入口 E 数据 F 记忆本体 board 看板自身
  wo             text        not null default '',           -- WO-A1 …，非工单卡为空
  source         text        not null default '',           -- 出处：audit-20261128 / session
  anchor         text        not null default '',           -- 文件:行号 或 记忆条目 id，不含凭据
  col            text        not null default 'running',    -- running | waiting | attention | done | plan
  blocked_reason text        not null default '',           -- 为什么停在「等你处理 / 需要关注」
  owner          text        not null default 'ai',         -- 这一步谁能动：owner(用户) | ai
  order_idx      integer     not null default 0,            -- 栏内顺序，小的在前；缺省用 id
  done_at        timestamptz,                               -- 进 done 的时间；离开 done 置空
  closed         boolean     not null default false,        -- 用户关闭（作废靠 closed，不靠删除）
  payload        jsonb       not null default '{}'::jsonb,  -- 验收口径 / 回滚点等补充，不存凭据
  created_by     text        not null default '',           -- 哪个工具建的：seed | page | mcp
  updated_by     text        not null default '',
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  constraint task_board_col_ck check (col in ('running','waiting','attention','done','plan')),
  constraint task_board_kind_ck check (kind in ('task','plan'))
);

create unique index if not exists task_board_card_key_ux
  on mem.task_board (user_id, card_key);

create index if not exists task_board_col_order_idx
  on mem.task_board (user_id, col, order_idx, id);

create index if not exists task_board_wo_idx
  on mem.task_board (wo, card_key);

create index if not exists task_board_done_idx
  on mem.task_board (user_id, done_at desc);

-- ------------------------------------------------------------ 卡片操作留痕

create table if not exists mem.task_event (
  id          bigserial primary key,
  user_id     text        not null default 'owner',
  card_id     bigint,
  card_key    text        not null default '',
  action      text        not null,                        -- create | move | plan | close | auth_fail
  from_col    text        not null default '',
  to_col      text        not null default '',
  actor       text        not null default '',             -- seed | page | mcp（谁动的，不含凭据）
  note        text        not null default '',
  ok          boolean     not null default true,
  error       text        not null default '',
  payload     jsonb       not null default '{}'::jsonb,
  created_at  timestamptz not null default now()
);

create index if not exists task_event_card_idx
  on mem.task_event (card_id, created_at desc);

create index if not exists task_event_day_idx
  on mem.task_event ((created_at at time zone 'Asia/Shanghai') desc);

create index if not exists task_event_action_idx
  on mem.task_event (action, created_at desc);

-- ------------------------------------------------------------------ 看板视图
-- 栏位计数 + 最老未决时长：页头徽标和体检（待审超 24h 那条）都读这个，不在 SQL 里各算各的。

create or replace view mem.v_task_board_col as
select
  user_id,
  col,
  count(*)                                              as cards,
  count(*) filter (where closed)                        as closed,
  min(created_at) filter (where not closed)             as oldest_at,
  max(updated_at)                                       as last_touched
from mem.task_board
group by user_id, col;
