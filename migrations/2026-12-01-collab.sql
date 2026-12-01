-- 2026-12-01 用户定：多 AI 协作指挥台落地第一步。
-- 目标：把「AI 画像与优先级 / 动作黑白名单 / 系统通知」从口头约定升级为库内真源 + 面板在线维护。
--
-- 三张新表（均 mem schema，均带 user_id，全部幂等）：
--   mem.sys_message     系统通知：AI/探针/人都能写；面板打开时把未读且 modal 的弹模态框
--   mem.ai_roster       AI 工具画像：模型/优缺点/场景/是否免费/优先级顺序/健康/当前任务
--   mem.allow_deny_rule 动作黑白名单：派单器与探针在动手前查它决定 allow / deny / ask
--
-- 执行前需用户批红；回滚见 2026-12-01-collab-rollback.sql。
-- 说明：新表直接把 user_id 建进 create table（无历史数据要兼容，不走 skill.sql 的事后 add column 套路）。

-- ── 1) 系统通知 ─────────────────────────────────────────────────────────────
create table if not exists mem.sys_message (
    id          bigserial primary key,
    user_id     text        not null default 'owner',
    level       text        not null default 'info',        -- info | warn | critical
    title       text        not null,
    body        text        not null default '',
    source      text        not null default '',            -- 谁发的：catpaw / probe / paseo / owner
    active      boolean     not null default true,          -- 失效即不再展示（软删）
    modal       boolean     not null default false,         -- 打开面板是否弹模态框（重要通知才 true）
    acked       boolean     not null default false,         -- 已被确认
    acked_at    timestamptz,
    acked_by    text        not null default '',
    expires_at  timestamptz,                                -- 到期不再弹；空=长期有效
    created_at  timestamptz not null default now()
);

alter table mem.sys_message drop constraint if exists sys_message_level_ck;
alter table mem.sys_message add constraint sys_message_level_ck
    check (level in ('info','warn','critical'));

create index if not exists idx_sys_message_inbox
    on mem.sys_message (user_id, active, acked, created_at desc);
create index if not exists idx_sys_message_modal
    on mem.sys_message (user_id, active, modal, acked)
    where modal = true;

comment on table mem.sys_message is
'2026-12-01 多AI协作：系统通知（AI/探针写，面板打开弹未读 modal 消息）';

-- ── 2) AI 工具画像与优先级 ───────────────────────────────────────────────────
create table if not exists mem.ai_roster (
    id              text primary key,                       -- catpaw / workbuddy / trae-cn / paseo-pi / opencode ...
    user_id         text        not null default 'owner',
    name            text        not null,                   -- 展示名
    model           text        not null default '',       -- 当前模型
    vendor          text        not null default '',       -- 厂商/来源：meituan / local / bytedance ...
    pros            text        not null default '',       -- 优点
    cons            text        not null default '',       -- 缺点
    scenarios       text        not null default '',       -- 适合场景
    capabilities    jsonb       not null default '[]'::jsonb, -- 能力标签：["doc-batch","code","browser"]
    entrypoint      text        not null default '',       -- 调用入口：cli / daemon:port / ide
    is_free         boolean     not null default false,    -- 是否免费/本地
    is_preferred    boolean     not null default false,    -- 同等条件是否优先
    preferred_order integer     not null default 100,      -- 派单顺序，小的先用
    enabled         boolean     not null default true,     -- 停用即不参与派单
    role            text        not null default 'worker', -- worker(执行) / arbiter(可仲裁) / human(仅人工)
    health_status   text        not null default 'unknown',-- ok / degraded / down / unknown
    health_note     text        not null default '',
    last_health_at  timestamptz,
    current_task_id text        not null default '',       -- 冗余指向 mem.task_board.id，便于一屏看
    meta            jsonb       not null default '{}'::jsonb,
    created_at      timestamptz not null default now(),
    updated_at      timestamptz not null default now()
);

alter table mem.ai_roster drop constraint if exists ai_roster_role_ck;
alter table mem.ai_roster add constraint ai_roster_role_ck
    check (role in ('worker','arbiter','human'));
alter table mem.ai_roster drop constraint if exists ai_roster_health_ck;
alter table mem.ai_roster add constraint ai_roster_health_ck
    check (health_status in ('ok','degraded','down','unknown'));

create index if not exists idx_ai_roster_dispatch
    on mem.ai_roster (user_id, enabled, preferred_order);

comment on table mem.ai_roster is
'2026-12-01 多AI协作：AI 工具画像 + 派单优先级（自动主控的数据基础）';

