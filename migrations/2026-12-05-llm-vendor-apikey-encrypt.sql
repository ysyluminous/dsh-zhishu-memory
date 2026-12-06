-- 2026-12-05 · A1 配置层：供应商密钥静态加密 + 默认端点标记
-- 父卡 t-20261205-56f0cd / 子卡 t-20261205-f01c48
--
-- 背景：mem.llm_vendor.api_key 此前明文入库（org_supply.py 自述 MVP）。
-- 本迁移只加列，不改数据；明文 → 密文的回填由 tools/encrypt_vendor_keys.py 完成。
-- 幂等：add column if not exists，可重复执行。
-- 回滚：先跑 `python tools/encrypt_vendor_keys.py --rollback`（把密文解回明文），
--       再跑 2026-12-05-llm-vendor-apikey-encrypt-rollback.sql。
begin;

alter table mem.llm_vendor
    add column if not exists api_key_enc text not null default '';

alter table mem.llm_model
    add column if not exists is_default boolean not null default false;

comment on column mem.llm_vendor.api_key_enc is 'api_key 的 Fernet 密文（enc:v1: 前缀）；明文列 api_key 迁移后置空';
comment on column mem.llm_model.is_default  is '面板默认端点标记（唯一，由 model_save 维护）';

commit;

select 'llm_vendor.api_key_enc' as col, count(*) as rows
  from mem.llm_vendor
union all
select 'llm_model.is_default', count(*) from mem.llm_model;
