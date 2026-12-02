-- 2026-12-02 test_report model (t-20261202-22d80f)
-- Cases jsonb: name/expected/actual/verdict/evidence; manual_review jsonb: status/reviewer/at/note.

create table if not exists mem.test_report (
    id              bigserial primary key,
    user_id         text        not null default 'owner',
    task_id         text        not null,
    kind            text        not null default 'unit',
    env             text        not null default '',
    cases           jsonb       not null default '[]'::jsonb,
    summary         text        not null default '',
    issues          jsonb       not null default '[]'::jsonb,
    avoid_tips      text        not null default '',
    manual_review   jsonb       not null default '{"status":"pending"}'::jsonb,
    rebuild_required boolean     not null default false,
    rebuild_reason  text        not null default '',
    created_at      timestamptz not null default now()
);

alter table mem.test_report add constraint test_report_kind_ck
  check (kind in ('unit','integration','browser','regression','smoke'));

create index if not exists idx_test_report_task on mem.test_report (user_id, task_id);
create index if not exists idx_test_report_review on mem.test_report (user_id, manual_review);

comment on table mem.test_report is
'2026-12-02 测试报告：cases jsonb(name/expected/actual/verdict/evidence) + manual_review jsonb';

commit;