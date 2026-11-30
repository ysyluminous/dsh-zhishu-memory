-- 看板二维分类 M1（2026-11-30）：gate / ask_key / accept_criteria / accept_result + col='review'
--
-- 来龙去脉（底稿 docs/ops/board-taxonomy-20261129.md，用户 2026-11-29 拍板 ask-2b370c4288 = A 分步做）：
-- 看板只有「谁做」一栏（owner），没有「等人做什么动作」一栏，于是拍板 / 授权 / 验收 / 知会
-- 全被压成同一个状态 col='waiting' + owner='owner' + 一句 blocked_reason 文案。
-- 本迁移只加列与放行栏位取值，不动任何一行数据：旧行 gate 一律默认 'none'。
-- 数据迁移（25 张 WO 工单归 6 批）是 M2，走 tools/retax_board.py --dry-run → 认 → --apply。
--
-- 执行（幂等，可重复跑）：
--   本地库：python tools/apply_board_m1.py
--   线上库：python tools/apply_board_m1.py --online     （用户下指令后）

begin;

-- 1) gate：在等人做什么动作。none 没人等 / decide 拍板 / approve 授权 / accept 验收 / info 知会
--    顺序：先建列（带默认 none），再加 check——反序会报 column "gate" does not exist
alter table mem.task_board add column if not exists gate text not null default 'none';
alter table mem.task_board drop constraint if exists task_board_gate_check;
alter table mem.task_board add constraint task_board_gate_check
    check (gate in ('none','decide','approve','accept','info'));
comment on column mem.task_board.gate is
  '2026-11-30 M1：在等人做什么动作——none 没人等 / decide 拍板 / approve 授权 / accept 验收 / info 知会';

-- 2) ask_key：关联 mem.ask 台账（拍板与授权共用同一条请示）
alter table mem.task_board add column if not exists ask_key text;
comment on column mem.task_board.ask_key is
  '2026-11-30 M1：关联的请示台账键（mem.ask.ask_key）；blocked_reason 从此只写「等哪条请示」';

-- 3) accept_criteria / accept_result：验收标准与勾验结论
alter table mem.task_board add column if not exists accept_criteria jsonb not null default '[]'::jsonb;
alter table mem.task_board add column if not exists accept_result jsonb;
comment on column mem.task_board.accept_criteria is
  '2026-11-30 M1：验收标准清单（AI 侧 kind=task 进 running 必填，写入侧卡）';
comment on column mem.task_board.accept_result is
  '2026-11-30 M1：勾验结论 {verdict:"pass"/"reject", note, by, at}';

-- 4) col 放行 'review'「待验收」（旧 check 约束若存在则替换）
alter table mem.task_board drop constraint if exists task_board_col_check;
alter table mem.task_board add constraint task_board_col_check
    check (col in ('running','waiting','attention','done','plan','review'));

-- 5) 老索引不含 gate；M4 巡检要按 gate 计数，补一个部分索引（只建非 none 的，量小）
create index if not exists task_board_gate_pending
    on mem.task_board (user_id, gate, col)
    where gate <> 'none';

commit;

-- 复核（跑完自查）
select 'gate 列' as item, count(*) as n
  from information_schema.columns
 where table_schema = 'mem' and table_name = 'task_board'
   and column_name in ('gate','ask_key','accept_criteria','accept_result')
union all
select '旧行 gate 全默认 none', count(*) from mem.task_board where gate = 'none';
