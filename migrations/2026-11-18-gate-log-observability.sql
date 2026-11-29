-- gate 可观测性（2026-11-18）：区分「服务端成功但客户端早走」、标出接近 10s 的危险区、
-- 并记录 gate 内部阶段耗时，供 POST /gate/stats 聚合。
--
-- 背景：客户端 10s abort 之后，ASGI 不会立刻取消在跑的请求，服务端跑完仍落一行
-- ok=true / latency_ms=12000；插件那边记的是超时失败，模型一个字没拿到。
-- 于是同一次调用出现「服务端成功、客户端失败」，按客户端视角统计必须算失败。

-- 1) 阶段耗时（毫秒），键：ingest / recall / core / assemble / log
ALTER TABLE mem.gate_log ADD COLUMN IF NOT EXISTS stage_ms jsonb;

-- 2) 客户端在服务端跑完前已断开（客户端视角 = 失败；ok 仍是服务端视角的成功）
ALTER TABLE mem.gate_log ADD COLUMN IF NOT EXISTS client_gone boolean NOT NULL DEFAULT false;

-- 3) 危险区：latency_ms >= 9500（客户端 10s 超时前沿）
ALTER TABLE mem.gate_log ADD COLUMN IF NOT EXISTS slow boolean NOT NULL DEFAULT false;

-- 4) 聚合端点按时间窗查，补一个 created_at 倒序索引（现有 2738 行，重建成本可忽略）
CREATE INDEX IF NOT EXISTS gate_log_created_at_idx ON mem.gate_log (created_at DESC);

-- +goose Down
DROP INDEX IF EXISTS mem.gate_log_created_at_idx;
ALTER TABLE mem.gate_log DROP COLUMN IF EXISTS slow;
ALTER TABLE mem.gate_log DROP COLUMN IF EXISTS client_gone;
ALTER TABLE mem.gate_log DROP COLUMN IF EXISTS stage_ms;
