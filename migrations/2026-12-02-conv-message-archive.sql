-- 智枢记忆：聊天原文冷热分层（热表 mem.conv_message 只留约 14 天，超期原文原子搬到 back.conv_message）
--
-- 背景：聊天原文全量热留 mem.conv_message（实测 232,877 行 / 626MB，近 30 天增 165,418 行），
--       整库 894MB，无归档、无生命周期。本迁移只建结构；数据搬迁由
--       tools/archive_conv_message.py 分批原子执行（WITH moved AS (DELETE ... RETURNING *)
--       INSERT INTO back...），不在 DDL 里搬数据。
--
-- 幂等：全部 if not exists / or replace，可重复执行。
-- 库：仅本地 docker（zhishu-mem-pg / db=mem）；执行时 --dsn 显式指向本地。

create schema if not exists back;

-- 冷表：列与默认值与热表逐列一致（LIKE INCLUDING DEFAULTS）；
-- 不抄热表的 pkey / conv_idx / created_idx（冷数据只用于按会话回查原文，
-- 另建一个小索引 (conversation_id, seq) 足够）。
create table if not exists back.conv_message (like mem.conv_message including defaults);

create index if not exists back_conv_message_conv_seq_idx
  on back.conv_message (conversation_id, seq);

-- 读取视图：回查原文（conv_get / conv_search / 审计 / 面板）统一走它；
-- 写入路径（ingest / sync / import_*）仍只写热表；同步游标保持热表语义。
create or replace view mem.conv_message_all as
select * from mem.conv_message
union all
select * from back.conv_message;