-- 2026-12-01 多 AI 组织体系 · 供应商/模型/岗位/任职 + 任务交底包（用户拍板「全部执行」）
-- 原则：ai_tool 不新建表（复用 ai_roster，仅加 tool_type/base_url）；密钥入库但全链路掩码。
-- 全部 if not exists / drop+add，可重复执行；回滚见同目录 -rollback.sql。

BEGIN;

-- ── 1. 供应商（七牛/腾讯/阿里云/opencode…）─────────────────────────────────
CREATE TABLE IF NOT EXISTS mem.llm_vendor (
  id              text PRIMARY KEY,
  user_id         text NOT NULL DEFAULT 'owner',
  vendor_key      text NOT NULL,
  name            text NOT NULL DEFAULT '',
  base_url        text NOT NULL,
  auth_style      text NOT NULL DEFAULT 'bearer',
  api_key         text NOT NULL DEFAULT '',          -- 原文；接口/页面只回 mask
  is_free         boolean NOT NULL DEFAULT false,
  priority_order  integer NOT NULL DEFAULT 100,
  status          text NOT NULL DEFAULT 'active',
  last_sync_at    timestamptz,
  last_error      text NOT NULL DEFAULT '',
  meta            jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, vendor_key)
);
ALTER TABLE mem.llm_vendor DROP CONSTRAINT IF EXISTS llm_vendor_status_ck;
ALTER TABLE mem.llm_vendor ADD CONSTRAINT llm_vendor_status_ck
  CHECK (status IN ('active','paused','error'));
COMMENT ON COLUMN mem.llm_vendor.api_key IS '明文存储（MVP），对外一律掩码，日志禁回显';
COMMENT ON COLUMN mem.llm_vendor.auth_style IS 'bearer | header';

-- ── 2. 模型（由供应商 base_url+/models 同步）──────────────────────────────
CREATE TABLE IF NOT EXISTS mem.llm_model (
  id                text PRIMARY KEY,
  user_id           text NOT NULL DEFAULT 'owner',
  vendor_id         text NOT NULL REFERENCES mem.llm_vendor(id) ON DELETE CASCADE,
  model_id          text NOT NULL,                   -- 如 qiniu/conatus-free
  label             text NOT NULL DEFAULT '',
  context_len       integer NOT NULL DEFAULT 0,
  max_output        integer NOT NULL DEFAULT 0,
  input_modalities  jsonb NOT NULL DEFAULT '["text"]'::jsonb,
  output_modalities jsonb NOT NULL DEFAULT '["text"]'::jsonb,
  is_free           boolean NOT NULL DEFAULT false,
  is_preferred      boolean NOT NULL DEFAULT false,
  priority_order    integer NOT NULL DEFAULT 100,
  enabled           boolean NOT NULL DEFAULT true,
  service_status    text NOT NULL DEFAULT '',
  description       text NOT NULL DEFAULT '',
  capabilities      jsonb NOT NULL DEFAULT '[]'::jsonb,
  synced_at         timestamptz,
  meta              jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, vendor_id, model_id)
);
CREATE INDEX IF NOT EXISTS idx_llm_model_pick ON mem.llm_model (user_id, enabled, is_free, priority_order);
CREATE INDEX IF NOT EXISTS idx_llm_model_vendor ON mem.llm_model (vendor_id);

-- ── 3. 岗位（总裁/复盘员…）─────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS mem.org_post (
  id             text PRIMARY KEY,
  user_id        text NOT NULL DEFAULT 'owner',
  post_key       text NOT NULL,                      -- president | reviewer | ops …
  title          text NOT NULL DEFAULT '',
  description     text NOT NULL DEFAULT '',
  do_rules       text NOT NULL DEFAULT '',
  dont_rules     text NOT NULL DEFAULT '',
  rule_refs      jsonb NOT NULL DEFAULT '[]'::jsonb, -- 关联 rule/redline ids/topics
  plan_refs      jsonb NOT NULL DEFAULT '[]'::jsonb, -- 方案文档锚点
  context_pack   jsonb NOT NULL DEFAULT '{}'::jsonb, -- 常驻背景/术语/约束（0 上下文注入）
  deliverable_spec text NOT NULL DEFAULT '',         -- 产出什么算合格
  status         text NOT NULL DEFAULT 'active',
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, post_key)
);
ALTER TABLE mem.org_post DROP CONSTRAINT IF EXISTS org_post_status_ck;
ALTER TABLE mem.org_post ADD CONSTRAINT org_post_status_ck
  CHECK (status IN ('active','idle','archived'));