-- 初始画像种子：本机在跑的几家，owner 可在线改。
insert into mem.ai_roster (id, name, model, vendor, pros, cons, scenarios, capabilities,
                           entrypoint, is_free, preferred_order, role, health_status)
values
 ('catpaw',   '妙手 CatPaw',      '待采集', 'meituan', '编排/文档/浏览器/automation/MCP 齐全，可调度宿主能力', '长跑需拆任务', '总指挥候选、看板、文档产出、跨工具编排', '["orchestrate","doc","browser","mcp"]', 'paw cli + MCP', false, 10, 'arbiter', 'unknown'),
 ('workbuddy','WorkBuddy',        '待采集', 'meituan', '全功能桌面 Agent，有 cli-env/connectors/审计日志', '待摸底', '独立子任务、后台长任务', '["desktop","long-task"]', 'cli(待确认)', false, 20, 'worker',  'unknown'),
 ('trae-cn',  'Trae CN',          '待采集', 'bytedance', 'IDE 内代码上下文强', '绑定 IDE', '代码修改、仓库级重构', '["code","repo"]', 'ide/plugin', true,  30, 'worker',  'unknown'),
 ('paseo-pi', 'Paseo + pi',       'swift-1.5-iq3_xxs', 'local', '本地、隐私、模型已调优(64K)', '单槽串行易堵，长上下文敏感', '文档批处理、标注、本地推理', '["doc-batch","label","local-llm"]', 'daemon 127.0.0.1:6767', true, 40, 'worker', 'ok'),
 ('opencode', 'opencode(-cli)',   '待采集', 'opencode', '终端编码 Agent，已在跑', '单进程长任务风险', '代码任务、脚本', '["code","script"]', 'cli', false, 50, 'worker', 'unknown')
on conflict (id) do nothing;

-- ── 3) 动作黑白名单 ─────────────────────────────────────────────────────────
create table if not exists mem.allow_deny_rule (
    id          bigserial primary key,
    user_id     text        not null default 'owner',
    effect      text        not null default 'deny',        -- allow(白) | deny(黑)
    scope       text        not null default 'action',      -- action | command | path | tool | domain
    pattern     text        not null,                       -- 匹配目标，如 launch-swift-fast.ps1
    match       text        not null default 'glob',        -- exact | prefix | glob | regex
    ai_id       text        not null default '',           -- 适用哪个 AI；空=全体
    reason      text        not null default '',           -- 为什么允许/禁止（给后来人和 AI 看）
    enabled     boolean     not null default true,
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now()
);

alter table mem.allow_deny_rule drop constraint if exists allow_deny_effect_ck;
alter table mem.allow_deny_rule add constraint allow_deny_effect_ck
    check (effect in ('allow','deny'));
alter table mem.allow_deny_rule drop constraint if exists allow_deny_scope_ck;
alter table mem.allow_deny_rule add constraint allow_deny_scope_ck
    check (scope in ('action','command','path','tool','domain'));
alter table mem.allow_deny_rule drop constraint if exists allow_deny_match_ck;
alter table mem.allow_deny_rule add constraint allow_deny_match_ck
    check (match in ('exact','prefix','glob','regex'));

create index if not exists idx_allow_deny_lookup
    on mem.allow_deny_rule (user_id, enabled, scope, effect);

comment on table mem.allow_deny_rule is
'2026-12-01 多AI协作：动作黑白名单，authorize() 在动手前判定 allow/deny/ask';

-- 默认种子（用户已定的两条边界；其余留待在线维护）：
--   恢复类动作（重启 Strata）默认自动放行；删除类一律不放行（转人工确认）。
insert into mem.allow_deny_rule (effect, scope, pattern, match, ai_id, reason) values
 ('allow', 'command', 'launch-swift-fast.ps1', 'glob', '', '用户 2026-12-01 定：Strata 恢复默认自动'),
 ('deny',  'action',  'delete',                'prefix','', '删除类动作一律先问，不自动执行')
on conflict do nothing;

commit;

-- 复核（跑完自查，输出应见 3 张表 + 5 条画像 + 2 条名单）
select 'sys_message' as t, count(*) from information_schema.tables
 where table_schema='mem' and table_name='sys_message'
union all select 'ai_roster', count(*) from information_schema.tables
 where table_schema='mem' and table_name='ai_roster'
union all select 'allow_deny_rule', count(*) from information_schema.tables
 where table_schema='mem' and table_name='allow_deny_rule';
select id, name, preferred_order, enabled from mem.ai_roster order by preferred_order;
select effect, scope, pattern, match, ai_id from mem.allow_deny_rule order by id;
