\pset border 2
\pset format aligned

-- 1) 堆与索引分开看：索引占比高的表先 REINDEX
select s.schemaname||'.'||s.relname as tbl,
       pg_size_pretty(pg_table_size(s.relid::regclass))          as heap,
       pg_size_pretty(pg_indexes_size(s.relid::regclass))        as idx,
       pg_size_pretty(pg_total_relation_size(s.relid::regclass)) as total
from pg_stat_user_tables s
where s.schemaname in ('mem','cms','app','guoxue')
order by pg_total_relation_size(s.relid::regclass) desc
limit 24;

-- 2) 空表却有体积：索引膨胀，REINDEX 可回收
select s.schemaname||'.'||s.relname as tbl, s.n_live_tup as live,
       pg_size_pretty(pg_indexes_size(s.relid::regclass)) as idx
from pg_stat_user_tables s
where s.n_live_tup = 0 and pg_indexes_size(s.relid::regclass) > 1048576
order by pg_indexes_size(s.relid::regclass) desc
limit 30;

-- 3) 大表按月分布（看老数据占比）
select 'conv_message' as tbl, to_char(created_at,'YYYY-MM') as ym, count(*) as n,
       pg_size_pretty(sum(octet_length(text))) as text_bytes
from mem.conv_message group by 1,2 order by 2;

select 'live_event' as tbl, to_char(created_at,'YYYY-MM') as ym, count(*) as n,
       pg_size_pretty(sum(octet_length(text))) as text_bytes
from mem.live_event group by 1,2 order by 2;

select 'gate_log' as tbl, to_char(created_at,'YYYY-MM') as ym, count(*) as n
from mem.gate_log group by 1,2 order by 2;

select 'hindsight_trace' as tbl, to_char(created_at,'YYYY-MM') as ym, count(*) as n,
       pg_size_pretty(sum(octet_length(coalesce(payload,'')))) as payload_bytes
from mem.hindsight_trace group by 1,2 order by 2;

select 'ctx_trace' as tbl, to_char(created_at,'YYYY-MM') as ym, count(*) as n,
       pg_size_pretty(sum(octet_length(coalesce(payload,'')))) as payload_bytes
from mem.ctx_trace group by 1,2 order by 2;

select 'audit' as tbl, to_char(created_at,'YYYY-MM') as ym, count(*) as n
from mem.audit group by 1,2 order by 2;

-- 4) doc 体量与类别
select kind, count(*) as n,
       pg_size_pretty(sum(octet_length(body))) as body_bytes,
       to_char(max(updated_at),'YYYY-MM-DD') as last_upd
from mem.doc group by 1 order by 2 desc;

select 'conv' as tbl, count(*) as n,
       to_char(min(created_at),'YYYY-MM-DD') as first_day,
       to_char(max(created_at),'YYYY-MM-DD') as last_day
from mem.conv;
