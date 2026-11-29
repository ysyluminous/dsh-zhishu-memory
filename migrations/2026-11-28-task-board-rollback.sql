-- 回滚：mem.task_board / mem.task_event / mem.v_task_board_col
-- 对应：2026-11-28-task-board.sql（2026-11-28，用户批红见 cloud/owner/pending/20261128-4d93d0ea.md）
-- 幂等：可重复执行；对象不存在时原样跳过。
--
-- 回滚会丢什么（用户签字前必须知道）：
--   1. mem.task_board 的全部卡片：卡片状态（拖到哪一栏、完成时间、关闭标记）只在库里，
--      拖卡记录会丢；卡片的**内容**不丢，正文出处都在
--      C:\Users\<user>\Documents\默认项目\audit-20261128\05-整改工单.md 与记忆库 mem.doc，
--      重跑 tools/seed_task_board.py 可把卡片重新灌回（状态回到种子的初值）。
--   2. mem.task_event 的卡片操作留痕：这张表是 console 路径唯一的写操作审计来源，
--      回滚后「谁在哪天把哪张卡拖到哪一栏」不可复盘。
--   3. 不碰 mem.doc / mem.task / mem.queue_item / mem.todo / 数据卷 zhishu-mem-pgdata，也不删任何既有表。

drop view if exists mem.v_task_board_col;

drop table if exists mem.task_event;

drop table if exists mem.task_board;
