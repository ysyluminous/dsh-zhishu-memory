-- Paseo / Pi 会话采集：conv 元数据列（2026-11-30）
-- 出处：docs/ops/consolidation-plan-20261129.md 第 4 步（采集适配器迁入 zhishu repo）
--       ask-96d8ed66a3（看板卡 90，用户 2026-11-30 拍板选 A）
--
-- 游标不新建表：库里已有 mem.sync_state(name, cursor, updated_at)，
-- 采集脚本按 name='pi' / 'paseo' 复用同一张表（cursor 存毫秒时间戳的字符串）。

-- Paseo 卡片要挂 provider / 底层正文会话 id / 状态，mem.conv 原本没有承载列。
-- 只加列与索引，不动既有行（既有行 meta 默认 '{}'）。
alter table mem.conv add column if not exists meta jsonb not null default '{}'::jsonb;

create index if not exists conv_meta_gin
  on mem.conv using gin (meta jsonb_path_ops);
