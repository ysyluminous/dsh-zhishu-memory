-- 回滚：mem.gate_log.recall_mode（2026-11-20 迁移）
-- 归属：memory-mcp（mem 库）
-- 注意：
--   1. 回滚会丢掉 gate_log 里已记录的 recall_mode 值（老行为 NULL 的行不受影响）；
--   2. 回滚后 _stale_writeback 查不到 fallback 轮，回写闸门静默失效（不会报错，
--      service 侧对查询异常一律吞掉），属可接受的降级；
--   3. 回滚前先确认没有正在运行的 gate 写入依赖该列（service._gate_log 加了列名，
--      回滚后需同步回退 service.py，否则 insert 会因列不存在而失败——但 _gate_log
--      整体包在 try 里，只会退化为"gate 不记日志"，不会拖死主路径）。

drop index if exists mem.gate_log_fallback_idx;
alter table mem.gate_log drop column if exists recall_mode;
