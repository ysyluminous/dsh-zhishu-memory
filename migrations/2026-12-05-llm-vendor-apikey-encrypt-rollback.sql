-- 回滚 2026-12-05-llm-vendor-apikey-encrypt.sql
--
-- ⚠ 顺序：先执行 `python tools/encrypt_vendor_keys.py --rollback` 把 api_key_enc
--   解回明文 api_key，再跑本脚本删列。若直接删列，密文密钥将不可恢复。
begin;

alter table mem.llm_model  drop column if exists is_default;
alter table mem.llm_vendor drop column if exists api_key_enc;

commit;
