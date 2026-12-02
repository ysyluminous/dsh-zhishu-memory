-- 2026-12-02 role layering v1 (t-20261202-33f670)
-- ai_roster = tool layer (channels); mem.post = functional post layer (roles).

alter table mem.ai_roster add column if not exists kind text not null default 'tool';
update mem.ai_roster set kind='tool' where kind is distinct from 'tool';

create table if not exists mem.post (
    id                text primary key,
    user_id          text not null default 'owner',
    name             text not null,
    duties           text not null default '',
    rules_refs       jsonb not null default '[]'::jsonb,
    context_pack_path text not null default '',
    handover_doc_path text not null default '',
    bound_tool       text not null default '',
    role             text not null default 'worker',
    preferred_order  integer not null default 100,
    enabled          boolean not null default true,
    migrated_from    text not null default '',
    updated_at       timestamptz not null default now(),
    unique (user_id, name)
);
alter table mem.post add constraint post_role_ck check (role in ('arbiter','worker'));
create index if not exists idx_post_bound on mem.post (user_id, bound_tool);

-- migrate auditor (tool row kept, marked migrated)
insert into mem.post (id, name, duties, rules_refs, context_pack_path, bound_tool, role, migrated_from)
values ('post:review-auditor', '复盘·审计专家',
'独立验收（执行者不得自验自结，rule 9796ccfe）
状态治理审计（state 与 brief.state 一致、无隐形状态、run_log 留痕）
认领与超时事件复盘（读 mem.collab_event，核 claim 冲突/超时未改派/attempt 超限）
验收抽样：P0 全验，P1 每批 ≥30% 且不少于 3 张；涉及删除/改库/发消息一律全验
规则层健康（approved/visible/hidden、mandatory 注入数、悬挂条目）',
'[{"note": "验收独立", "path": "cloud/owner/20261202-9796ccfe.md"}, {"note": "职责边界", "path": "cloud/owner/20261202-0ea2fb7d.md"}, {"note": "做事顺序", "path": "cloud/owner/20261202-f65d0bdf.md"}]'::jsonb,
'cloud/owner/20261202-9796ccfe.md', 'opencode', 'worker', 'ai_roster:auditor')
on conflict (id) do nothing;

update mem.ai_roster set kind='tool', meta=coalesce(meta,'{}'::jsonb)||'{"migrated_to":"post:review-auditor"}'::jsonb
 where id='auditor';

-- create posts (职能名，不硬编码具体人；总裁 bound catpaw)
insert into mem.post (id, name, duties, rules_refs, bound_tool, role, preferred_order) values
('post:president', '总裁',
'理解需求→拆解任务→派单→验收；不下场执行（总监不下场）
任务卡五要素交底（background/constraints/do/dont/acceptance）
验收独立：执行者不得自验自结（rule 9796ccfe）
待决事项只列不决，不代用户拍板',
'[{"note": "职责边界", "path": "cloud/owner/20261202-0ea2fb7d.md"}, {"note": "任务卡格式", "path": "cloud/owner/20261202-9de436bf.md"}, {"note": "验收独立", "path": "cloud/owner/20261202-9796ccfe.md"}, {"note": "做事顺序", "path": "cloud/owner/20261202-f65d0bdf.md"}]'::jsonb,
'catpaw', 'arbiter', 10),
('post:java-backend', 'Java·后端',
'后端接口/数据层开发：API 实现、SQL 与索引优化、部署脚本
按任务卡 brief 交付，产物附文件:行号证据
遵守部署红线（fail 不是 warn、不绕过 precheck）', '[]'::jsonb,
'workbuddy', 'worker', 30),
('post:frontend', '前端', '面板/页面开发与构建：React 组件、dist 构建、浏览器实测口径', '[]'::jsonb,
'catpaw', 'worker', 40),
('post:tester', '测试', '用例执行（P0 全验/P1≥30%）、测试报告写入 mem.test_report、避坑记录', '[]'::jsonb,
'opencode', 'worker', 50)
on conflict (id) do nothing;

commit;

select id, name, role, bound_tool, enabled from mem.post order by preferred_order;
select id, kind from mem.ai_roster order by id;