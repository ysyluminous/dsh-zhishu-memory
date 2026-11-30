#!/usr/bin/env node
/**
 * 智枢 Pi 插件自检（只读，不写库、不拍板）。
 *
 * 用法：
 *   node plugin/pi/check.mjs            # 人读
 *   node plugin/pi/check.mjs --json     # 机读（给 automation 收集）
 *
 * 口径：
 *   - 地址与 x-api-key 从 ~/.pi/agent/mcp.json 的 zhishu 条目读（支持 ${ENV} 与 !命令）；
 *   - 看板令牌只从环境变量 MEM_REVIEW_TOKEN 或 docker/.env 读，永不打印；
 *   - 全部是 GET 与 /gate（只读检索），不发 ask_answer / ask_ack，不动一条数据。
 */
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const MCP_CONFIGS = [
  join(homedir(), ".pi", "agent", "mcp.json"),
  join(homedir(), ".pi", "mcp.json"),
];
const REPO_ROOTS = [
  process.env.ZHISHU_REPO_DIR,
  join(dirname(fileURLToPath(import.meta.url)), "..", ".."),
  "D:/code/dsh-zhishu-memory",
].filter(Boolean);

const asJson = process.argv.includes("--json");
const results = [];
let bad = 0;

function record(name, ok, detail) {
  if (!ok) bad += 1;
  results.push({ name, ok, detail });
  if (!asJson) console.log(`${ok ? "OK  " : "FAIL"} ${name} · ${detail}`);
}

function expandValue(raw) {
  const withEnv = String(raw).replace(/\$\{([A-Z0-9_]+)\}/gi, (_m, name) => process.env[name] || "");
  if (!withEnv.startsWith("!")) return withEnv.trim();
  const out = execFileSync(withEnv.slice(1).split(" ")[0], withEnv.slice(1).split(" ").slice(1), {
    encoding: "utf8",
    timeout: 6000,
    shell: true,
  });
  const lines = out.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
  return (lines[lines.length - 1] || "").trim();
}

function loadConfig() {
  if (process.env.ZHISHU_MEMORY_URL && process.env.ZHISHU_MEMORY_API_KEY) {
    return {
      baseUrl: process.env.ZHISHU_MEMORY_URL.replace(/\/mcp\/?$/, ""),
      apiKey: process.env.ZHISHU_MEMORY_API_KEY.trim(),
    };
  }
  for (const path of MCP_CONFIGS) {
    if (!existsSync(path)) continue;
    const raw = readFileSync(path, "utf8").replace(/\/\/[^\n"]*$/gm, "");
    const servers = (JSON.parse(raw).mcpServers || {});
    const name = Object.keys(servers).find((key) => /zhishu/i.test(key));
    if (!name) continue;
    const entry = servers[name] || {};
    const url = String(entry.url || "").trim();
    const keyRaw = String(entry.headers?.["x-api-key"] || entry.headers?.["X-Api-Key"] || "").trim();
    if (!url || !keyRaw) continue;
    return { baseUrl: url.replace(/\/mcp\/?$/, ""), apiKey: expandValue(keyRaw) };
  }
  return null;
}

function loadToken() {
  const fromEnv = String(process.env.MEM_REVIEW_TOKEN || process.env.ZHISHU_REVIEW_TOKEN || "").trim();
  if (fromEnv) return fromEnv;
  for (const root of REPO_ROOTS) {
    const envFile = join(root, "docker", ".env");
    if (!existsSync(envFile)) continue;
    for (const line of readFileSync(envFile, "utf8").split(/\r?\n/)) {
      if (line.startsWith("MEM_REVIEW_TOKEN=")) return line.split("=")[1].trim();
    }
  }
  return "";
}

async function req(cfg, path, { method = "GET", token = false, body } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8000);
  try {
    const response = await fetch(`${cfg.baseUrl}${path}`, {
      method,
      headers: {
        "content-type": "application/json",
        ...(token ? { "x-review-token": cfg.token } : { "x-api-key": cfg.apiKey }),
      },
      body: body ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });
    const data = await response.json().catch(() => ({}));
    return { status: response.status, data };
  } finally {
    clearTimeout(timer);
  }
}

const cfg = loadConfig();
if (!cfg || !cfg.apiKey) {
  record("config", false, "取不到 zhishu 的 url/x-api-key（~/.pi/agent/mcp.json）");
} else {
  record("config", true, `base=${cfg.baseUrl} keylen=${cfg.apiKey.length}`);

  const health = await req(cfg, "/health");
  record("health", health.status === 200, `HTTP ${health.status}`);

  const gate = await req(cfg, "/gate", {
    method: "POST",
    body: { source: "pi-check", query: "智枢 插件 门控 自检", mode: "fast", role: "user" },
  });
  const g = gate.data || {};
  record(
    "gate",
    gate.status === 200 && g.ok === true,
    `HTTP ${gate.status} count=${g.count} rule_count=${g.rule_count} context=${(g.context || "").length}字`,
  );

  cfg.token = loadToken();
  record("token", Boolean(cfg.token), cfg.token ? `MEM_REVIEW_TOKEN 已取到（len=${cfg.token.length}，不打印）` : "缺令牌：请示呈报会停用");

  if (cfg.token) {
    const list = await req(cfg, "/console/api/asks?status=pending&limit=5", { token: true });
    const rows = Array.isArray(list.data?.rows) ? list.data.rows : [];
    record("asks_pending", list.status === 200 && list.data?.ok === true, `HTTP ${list.status} total=${list.data?.total}`);

    const win = await req(cfg, "/console/api/asks/window", { token: true });
    record("asks_window", win.status === 200 && typeof win.data?.in_window === "boolean", `HTTP ${win.status} in_window=${win.data?.in_window} next=${win.data?.next_start}`);

    if (rows.length) {
      const detail = await req(cfg, `/console/api/asks/detail?ask_key=${encodeURIComponent(rows[0].ask_key)}`, { token: true });
      const row = detail.data?.row || {};
      record(
        "asks_detail",
        detail.status === 200 && Boolean(row.body),
        `HTTP ${detail.status} ask_key=${rows[0].ask_key} body=${(row.body || "").length}字 options=${(row.options || []).length}`,
      );
    } else {
      record("asks_detail", true, "无 pending 请示，跳过 detail");
    }
  }
}

if (asJson) console.log(JSON.stringify({ ok: bad === 0, results }, null, 2));
console.log(bad === 0 ? "CHECK PASS" : `CHECK FAIL（${bad} 项）`);
process.exit(bad === 0 ? 0 : 1);
