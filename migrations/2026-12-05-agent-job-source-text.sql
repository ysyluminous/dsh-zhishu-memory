-- 2026-12-05 · A2 补丁：agent_job 增加 source_text（入队时的源内容快照）
--
-- 背景：首版 run_job 只按 source_type/source_id 回读源（会话读 omnihist，其余读 summary），
--       合成/已不在源系统的 queue_item 会读到空内容 → planner 保守转复核。
-- 口径：事件驱动「快照」语义——入队即固化内容，job 自包含、可审计、可重放。
-- 幂等：add column if not exists。回滚：alter table mem.agent_job drop column if exists source_text;
begin;
alter table mem.agent_job add column if not exists source_text text not null default '';
commit;
select 'agent_job.source_text' as col, count(*) as rows from mem.agent_job;
