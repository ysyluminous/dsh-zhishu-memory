-- 回滚：mem.doc_current / mem.doc_version / mem.supersede
-- 对应：2026-11-29-doc-version.sql（2026-11-29，版本管理 B 档，
--       方案 docs/ops/version-scheme-20261129.md，提案 cloud/owner/pending/20261129-ed820203.md）
-- 幂等：可重复执行；对象不存在时原样跳过。
--
-- 回滚会丢什么（签字前必须知道）：
--   1. 不丢任何正文：mem.doc 一行不删、supersede.jsonl / doc_history.jsonl 一条不动，
--      这两张表只是它们的投影，重跑 python tools/project_doc_version.py 即复原。
--   2. 丢「到期复审日」：review_on 只存在 mem.doc_version（JSONL 里没有这个字段），
--      回滚后到期巡检清单为空；补法是重新 remember 时再传 review_on。
--   3. 读侧行为退回今天之前：检索仍照旧隐藏被 supersede 的旧条（app/visibility.py 读 JSONL，
--      不依赖这两张表），只是命中项不再有 is_current / superseded_by / newer 标记，
--      面板列表退回不折叠历史版本。
--   4. 不碰 mem.doc / mem.doc_meta / mem.task_board / 数据卷 zhishu-mem-pgdata，也不删任何既有表。

drop view if exists mem.doc_current;

-- 本迁移给 mem.doc 补的表达式索引（表本身不动，只撤索引）
drop index if exists mem.doc_user_title_idx;

drop table if exists mem.doc_version;

drop table if exists mem.supersede;
