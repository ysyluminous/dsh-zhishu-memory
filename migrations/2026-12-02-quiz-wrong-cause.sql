-- 2026-12-02 quiz daily wrong-cause + merge-or-supersede (t-20261202-5e2451)

-- ① quiz_daily 加错因列（A没提炼到/B没检回/C检回答错）
alter table mem.quiz_daily add column if not exists wrong_cause text not null default '';
alter table mem.quiz_daily add column if not exists resolution text not null default '';

comment on column mem.quiz_daily.wrong_cause is
'A/B/C 错因：A=没提炼到(重提炼) B=没检回(检索问题) C=检回答错(supersede合并)';
comment on column mem.quiz_daily.resolution is
'补漏结果：merge/supersede 的目标 doc path';

commit;