-- 回滚：2026-12-01-org-supply.sql（谨慎：删表会丢供应商/模型/岗位数据）
BEGIN;
DELETE FROM mem.org_post_holder WHERE post_id IN ('post-president','post-reviewer');
DELETE FROM mem.org_post WHERE id IN ('post-president','post-reviewer');
DROP TABLE IF EXISTS mem.org_post_holder;
DROP TABLE IF EXISTS mem.org_post;
DROP TABLE IF EXISTS mem.llm_model;
DROP TABLE IF EXISTS mem.llm_vendor;
ALTER TABLE mem.collab_task DROP COLUMN IF EXISTS brief;
ALTER TABLE mem.collab_task DROP COLUMN IF EXISTS deadline;
ALTER TABLE mem.ai_roster DROP COLUMN IF EXISTS tool_type;
ALTER TABLE mem.ai_roster DROP COLUMN IF EXISTS base_url;
ALTER TABLE mem.ai_roster DROP CONSTRAINT IF EXISTS ai_roster_role_ck;
ALTER TABLE mem.ai_roster ADD CONSTRAINT ai_roster_role_ck
  CHECK (role IN ('worker','arbiter','human'));
COMMIT;
