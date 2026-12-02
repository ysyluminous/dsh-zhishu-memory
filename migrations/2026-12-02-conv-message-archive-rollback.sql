-- 回滚：2026-12-02-conv-message-archive.sql（只拆结构，不搬数据）
--
-- 注意：回滚只删视图与冷表结构。若冷表里已有数据，回滚前须先用
-- tools/archive_conv_message.py 的反向搬迁（INSERT INTO mem.conv_message
-- SELECT ... FROM back.conv_message）把数据搬回热表，否则原文会随 drop 丢失。
-- 幂等：全部 if exists，可重复执行。

drop view if exists mem.conv_message_all;
drop table if exists back.conv_message;
drop schema if exists back;