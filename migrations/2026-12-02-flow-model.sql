-- 2026-12-02 flow model: mem.flow_process/flow_node/flow_edge (t-20261202-808f66)
-- Nodes carry source (origin doc/decision); first instance = multi-ai-nightly (migrated node-by-node).

create table if not exists mem.flow_process (
    id          text primary key,
    user_id     text not null default 'owner',
    title       text not null,
    description text not null default '',
    status      text not null default 'active',
    owner_post  text not null default '',
    source_doc  text not null default '',
    updated_at  timestamptz not null default now()
);

create table if not exists mem.flow_node (
    id         bigserial primary key,
    flow_id    text not null references mem.flow_process(id),
    seq        integer not null,
    title      text not null,
    executor   text not null default '',
    gate       text not null default '',
    artifact   text not null default '',
    status     text not null default 'pending',
    source     text not null default '',
    updated_at timestamptz not null default now(),
    unique (flow_id, seq)
);

create table if not exists mem.flow_edge (
    id         bigserial primary key,
    flow_id    text not null references mem.flow_process(id),
    from_seq   integer not null,
    to_seq     integer not null,
    relation   text not null default 'flow_next',
    note       text not null default '',
    updated_at timestamptz not null default now()
);

alter table mem.flow_process add constraint flow_process_status_ck
  check (status in ('active','paused','archived'));
alter table mem.flow_edge add constraint flow_edge_rel_ck
  check (relation in ('flow_next','flow_branch','flow_loop'));

create index if not exists idx_flow_node_flow on mem.flow_node (flow_id, seq);
create index if not exists idx_flow_edge_flow on mem.flow_edge (flow_id);

-- first instance: multi-ai-nightly (逐节点录入，来源 flows/multi-ai-nightly.md / docs/ops/ai-session-orchestration-20261130.md §5)
insert into mem.flow_process (id, title, description, status, owner_post, source_doc)
values ('flow:multi-ai-nightly', '多 AI 夜间协同流转', '夜间无人值守：思路拆卡→派工→本地单槽执行→看门狗→独立验收→日报交接',
        'active', 'arbiter', 'flows/multi-ai-nightly.md')
on conflict (id) do nothing;

insert into mem.flow_node (flow_id, seq, title, executor, gate, artifact, status, source) values
('flow:multi-ai-nightly', 1, '人写思路与验收', '人', '无（人主动）', 'task_board 思路卡', 'done', 'docs/ops/ai-session-orchestration-20261130.md §5'),
('flow:multi-ai-nightly', 2, 'AI 自动拆分方案/任务/请示', '远端 WorkBuddy+混元', 'decide 夜间跳过', 'task_board 子卡 + split 留痕', 'active', 'docs/ops/ai-session-orchestration-20261130.md §5'),
('flow:multi-ai-nightly', 3, '派工：方案/看门狗给远端，批处理给本地', '调度器', '本地单槽排队', 'running 卡 + owner/watcher', 'active', 'docs/ops/ai-session-orchestration-20261130.md §5'),
('flow:multi-ai-nightly', 4, '本地单槽顺序执行', '本地 Paseo+Pi+Strata', '空闲才发(/metrics)', '产物路径 + 锁', 'active', 'docs/ops/ai-session-orchestration-20261130.md §5'),
('flow:multi-ai-nightly', 5, '看门狗巡检心跳/产物/卡状态', '远端 WorkBuddy+混元', '只写事故不重启', '事故卡 / 心跳', 'active', 'docs/ops/ai-session-orchestration-20261130.md §5'),
('flow:multi-ai-nightly', 6, '独立验收，结论写回', 'watcher 会话', 'accept', 'accept_result 写回', 'active', 'docs/ops/ai-session-orchestration-20261130.md §5'),
('flow:multi-ai-nightly', 7, '日报 + 下一条动作 + 交接', '远端 WorkBuddy+混元', '无 next_action 不归档', 'daily md + next_action', 'active', 'docs/ops/ai-session-orchestration-20261130.md §5')
on conflict (flow_id, seq) do nothing;

insert into mem.flow_edge (flow_id, from_seq, to_seq, relation, note) values
('flow:multi-ai-nightly', 1, 2, 'flow_next', ''),
('flow:multi-ai-nightly', 2, 3, 'flow_next', ''),
('flow:multi-ai-nightly', 3, 4, 'flow_next', ''),
('flow:multi-ai-nightly', 4, 5, 'flow_next', ''),
('flow:multi-ai-nightly', 5, 6, 'flow_next', ''),
('flow:multi-ai-nightly', 6, 7, 'flow_next', ''),
('flow:multi-ai-nightly', 5, 4, 'flow_branch', '故障回路：看门狗发现问题回到本地执行')
on conflict do nothing;

-- bind arbiter default flow
alter table mem.ai_roster add column if not exists default_flow_id text not null default '';
update mem.ai_roster set default_flow_id='flow:multi-ai-nightly', updated_at=now() where id='catpaw';

commit;

select id, title, status, owner_post from mem.flow_process;