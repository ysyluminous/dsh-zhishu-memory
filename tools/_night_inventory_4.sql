\pset border 2
\pset format aligned

-- 已对账的 live_event 是否真的在 conv_message 里有同一份投影（归档前置校验）
select case when m.omni_id is not null then 'has_copy' else 'no_copy' end as st,
       count(*) as n,
       pg_size_pretty(sum(octet_length(l.text))) as text_bytes,
       to_char(min(l.created_at),'YYYY-MM-DD') as first_row,
       to_char(max(l.created_at),'YYYY-MM-DD') as last_row
from mem.live_event l
left join lateral (
    select 1 as omni_id from mem.conv_message m
    where m.conversation_id = l.conversation_id
      and m.seq = l.seq and m.role = l.role
      and m.content_hash = l.content_hash
    limit 1
) m on true
where l.reconciled_at is not null
group by 1 order by 1;

-- 老快照（content_hash 重复出现的行数，看重复度）
select dup, count(*) as rows from (
  select content_hash, count(*) as dup from mem.live_event
  where reconciled_at is not null group by 1
) t where dup > 1 group by 1 order by 1 desc limit 5;

-- 7 天前的已对账行（拟归档范围）
select count(*) as n,
       pg_size_pretty(sum(octet_length(text))) as text_bytes,
       to_char(min(created_at),'YYYY-MM-DD') as first_row,
       to_char(max(created_at),'YYYY-MM-DD') as last_row
from mem.live_event
where reconciled_at is not null and created_at < now() - interval '7 days';

-- 索引膨胀粗看：pgstat 索引命中与体积
select i.schemaname||'.'||i.tablename as tbl, i.indexname,
       pg_size_pretty(pg_relation_size(format('%I.%I', i.schemaname, i.indexname)::regclass)) as size
from pg_indexes i
where i.schemaname='mem' and i.tablename in ('doc','conv','conv_message','live_event','gate_log')
order by pg_relation_size(format('%I.%I', i.schemaname, i.indexname)::regclass) desc
limit 14;
