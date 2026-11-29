\pset border 2
\pset format aligned

-- 大表按月分布（续）
select 'hindsight_trace' as tbl, to_char(created_at,'YYYY-MM') as ym, count(*) as n,
       pg_size_pretty(sum(octet_length(payload::text))) as payload_bytes
from mem.hindsight_trace group by 1,2 order by 2;

select 'ctx_trace' as tbl, to_char(created_at,'YYYY-MM') as ym, count(*) as n,
       pg_size_pretty(sum(octet_length(payload::text))) as payload_bytes
from mem.ctx_trace group by 1,2 order by 2;

select 'audit' as tbl, to_char(created_at,'YYYY-MM') as ym, count(*) as n
from mem.audit group by 1,2 order by 2;

-- live_event：已对账 / 未对账 占比（对账完的是摄取缓冲）
select case when reconciled_at is not null then 'reconciled' else 'pending' end as st,
       count(*) as n,
       pg_size_pretty(sum(octet_length(text))) as text_bytes,
       to_char(min(created_at),'YYYY-MM-DD HH24:MI') as first_row,
       to_char(max(created_at),'YYYY-MM-DD HH24:MI') as last_row
from mem.live_event group by 1 order by 1;

-- conv_message：老数据（>=24 个月 / >=12 个月）占比
select case when created_at < now() - interval '24 months' then 'a_lt_24mo'
            when created_at < now() - interval '12 months' then 'b_12_24mo'
            when created_at < now() - interval '6 months'  then 'c_6_12mo'
            else 'd_recent_6mo' end as bucket,
       count(*) as n, pg_size_pretty(sum(octet_length(text))) as text_bytes
from mem.conv_message group by 1 order by 1;

-- doc 体量与类别
select kind, count(*) as n,
       pg_size_pretty(sum(octet_length(body))) as body_bytes,
       to_char(max(updated_at),'YYYY-MM-DD') as last_upd
from mem.doc group by 1 order by 2 desc;

select 'conv' as tbl, count(*) as n,
       to_char(min(created_at),'YYYY-MM-DD') as first_day,
       to_char(max(created_at),'YYYY-MM-DD') as last_day
from mem.conv;

-- 会话与消息的孤儿检查（归档前先确认没有悬挂引用）
select count(*) as orphan_msgs
from mem.conv_message m left join mem.conv c on c.id = m.conversation_id
where c.id is null;

-- prompt_library / cms_resource 膨胀确认
select 'prompt_library' as tbl, count(*) as rows from mem.prompt_library;
select 'cms_resource' as tbl, count(*) as rows from cms.cms_resource;
select 'graph_edge' as tbl, count(*) as rows from mem.graph_edge;
