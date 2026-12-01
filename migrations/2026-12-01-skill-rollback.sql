-- 2026-12-01 skill 表回滚：删掉本次新增的两张表与全部索引。
-- ⚠ 会删除已录入的 skill 数据（含正文 mem.doc 中 kind='skill' 的行需另行处理）。
-- 执行需用户批红。

drop table if exists mem.skill_hit cascade;
drop table if exists mem.skill cascade cascade;

-- 正文（可选清理）：kind='skill' 的 doc 行。默认保留，避免误删；需要时手动执行。
-- delete from mem.doc where kind = 'skill';
