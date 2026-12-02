-- 2026-12-02 post model: ai_roster post fields + one-post-one-owner exclusivity (t-20261202-3905a3)
--
-- New columns (all with defaults; existing 5 identity rows stay compatible):
--   post_title / duties / rules_refs(jsonb) / context_pack_path / handover_doc_path / exclusive
--
-- Exclusivity: partial unique index - at most one enabled+exclusive row per (user_id, role).
-- Backfill included: catpaw = current arbiter (role=arbiter, exclusive=true).
-- Idempotent: safe to re-run.

alter table mem.ai_roster add column if not exists post_title text not null default '';
alter table mem.ai_roster add column if not exists duties text not null default '';
alter table mem.ai_roster add column if not exists rules_refs jsonb not null default '[]'::jsonb;
alter table mem.ai_roster add column if not exists context_pack_path text not null default '';
alter table mem.ai_roster add column if not exists handover_doc_path text not null default '';
alter table mem.ai_roster add column if not exists exclusive boolean not null default false;

update mem.ai_roster
   set role = 'arbiter', exclusive = true, updated_at = now()
 where id = 'catpaw';

create unique index if not exists uq_ai_roster_exclusive_role
  on mem.ai_roster (user_id, role)
  where exclusive and enabled;

commit;

select id, role, exclusive, enabled from mem.ai_roster order by id;