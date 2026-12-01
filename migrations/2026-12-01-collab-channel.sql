-- 2026-12-01 任务通道指派：允许任务直接指定「谁 + 哪个模型」开工
-- 例：want_ai=paseo-pi、want_model=xing4.1-preview。留空则按能力/顺序自动选。
BEGIN;
ALTER TABLE mem.collab_task ADD COLUMN IF NOT EXISTS want_ai text NOT NULL DEFAULT '';
ALTER TABLE mem.collab_task ADD COLUMN IF NOT EXISTS want_model text NOT NULL DEFAULT '';
COMMENT ON COLUMN mem.collab_task.want_ai IS '指定承接 AI（ai_roster.id）；空=自动派单';
COMMENT ON COLUMN mem.collab_task.want_model IS '指定模型通道（llm_model.model_id）；仅记录与交接用';
COMMIT;
