BEGIN;
ALTER TABLE mem.collab_task DROP COLUMN IF EXISTS want_ai;
ALTER TABLE mem.collab_task DROP COLUMN IF EXISTS want_model;
COMMIT;
