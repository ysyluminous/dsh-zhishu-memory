-- 2026-12-06 · A3 增强：mem.agent_llm_call（业务日志，复盘与质量迭代用）
--
-- 用途：记录管线每次真实 LLM 调用——什么时间、调的哪个模型/端点、prompt 原文、
--       返回原文、token（含 cached/reasoning）、耗时、成败。与 agent_job.evidence
--       互补：evidence 记「做了什么」，本表记「模型说了什么」，便于复盘与 prompt/模型迭代。
-- 回滚：drop table mem.agent_llm_call;
begin;
create table if not exists mem.agent_llm_call (
    id               text primary key,
    job_id           text not null default '',
    user_id          text not null,
    phase            text not null default 'planner',
    at               timestamptz not null default now(),
    model            text not null default '',
    base_url         text not null default '',
    prompt           text not null default '',
    response         text not null default '',
    prompt_tokens    int,
    completion_tokens int,
    cached_tokens    int,
    reasoning_tokens int,
    latency_ms       numeric,
    ok               boolean not null default false,
    error            text not null default '',
    created_at       timestamptz not null default now()
);
create index if not exists agent_llm_call_user_at on mem.agent_llm_call (user_id, at desc);
create index if not exists agent_llm_call_job on mem.agent_llm_call (job_id);
comment on table mem.agent_llm_call is 'Agentic 管线业务日志：每次 LLM 调用的 prompt/response/token/耗时';
commit;
select 'agent_llm_call' as tbl, count(*) as rows from mem.agent_llm_call;
