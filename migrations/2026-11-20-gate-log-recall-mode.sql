-- mem.gate_log 加 recall_mode 列：回写闸门（L3 抽取回写检查）的判定依据
-- 迁移日期：2026-11-20
-- 归属：memory-mcp（mem 库）
-- 幂等：可重复执行；列 / 索引已存在时原样跳过
-- 回滚：见 2026-11-20-gate-log-recall-mode-rollback.sql
--
-- 背景（docs/MEMORY-FLYWHEEL.md「下一轮」第 2 条落地）：
--   gate 每轮都记日志，但没记本轮召回模式（structured / conversation_fallback / rules_only / empty），
--   导致"哪一轮用了会话兜底、之后有没有把结论写回 decision/rule"没法从库里判定。
--   本次加一列 recall_mode + 一个部分索引：
--   1. recall_mode text —— 与 gate 返回体里的 recall_mode 同名同义，best-effort，老行（迁移前的）为 NULL；
--   2. gate_log_fallback_idx —— 只索引 fallback 行，_stale_writeback 查"最近一次未沉淀的兜底轮"走它。

alter table mem.gate_log add column if not exists recall_mode text;

create index if not exists gate_log_fallback_idx
  on mem.gate_log (user_id, created_at desc)
  where recall_mode = 'conversation_fallback' and ok;
