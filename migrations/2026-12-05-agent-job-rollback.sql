-- 回滚 2026-12-05-agent-job.sql
begin;
drop table if exists mem.agent_job;
commit;
