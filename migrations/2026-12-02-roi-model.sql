-- 2026-12-02 ROI/four-quadrant model (t-20261202-a23843)
-- Formula: roi_score = round(importance*2 + urgency*1.5, 1)
-- quadrant: Q1 imp>=4&urg>=4; Q2 imp>=4&urg<4; Q3 imp<4&urg>=4; Q4 else
-- Spec doc: cloud/owner/roi-model-20261202.md (mem.doc kind=spec)

alter table mem.collab_task add column if not exists importance smallint not null default 3;
alter table mem.collab_task add column if not exists urgency smallint not null default 3;
alter table mem.collab_task add column if not exists roi_score numeric(4,1) not null default 9.0;
alter table mem.collab_task add column if not exists quadrant text not null default 'Q4';

alter table mem.task_board add column if not exists importance smallint not null default 3;
alter table mem.task_board add column if not exists urgency smallint not null default 3;
alter table mem.task_board add column if not exists roi_score numeric(4,1) not null default 9.0;
alter table mem.task_board add column if not exists quadrant text not null default 'Q4';

alter table mem.collab_task add constraint collab_task_quadrant_ck
  check (quadrant in ('Q1','Q2','Q3','Q4'));
alter table mem.task_board add constraint task_board_quadrant_ck
  check (quadrant in ('Q1','Q2','Q3','Q4'));
alter table mem.collab_task add constraint collab_task_imp_ck
  check (importance between 1 and 5);
alter table mem.collab_task add constraint collab_task_urg_ck
  check (urgency between 1 and 5);

create index if not exists idx_collab_task_roi
  on mem.collab_task (user_id, roi_score desc);
create index if not exists idx_task_board_roi
  on mem.task_board (user_id, roi_score desc);

commit;