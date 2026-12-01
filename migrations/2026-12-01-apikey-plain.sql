-- 2026-12-01 用户定：API key 收归页面管理 + 强制鉴权（MEM_REQUIRE_KEY=1）。
-- ① note：页面生成 key 时可写备注（用途、给哪个智能体）。
-- ② key_plain：新 key 的明文入库，供 #mcp 页眼睛按钮查看；老 key 只有哈希，查看显示「未存明文」。
-- 安全代价（已向用户说明）：明文在库里，能连库就能看 key；本服务只绑 loopback，收益大于代价。
alter table mem.api_key add column if not exists note text not null default '';
alter table mem.api_key add column if not exists key_plain text;
