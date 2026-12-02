-- rollback: 2026-12-02-task-run-log.sql (drop structure only; run_log is audit source-of-truth)
-- idempotent: safe to re-run.

drop table if exists mem.task_run_log;