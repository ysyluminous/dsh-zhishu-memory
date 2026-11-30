-- 看板 M1 回滚（2026-11-30）：撤 gate / ask_key / accept_criteria / accept_result 与 col='review'
-- 跑之前先确认：没有任何卡的 gate 不是 none（否则撤列会丢分类信息）。
--   select count(*) from mem.task_board where gate <> 'none';   -- 必须为 0 才许回滚

begin;

alter table mem.task_board drop constraint if exists task_board_gate_check;
drop index if exists task_board_gate_pending;
alter table mem.task_board drop column if exists gate;
alter table mem.task_board drop column if exists ask_key;
alter table mem.task_board drop column if exists accept_criteria;
alter table mem.task_board drop column if exists accept_result;

-- col 收回五栏（review 上若有卡，先迁回 review→waiting 再回滚，这里兜底迁一次）
update mem.task_board set col = 'waiting' where col = 'review';
alter table mem.task_board drop constraint if exists task_board_col_check;
alter table mem.task_board add constraint task_board_col_check
    check (col in ('running','waiting','attention','done','plan'));

commit;

select count(*) as gate_left from mem.task_board where col = 'review';
