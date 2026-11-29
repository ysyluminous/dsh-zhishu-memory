-- 2026-11-29 决策请示台账：用户在看板「等你处理」直接选 A/B/C/D 或写批注，点确认即入库；AI 侧可查可接盘
-- 执行：docker exec -i zhishu-mem-pg psql -U postgres -d mem < migrations/2026-11-29-ask.sql
-- 口径：请示正文必须是五段式（标题/描述/选项/选项优缺点/客观推荐），一条只有一条待决；
--       超时只挂起（deferred），删数据/花钱/改行为这类高风险项永不自动执行。

begin;

create table if not exists mem.ask (
  id bigserial primary key,
  user_id text not null default 'owner',
  ask_key text not null unique,                          -- ask-20261129-xxxx
  title text not null,                                   -- 决策标题（通俗，一句话）
  body text not null default '',                         -- 决策描述（来龙去脉，大白话）
  options jsonb not null default '[]'::jsonb,            -- [{key,label,desc,pros,cons}]
  recommend text not null default '',                    -- 客观推荐选项 + 理由
  priority integer not null default 50,                  -- ROI 排序，大的先发
  source text not null default '',
  anchor text not null default '',
  status text not null default 'pending',                -- pending|answered|deferred|cancelled|expired
  answer_key text not null default '',                   -- 用户选的 A/B/C/D
  answer_note text not null default '',                  -- 用户批注
  answered_by text not null default '',                  -- page | mcp:<key>
  answered_at timestamptz,
  card_id bigint,                                        -- 关联的看板卡
  due_at timestamptz not null default now() + interval '10 minutes',   -- 超时线：到点 AI 转做不需决策的事
  deferred_until timestamptz,                            -- 挂起到什么时候再提
  ai_read_at timestamptz,                                -- AI 已接收盘的标记
  result jsonb not null default '{}'::jsonb,             -- 入库回执（记忆条目 id 等）
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

alter table mem.ask drop constraint if exists ask_status_check;
alter table mem.ask add constraint ask_status_check
  check (status in ('pending','answered','deferred','cancelled','expired'));

create index if not exists ask_status_idx on mem.ask (status, priority desc, created_at);
create index if not exists ask_card_idx on mem.ask (card_id);

-- 看板卡片多一种类型：请示卡（固定在「等你处理」，用户拍完自动进「完成」）
alter table mem.task_board drop constraint if exists task_board_kind_ck;
alter table mem.task_board add constraint task_board_kind_ck check (kind in ('task','plan','ask'));

commit;
