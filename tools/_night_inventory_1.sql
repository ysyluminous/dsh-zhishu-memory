\pset border 2
\pset format aligned

select 'mem' as db, pg_size_pretty(pg_database_size('mem')) as db_size,
       to_char(pg_postmaster_start_time(),'MM-DD HH24:MI') as started;

-- 前 22 张最占空间的表：活行、死行、总大小、上次 vacuum/analyze
select s.schemaname||'.'||s.relname as tbl,
       to_char(s.n_live_tup,   '999,999,999') as live,
       to_char(s.n_dead_tup,   '999,999,999') as dead,
       to_char(s.seq_scan,     '999,999,999') as seq_scan,
       to_char(s.idx_scan,     '999,999,999') as idx_scan,
       pg_size_pretty(pg_total_relation_size(s.relid::regclass)) as total,
       to_char(s.last_vacuum,    'MM-DD') as vac,
       to_char(s.last_autovacuum,'MM-DD') as avac,
       s.autovacuum_count as avac_n,
       to_char(s.last_analyze,   'MM-DD') as ana
from pg_stat_user_tables s
order by pg_total_relation_size(s.relid::regclass) desc
limit 22;

-- 各 schema 占用
select n.nspname as schema,
       count(*) filter (where c.relkind='r') as tables,
       pg_size_pretty(sum(pg_total_relation_size(c.oid))) as total
from pg_class c
join pg_namespace n on n.oid = c.relnamespace
where c.relkind in ('r','p','i','m','t','S')
  and n.nspname not in ('pg_catalog','information_schema','pg_toast')
group by 1
order by sum(pg_total_relation_size(c.oid)) desc
limit 12;

-- 索引数量与孤儿索引（无 pg_depend 归属）
select (select count(*) from pg_indexes where schemaname not in ('pg_catalog','information_schema')) as idx_total,
       (select count(*) from pg_class c join pg_namespace n on n.oid=c.relnamespace
         where c.relkind='i' and n.nspname not in ('pg_catalog','information_schema')
           and not exists (select 1 from pg_index i where i.indexrelid = c.oid)) as orphan_idx,
       (select count(*) from pg_indexes where schemaname='mem' and indexname ~ '^__i_') as partition_idx;

-- 表数量清单（按 schema）
select n.nspname as schema, count(*) filter (where c.relkind='r') as tables,
       count(*) filter (where c.relkind='p') as partitions,
       count(*) filter (where c.relkind='v') as views
from pg_class c join pg_namespace n on n.oid=c.relnamespace
where c.relkind in ('r','p','v') and n.nspname not in ('pg_catalog','information_schema','pg_toast')
group by 1 order by 2 desc;
