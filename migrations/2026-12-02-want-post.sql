-- 2026-12-02 want_post × want_ai 双轨（t-20261202-54432b）
-- 分层模型见 t-20261202-33f670（mem.post 职能层 / ai_roster 工具层）。
-- 任务卡同时表达「以什么身份干」(want_post=mem.post.id) 与「用什么工具干」(want_ai=ai_roster.id)。
-- dispatch 解析顺序：want_post → post.bound_tool → 回退 want_ai → 自动选。
-- 向后兼容：want_post 空时行为与原逻辑完全一致。
-- 回滚：alter table mem.collab_task drop column if exists want_post;

alter table mem.collab_task add column if not exists want_post text not null default '';
comment on column mem.collab_task.want_post is '指定承接职能角色（mem.post.id，如 post:java-backend）；空=按 want_ai/能力自动派单';

-- 存量卡抽查回填（brief 第⑤项，逐条指定，非批量套值）：
-- 4beec3 后端类 → post:java-backend；4262c5 前端面板类 → post:frontend。
update mem.collab_task set want_post='post:java-backend', updated_at=now()
 where id='t-20261202-4beec3' and want_post='';
update mem.collab_task set want_post='post:frontend', updated_at=now()
 where id='t-20261202-4262c5' and want_post='';

select id, title, want_post, want_ai, ai_id from mem.collab_task
 where id in ('t-20261202-4beec3','t-20261202-4262c5');
