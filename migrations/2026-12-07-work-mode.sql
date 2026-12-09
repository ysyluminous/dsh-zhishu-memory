-- 2026-12-07 work_mode（t-20261207-63bca4）：自由模式/决策模式单一真源
--
-- 背景：账号主 2026-12-07 定「自由模式 free / 决策模式 decision」
--       （规则原文 cloud/owner/20261207-66a66295.md）。
-- 落地：复用 mem.item_state(subject_type='work_mode', subject_id='owner')，
--       不新建表（TABLE_REUSE_FIRST）；只补一个可空的到期时间列 until_at。
--       其他 subject_type 不受影响（item_state 的状态约束都是 subject_type 条件式）。
-- 应用侧同样会做一次 `add column if not exists`（app/work_mode.py:ensure_schema），
-- 部署顺序无论如何都不会出现「代码等 DDL」。幂等可重跑。

alter table mem.item_state add column if not exists until_at timestamptz;

comment on column mem.item_state.until_at is
  '到期时间（work_mode 用）：until_at 到期后读路径自动回落 decision 并注明；其余 subject_type 不写此列';
