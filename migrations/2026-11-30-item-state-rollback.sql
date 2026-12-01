-- 回滚 mem.item_state 全库通用状态台账
-- 迁移日期：2026-11-30
-- 出处：migrations/2026-11-30-item-state.sql 的逆操作
-- 注意：本表是新建的，库里没有其它表的数据依赖它（产出用 output_id 软指向，不建外键）。
--       回滚不丢任何业务信息，只丢「处理到哪一步」这层流程账；
--       需要时可从 conv.hash 指纹 + task_board.anchor 重新推导部分进度。
--
-- 幂等：可重复执行。

drop table if exists mem.item_state_boundary_guard;
drop table if exists mem.item_state;
-- CHECK 约束随主表一并删除，无需单独 drop。
