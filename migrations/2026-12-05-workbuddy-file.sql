-- WorkBuddy 增量水位表（C1 / t-20261205-1f0882）
-- 幂等；仅记录本地文件指纹，删除本地前用于复核与回滚依据
CREATE TABLE IF NOT EXISTS mem.workbuddy_file (
  path        text PRIMARY KEY,          -- 相对路径（workbuddy/<rel>）
  abs_path    text NOT NULL,
  sha256      text NOT NULL,
  size        bigint NOT NULL DEFAULT 0,
  imported_at timestamptz NOT NULL DEFAULT now(),
  deleted_at  timestamptz
);

COMMENT ON TABLE mem.workbuddy_file IS 'WorkBuddy 迁移水位：path 唯一，hash 不变则跳过';
