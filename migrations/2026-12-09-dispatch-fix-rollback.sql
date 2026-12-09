-- 2026-12-09 派单修复回滚（t-20261209-87167d）
-- 注意：drop 后 last_seen_at 在线状态数据丢失，清淤产生的状态变更
-- （pending/cancelled）不回滚——回滚脚本只回结构，不回数据。
alter table mem.ai_roster drop column if exists manual_only;
alter table mem.ai_roster drop column if exists last_seen_at;