-- ── 4. 岗位任职（换人留痕：今天 Strata+OpenCode，后天 pi…）─────────────────
CREATE TABLE IF NOT EXISTS mem.org_post_holder (
  id            bigserial PRIMARY KEY,
  user_id       text NOT NULL DEFAULT 'owner',
  post_id       text NOT NULL REFERENCES mem.org_post(id) ON DELETE CASCADE,
  roster_id     text NOT NULL DEFAULT '',            -- 由哪个 ai_roster 担任
  provider_desc text NOT NULL DEFAULT '',            -- 如 Strata:18500 + opencode-cli
  started_at    timestamptz NOT NULL DEFAULT now(),
  ended_at      timestamptz,
  switch_reason text NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_org_holder_now ON mem.org_post_holder (user_id, post_id, ended_at);
COMMENT ON TABLE mem.org_post_holder IS '现任=ended_at IS NULL；换人=旧行补 ended_at + 新行';

-- ── 5. 任务交底包（0 上下文可执行）+ 截止期 ────────────────────────────────
ALTER TABLE mem.collab_task ADD COLUMN IF NOT EXISTS brief jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE mem.collab_task ADD COLUMN IF NOT EXISTS deadline timestamptz;
COMMENT ON COLUMN mem.collab_task.brief IS '{background,constraints[],do[],dont[],acceptance[],acceptance_check,handoff_hint,review_by}';

-- ── 6. ai_roster 扩展：工具形态 + 接入地址 + 复盘角色 ───────────────────────
ALTER TABLE mem.ai_roster ADD COLUMN IF NOT EXISTS tool_type text NOT NULL DEFAULT 'agent';
ALTER TABLE mem.ai_roster ADD COLUMN IF NOT EXISTS base_url text NOT NULL DEFAULT '';
ALTER TABLE mem.ai_roster DROP CONSTRAINT IF EXISTS ai_roster_role_ck;
ALTER TABLE mem.ai_roster ADD CONSTRAINT ai_roster_role_ck
  CHECK (role IN ('worker','arbiter','human','reviewer'));

-- ── 7. 种子：两个岗位 + 初始任职（key 不落库，供应商由 tools/vendor_sync.py 灌入）──
INSERT INTO mem.org_post (id, user_id, post_key, title, description, do_rules, dont_rules, rule_refs, plan_refs, context_pack, deliverable_spec, status)
VALUES
 ('post-president','owner','president','总监（总裁）',
  '把零碎思路拆成 决策+方案+可执行小任务，对全局结果负责，不亲自做具体执行',
  '只做拆解/决策/派单/验收标准制定；产出必须能让 0 上下文的小模型直接开工',
  '不写具体代码/不做长任务；不越过白黑名单授权边界；不代替用户拍板红线事项',
  '["TABLE_REUSE_FIRST","REDLINE改代码五确认","跑批两次即止"]',
  '["desk_default_workspace/多AI协作指挥台-方案.md","desk_default_workspace/多AI组织体系-方案.md"]',
  '{"背景":"智枢记忆+协作指挥台已上线；术语:交底包=任务自带的背景/约束/验收;红线:删/重启共享系统须名单放行"}',
  'decision(带anchor) + 方案文档 + collab_task[](含brief)', 'active'),
 ('post-reviewer','owner','reviewer','复盘员',
  '对照 brief 验收每个任务，未完成要查因、给补救与改派建议，出复盘报告',
  '逐项核对 acceptance；写 postmortem/growth；给「怎么救这个 AI」的具体动作',
  '不改动业务代码；不替执行 AI 收尾；不复盘已达标任务',
  '["REDLINE踩坑必沉淀","汇报表述铁律"]', '[]',
  '{"飞轮":"失败→postmortem→rule/growth→下次任务 brief 引用"}',
  '复盘报告 + 补救动作 + 是否重派结论', 'active')
ON CONFLICT (user_id, post_key) DO NOTHING;

INSERT INTO mem.org_post_holder (user_id, post_id, roster_id, provider_desc, switch_reason)
VALUES ('owner','post-president','opencode','Strata :18500 + opencode-cli','初始配置：用户拍板「本地 Strata api + OpenCode」先当总监')
ON CONFLICT DO NOTHING;
INSERT INTO mem.org_post_holder (user_id, post_id, roster_id, provider_desc, switch_reason)
VALUES ('owner','post-reviewer','catpaw','妙手 CatPaw + Strata 本地','初始配置：复盘验收')
ON CONFLICT DO NOTHING;

COMMIT;
