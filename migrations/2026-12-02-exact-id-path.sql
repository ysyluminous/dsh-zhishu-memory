-- t-20261202-4beec3：doc 按 id/path 精确检索——②索引加权部分
-- mem.doc.path 建 trigram 索引：ILIKE '%token%' 与 similarity(path, query) 走索引加速。
-- （①预过滤+置顶在 app/service.py::_exact_id_path_hits；排序权重在 _personal_rows score_doc。）
-- 回滚：见 migrations/2026-12-02-exact-id-path-rollback.sql

create index if not exists idx_doc_path_trgm
  on mem.doc using gin (path gin_trgm_ops);
