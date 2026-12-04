/**
 * zhishu-memory gate for Pi（Pi extension）
 *
 * 作用（与 plugin/opencode/index.ts 同一契约，三件事）：
 *   1. 每个新用户消息在第一次模型调用前 POST 本地 zhishu-memory 的 /gate，
 *      把「规则/红线 → 事项导航 → 相关文档」注入本轮上下文；
 *   2. 会话启动时把看板「等你处理」的第一条请示按五段式呈报给用户（时段内才呈）；
 *   3. 一轮结束检查本轮有没有 remember，没有就在下一轮开头提醒补写。
 *
 * 密钥不写进插件：运行时读 ~/.pi/agent/mcp.json 的 zhishu 条目
 * （url + headers["x-api-key"]，值支持 ${ENV} 与 !命令 两种形式，与 Pi 的 MCP 口径一致）；
 * 也可用环境变量覆盖：ZHISHU_MEMORY_URL / ZHISHU_MEMORY_API_KEY。
 *
 * 挂载位置：~/.pi/agent/extensions/zhishu-memory-gate/index.ts
 * 由 `node plugin/pi/install.mjs` 写一个转发壳指回本文件，源码只有一份、跟着仓库走。
 */
import { execSync } from "node:child_process";
import { appendFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { CONFIG_DIR_NAME, type ExtensionAPI } from "@earendil-works/pi-coding-agent";

const LOG = join(homedir(), ".pi", "agent", "zhishu-memory-gate.log");
const MCP_CONFIGS = [
  join(homedir(), ".pi", "agent", "mcp.json"),
  join(homedir(), ".pi", "mcp.json"),
];
const GATE_BUDGET = 3500; // 与 opencode 插件同口径
const LIGHT_BUDGET = 260;
// 超时按实测调：/gate p50 0.55s、p95 2.1s、p99 11.6s。给 4s，宁可慢一点也不要拿降级去注入。
const GATE_TIMEOUT_MS = Number(process.env.ZHISHU_GATE_TIMEOUT_MS || 4000);
const ASK_TIMEOUT_MS = Number(process.env.ZHISHU_ASK_TIMEOUT_MS || 2500);
const REPO_ROOTS = [
  process.env.ZHISHU_REPO_DIR,
  // 插件源码在 <repo>/plugin/pi/index.ts，向上两级就是仓库根
  (() => { try { return join(dirname(fileURLToPath(import.meta.url)), "..", ".."); } catch { return ""; } })(),
  "D:/code/dsh-zhishu-memory",
].filter(Boolean) as string[];
const FULL_MARK = "## 记忆门控（zhishu-memory 自动注入 · Pi）";
const DEGRADED_MARK = "## 记忆门控（zhishu-memory 注入降级 · Pi）";
const FAILED_MARK = "## 记忆门控（zhishu-memory 本轮失败 · Pi）";

/** 系统生成的伪用户消息不查记忆（子会话启动语 / 检查点摘要） */
const SYSTEM_QUERY = /^<conversation-checkpoint>|are a subagent spawned by another session/i;

type MemoryConfig = { baseUrl: string; apiKey: string; token: string };
type SessionState = {
  query: string;
  rules: string[];
  askKeys: string[]; // 本会话已呈报过的请示，避免同一轮反复催
  writebackMissing: boolean; // 上一轮收尾没 remember
  turnRemembered: boolean; // 本轮（自上一条 user 消息起）累计是否出现过 remember
  turnHasUser: boolean; // 本会话是否真的跑过用户轮（探针/空跑不算）
};

const sessions = new Map<string, SessionState>();

/** 新会话/缺字段的默认状态（避免每处重复字面量漏字段） */
const EMPTY_STATE: SessionState = {
  query: "",
  rules: [],
  askKeys: [],
  writebackMissing: false,
  turnRemembered: false,
  turnHasUser: false,
};

// ── 日志（失败绝不影响会话）──────────────────────────────────────────────
function log(event: string, data: Record<string, unknown>) {
  try {
    mkdirSync(dirname(LOG), { recursive: true });
    appendFileSync(LOG, `${new Date().toISOString()} ${event} ${JSON.stringify(data)}\n`, "utf8");
  } catch {
    /* 日志失败不能影响会话 */
  }
}

// ── 配置：从宿主自己的 MCP 配置里取地址与密钥 ────────────────────────────
function expandValue(raw: string): string {
  const withEnv = raw.replace(/\$\{([A-Z0-9_]+)\}/gi, (_m, name: string) => process.env[name] || "");
  if (!withEnv.startsWith("!")) return withEnv.trim();
  try {
    const out = execSync(withEnv.slice(1), { encoding: "utf8", timeout: 5000, stdio: ["ignore", "pipe", "ignore"] });
    const lines = out.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
    return (lines[lines.length - 1] || "").trim();
  } catch (error) {
    log("key_command_failed", { error: String(error) });
    return "";
  }
}

/**
 * 看板写操作令牌：按仓库口径只从环境变量 MEM_REVIEW_TOKEN 或 docker/.env 读，永不打印、永不落 git。
 * 取不到就只关「请示呈报」，/gate 照跑（/gate 走 x-api-key，与令牌是两套）。
 */
function loadToken(): string {
  const fromEnv = (process.env.MEM_REVIEW_TOKEN || process.env.ZHISHU_REVIEW_TOKEN || "").trim();
  if (fromEnv) return fromEnv;
  for (const root of REPO_ROOTS) {
    const envFile = join(root, "docker", ".env");
    if (!existsSync(envFile)) continue;
    try {
      for (const line of readFileSync(envFile, "utf8").split(/\r?\n/)) {
        if (line.startsWith("MEM_REVIEW_TOKEN=")) return line.split("=", 2)[1].trim();
      }
    } catch (error) {
      log("token_read_failed", { envFile, error: String(error) });
    }
  }
  return "";
}

function loadConfig(): MemoryConfig | null {
  const envUrl = process.env.ZHISHU_MEMORY_URL;
  const envKey = process.env.ZHISHU_MEMORY_API_KEY;
  const token = loadToken();
  if (envUrl && envKey) return { baseUrl: envUrl.replace(/\/mcp\/?$/, ""), apiKey: envKey, token };

  for (const path of MCP_CONFIGS) {
    if (!existsSync(path)) continue;
    try {
      const raw = readFileSync(path, "utf8").replace(/\/\/[^\n"]*$/gm, "");
      const cfg = JSON.parse(raw) as { mcpServers?: Record<string, { url?: string; headers?: Record<string, string> }> };
      const servers = cfg.mcpServers || {};
      const name = Object.keys(servers).find((key) => /zhishu/i.test(key));
      if (!name) continue;
      const entry = servers[name];
      const url = (entry?.url || "").trim();
      const keyRaw = (entry?.headers?.["x-api-key"] || entry?.headers?.["X-Api-Key"] || "").trim();
      if (!url || !keyRaw) continue;
      const apiKey = expandValue(keyRaw);
      if (!apiKey) return null; // 取不到密钥就整体停用，绝不带空密钥打服务端
      return { baseUrl: url.replace(/\/mcp\/?$/, ""), apiKey, token };
    } catch (error) {
      log("config_read_failed", { path, error: String(error) });
    }
  }
  return null;
}

// ── HTTP ────────────────────────────────────────────────────────────────
async function call<T>(
  cfg: MemoryConfig,
  path: string,
  init?: RequestInit,
  timeoutMs = GATE_TIMEOUT_MS,
  auth: "key" | "token" = "key",
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  // /gate 走 x-api-key；/console/api/asks* 属管理面，只认登录会话或 x-review-token（app/console_auth.py）。
  const authHeader = auth === "token" ? { "x-review-token": cfg.token } : { "x-api-key": cfg.apiKey };
  try {
    const response = await fetch(`${cfg.baseUrl}${path}`, {
      ...init,
      headers: { "content-type": "application/json", ...authHeader, ...(init?.headers || {}) },
      signal: controller.signal,
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return (await response.json()) as T;
  } finally {
    clearTimeout(timer);
  }
}

function clip(text: string, max: number): string {
  if (text.length <= max) return text;
  const cut = text.slice(0, Math.max(1, max - 20));
  const at = cut.lastIndexOf("\n");
  return `${at > 0 ? cut.slice(0, at) : cut}\n…（已按预算截断）`;
}

// ── /gate 渲染（与 opencode 插件同构，工具名换成 Pi 的 mcp__zhishu__*）───
type GateResponse = {
  context?: unknown;
  rules?: unknown;
  results?: unknown;
  degraded?: unknown;
  reason?: unknown;
};

function renderGate(data: GateResponse): string {
  const context = typeof data.context === "string" ? data.context : "";
  const tail =
    "\n\n收尾：结论必须 remember（decision/rule/postmortem），并 review(pass)；规则/红线优先于主任务。" +
    "要正文用 mcp__zhishu__doc_get(path)，一次最多 2 篇。";
  if (context.trim()) {
    return [
      FULL_MARK,
      "按「规则/红线 → 事项 → 文档」排列；本块只有标题+描述+路径。",
      "",
      clip(context.trim(), GATE_BUDGET),
      tail,
    ].join("\n");
  }

  const rules = Array.isArray(data.rules) ? (data.rules as GateItem[]) : [];
  const results = Array.isArray(data.results) ? (data.results as GateItem[]) : [];
  if (rules.length === 0 && results.length === 0) {
    if (data.reason === "degraded" || data.degraded) {
      return `${DEGRADED_MARK}\n/gate 降级（${String(data.reason || "degraded")}）：动手前自己调 mcp__zhishu__search，收尾照常 remember。`;
    }
    return "";
  }
  const lines = [FULL_MARK, ""];
  for (const item of rules.slice(0, 6)) {
    lines.push(`- [${item.kind || "rule"}/${item.priority ?? "-"}] ${item.title || ""}`);
    if (item.snippet) lines.push(`  ${item.snippet}`);
  }
  for (const item of results.slice(0, 5)) {
    lines.push(`- [${item.kind || "doc"}] ${item.title || ""}`);
    if (item.snippet) lines.push(`  ${item.snippet}`);
  }
  lines.push(tail);
  return clip(lines.join("\n"), GATE_BUDGET);
}

type GateItem = { kind?: string; priority?: number; title?: string; snippet?: string };

function ruleTitles(data: GateResponse): string[] {
  const rules = Array.isArray(data.rules) ? (data.rules as GateItem[]) : [];
  return rules.map((item) => (typeof item.title === "string" ? item.title : "")).filter(Boolean);
}

// ── 请示：五段式呈报（只在时段内、每条每会话只呈一次）─────────────────────
type AskRow = {
  ask_key?: string;
  title?: string;
  body?: string;
  options?: unknown;
  recommend?: string;
  priority?: number;
  due_at?: string;
  overdue?: boolean;
  status?: string;
};
type WindowStatus = { in_window?: boolean; next_start?: string; now?: string };

async function fetchPending(cfg: MemoryConfig): Promise<{ rows: AskRow[]; window: WindowStatus }> {
  if (!cfg.token) throw new Error("缺 MEM_REVIEW_TOKEN（环境变量或 docker/.env），请示呈报停用");
  const list = await call<{ ok: boolean; rows?: AskRow[] }>(
    cfg,
    "/console/api/asks?status=pending&limit=6",
    { method: "GET" },
    ASK_TIMEOUT_MS,
    "token",
  );
  const rows = Array.isArray(list.rows) ? list.rows : [];
  let window: WindowStatus = {};
  try {
    window =
      (await call<WindowStatus>(cfg, "/console/api/asks/window", { method: "GET" }, ASK_TIMEOUT_MS, "token")) || {};
  } catch {
    /* 时段口径取不到就不催 */
  }
  return { rows, window };
}

/** 列表行不带正文与选项，五段式要按 ask_key 再取一次 detail。 */
async function fetchAskDetail(cfg: MemoryConfig, askKey: string): Promise<AskRow | null> {
  try {
    const data = await call<{ ok: boolean; row?: AskRow }>(
      cfg,
      `/console/api/asks/detail?ask_key=${encodeURIComponent(askKey)}`,
      { method: "GET" },
      ASK_TIMEOUT_MS,
      "token",
    );
    return data.row || null;
  } catch (error) {
    log("ask_detail_failed", { ask_key: askKey, error: String(error) });
    return null;
  }
}

function renderAsk(row: AskRow): string {
  const options = (Array.isArray(row.options) ? row.options : []) as {
    key?: string;
    label?: string;
    desc?: string;
    pros?: string;
    cons?: string;
  }[];
  const lines = [
    "## 等你拍板（zhishu-memory 请示 · 五段式）",
    "要做：把下面五段原样写进回复正文呈报给用户（一段不落），然后停下等答复。",
    "红线：用户亲口说出选项之前，禁止调用 ask_answer / ask_ack，禁止自己选定选项，"
      + "禁止把历史口头意见、文档里的旧拍板、上一轮批注当成本条拍板。",
    `ask_key=${row.ask_key || ""} · 优先级 ${row.priority ?? "-"} · 到期 ${row.due_at || "-"}` +
      (row.overdue ? " · 已超时（先 ask_defer 挂起，转做不需决策的事）" : ""),
    "",
    `【决策标题】${row.title || ""}`,
    `【决策描述】${(row.body || "").trim()}`,
    "【决策选项】",
  ];
  for (const item of options) {
    lines.push(`${item.key || "-"}. ${item.label || ""}${item.desc ? ` — ${item.desc}` : ""}`);
    if (item.pros) lines.push(`   收益：${item.pros}`);
    if (item.cons) lines.push(`   代价：${item.cons}`);
  }
  lines.push(`【客观推荐】${row.recommend || ""}`);
  lines.push(
    "",
    "用户亲口选定后你才能代录：mcp__zhishu__ask_answer(ask_key, 选项, 用户原话)；",
    "接盘：ask_answers → 照答复执行 → remember(kind=decision，正文带 ask_key) → ask_ack。",
    "红线：删数据 / 花钱 / 改行为永不自动执行，未拍板不动手。",
  );
  return clip(lines.join("\n"), 2200);
}

// ── 收尾写回检查 ─────────────────────────────────────────────────────────
/** 本轮是否写过 remember：MCP 直调 mcp__zhishu__remember，或 codemode 里 tools.remember(...) */
function sawRemember(messages: readonly unknown[]): boolean {
  for (const raw of messages) {
    const message = raw as { role?: string; content?: unknown };
    if (message?.role !== "assistant") continue;
    const parts = Array.isArray(message.content) ? (message.content as unknown[]) : [];
    for (const part of parts) {
      const call = part as { type?: string; name?: string; arguments?: Record<string, unknown> };
      if (call?.type !== "toolCall") continue;
      const name = String(call.name || "");
      if (/(^|__)remember$/.test(name)) return true;
      if (name === "codemode" || name === "tool_search" || name === "searchTools") {
        const blob = JSON.stringify(call.arguments || {});
        if (/(tools|await tools)\s*\.\s*remember\s*\(/.test(blob) || /__remember\b/.test(blob)) return true;
      }
    }
  }
  return false;
}

/** 本轮是否真调了请示写工具（ask_answer / ask_ack / ask_defer），用于留证与提醒 */
function sawAskWrites(messages: readonly unknown[]): { name: string; ask_key?: string }[] {
  const hits: { name: string; ask_key?: string }[] = [];
  for (const raw of messages) {
    const message = raw as { role?: string; content?: unknown };
    if (message?.role !== "assistant") continue;
    const parts = Array.isArray(message.content) ? (message.content as unknown[]) : [];
    for (const part of parts) {
      const call = part as { type?: string; name?: string; arguments?: Record<string, unknown> };
      if (call?.type !== "toolCall") continue;
      const name = String(call.name || "");
      if (!/(ask_answer|ask_ack|ask_defer)$/i.test(name)) continue;
      hits.push({ name: name.split("__").pop() || name, ask_key: String(call.arguments?.ask_key || "") });
    }
  }
  return hits;
}

function writebackNote(): string {
  return clip(
    [
      "## 记忆写回提醒（zhishu-memory）",
      "上一轮收尾没有出现 remember。本轮结束前：有结论/规则/复盘就 mcp__zhishu__remember（decision/rule/postmortem）并 review(pass)；",
      "确实没有可写的结论，回一句「本轮无需写回」即可，别再重复提醒。",
    ].join("\n"),
    LIGHT_BUDGET,
  );
}

// ── 写回判定与兜底（t-20261202-82323c）────────────────────────────────────
// 为什么不在 agent_end 里判：Paseo 起的会话里，一次用户消息会触发多次 agent_end
// （子代理各自结束），且 event.messages 常常只带最后 1 条 → 逐次判定既误报
// （实测 7d83e5 明明调了 remember 仍被记 22 次 missing）又刷屏。
// 现在：判定只在「上一条 user 消息已结束」与「会话收尾」两个点做，结果
// ① 写本地 pending 台账（进程重启不丢）；② 上报服务端审计（面板可查）；
// ③ 有 UI 才弹通知（Paseo 无 UI 时前两样仍然生效——这就是兜底）。
const PENDING_FILE = join(homedir(), ".pi", "agent", "zhishu-writeback-pending.json");

type WritebackGap = {
  sessionId: string;
  ts: string;
  reason: string;
  turnHasUser: boolean;
};

function loadPending(): WritebackGap[] {
  try {
    const raw = readFileSync(PENDING_FILE, "utf8");
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? (arr as WritebackGap[]) : [];
  } catch {
    return [];
  }
}

function pushPending(gap: WritebackGap): void {
  try {
    const arr = loadPending().slice(-99); // 只留最近 100 条，防无限增长
    arr.push(gap);
    mkdirSync(dirname(PENDING_FILE), { recursive: true });
    writeFileSync(PENDING_FILE, JSON.stringify(arr, null, 2), "utf8");
  } catch (error) {
    log("pending_write_failed", { error: String(error) });
  }
}

/** 上报服务端审计（失败只记本地，不抛——写回兜底不能反过来打断会话）。 */
async function reportGap(cfg: MemoryConfig, gap: WritebackGap): Promise<void> {
  try {
    await call<{ ok: boolean }>(
      cfg,
      "/console/api/writeback/report",
      {
        method: "POST",
        body: JSON.stringify({
          session_id: gap.sessionId,
          reason: gap.reason,
          turn_has_user: gap.turnHasUser,
        }),
      },
      3000,
      "token",
    );
  } catch (error) {
    log("report_failed", { sessionId: gap.sessionId, error: String(error) });
  }
}

/**
 * 判定一次写回：返回要注入给模型的提醒文本（没写回时），或 null（已写回）。
 * 调用点：① 新 user 消息（判上一轮）；② session_shutdown（判整个会话）。
 * 只在「本轮真的有过用户输入」且「没见过 remember」时才判 missing。
 */
function judgeWriteback(
  sessionId: string,
  ctx: { hasUI?: boolean; ui?: { notify: (msg: string, level: string) => void } },
  state: SessionState,
  cfg: MemoryConfig,
): string | null {
  const wrote = state.turnRemembered;
  const hasUser = state.turnHasUser;
  sessions.set(sessionId, { ...state, writebackMissing: !wrote });

  // 探针/空跑（没有真实用户轮）不算漏写回
  if (!hasUser) {
    log("writeback_skip_no_user_turn", { sessionId });
    return null;
  }
  if (wrote) {
    log("writeback_ok", { sessionId });
    return null;
  }

  const gap: WritebackGap = {
    sessionId,
    ts: new Date().toISOString(),
    reason: "本轮结束未见 remember",
    turnHasUser: true,
  };
  pushPending(gap);
  void reportGap(cfg, gap);
  log("writeback_missing", { sessionId, pending: true, reported: true });
  if (ctx.hasUI) {
    ctx.ui.notify("智枢：本轮结束未见 remember，收尾请补写（无结论回一句「无需写回」）", "warning");
  }
  return writebackNote();
}


export default function (pi: ExtensionAPI) {
  const cfg = loadConfig();
  if (!cfg) {
    log("disabled", { reason: "zhishu mcp entry not found in ~/.pi/agent/mcp.json" });
    return;
  }

  const sessionIdOf = (ctx: { sessionManager?: { getSessionId?: () => string } }): string => {
    try {
      return String(ctx?.sessionManager?.getSessionId?.() || "unknown");
    } catch {
      return "unknown";
    }
  };

  // ① 会话启动：把「等你处理」的第一条请示挂起，等第一次用户提示时呈报
  pi.on("session_start", async (_event, ctx) => {
    const sessionId = sessionIdOf(ctx);
    sessions.set(sessionId, sessions.get(sessionId) || EMPTY_STATE);
    try {
      const { rows, window } = await fetchPending(cfg);
      if (rows.length && window.in_window && ctx.hasUI) {
        ctx.ui.notify(`智枢：${rows.length} 条请示等你拍板（优先：${rows[0].title}）`, "info");
        log("ask_pending_noticed", { sessionId, total: rows.length, top: rows[0].ask_key });
      }
    } catch (error) {
      log("ask_pending_failed", { sessionId, error: String(error) });
    }
  });

  // ② 每轮第一次模型调用前：/gate 注入 + 请示呈报 + 写回提醒
  pi.on("before_agent_start", async (event, ctx) => {
    if (event.messageType !== "user") return; // 自定义消息启动的运行不重复查记忆
    const sessionId = sessionIdOf(ctx);
    const prior = sessions.get(sessionId) || EMPTY_STATE;
    const prompt = String(event.prompt || "").trim();
    if (!prompt || SYSTEM_QUERY.test(prompt)) return;

    // ②-0 上一轮写回判定（新的一条 user 消息 = 上一轮已彻底结束）。
    // 放在最前面：即便本轮 /gate 失败，也要先把上一轮「没写回」这件事说清楚。
    const overdue = judgeWriteback(sessionId, ctx, prior, cfg);

    const blocks: string[] = [];
    if (overdue) blocks.push(overdue);
    // 新的一轮开始：清空本轮累计（上一轮的判定已做完）。
    // 后续 gate 分支一律基于 base 写状态，别再用 prior —— 否则会把
    // turnHasUser/turnRemembered 冲回上一轮的值（实测踩过）。
    const base: SessionState = { ...prior, turnRemembered: false, turnHasUser: true };
    sessions.set(sessionId, base);

    // ②-1 记忆门控
    try {
      const data = await call<GateResponse>(
        cfg,
        "/gate",
        {
          method: "POST",
          body: JSON.stringify({
            source: "pi",
            conversation_id: sessionId,
            query: prompt,
            role: "user",
            mode: "fast", // L1 索引快车道：只回标题+描述+路径
          }),
        },
        GATE_TIMEOUT_MS,
      );
      const block = renderGate(data);
      if (block) blocks.push(block);
      sessions.set(sessionId, { ...base, query: prompt, rules: ruleTitles(data) });
      log("injected", { sessionId, query: prompt.slice(0, 120), chars: block.length });
    } catch (error) {
      // 失败不留去重标记：本轮后续仍有轻量提醒，服务端恢复即可补上
      sessions.set(sessionId, { ...base, query: prompt, rules: [] });
      blocks.push(
        `${FAILED_MARK}\nzhishu-memory /gate 未取到（${String(
          error,
        )}）；动手前先调 mcp__zhishu__gate 或 search，收尾照常 remember + review(pass)。`,
      );
      log("failed", { sessionId, query: prompt.slice(0, 120), error: String(error) });
    }

    // ②-2 待拍板请示：每会话每条只呈一次，时段外不呈
    try {
      const { rows, window } = await fetchPending(cfg);
      const top = rows.find((row) => row.ask_key && !prior.askKeys.includes(row.ask_key));
      if (top?.ask_key && window.in_window) {
        const detail = (await fetchAskDetail(cfg, top.ask_key)) || top;
        blocks.push(renderAsk(detail));
        sessions.set(sessionId, { ...(sessions.get(sessionId) || prior), askKeys: [...prior.askKeys, top.ask_key] });
        log("ask_reported", { sessionId, ask_key: top.ask_key });
      } else if (top?.ask_key) {
        log("ask_skipped_out_of_window", { sessionId, ask_key: top.ask_key, next_start: window.next_start });
      }
    } catch (error) {
      log("ask_report_failed", { sessionId, error: String(error) });
    }

    // ②-3 上一轮未写回的提醒
    if (prior.writebackMissing) {
      blocks.push(writebackNote());
      sessions.set(sessionId, { ...(sessions.get(sessionId) || prior), writebackMissing: false });
      log("writeback_reminded", { sessionId });
    }

    if (!blocks.length) return;
    return {
      message: {
        customType: "zhishu-memory",
        content: blocks.join("\n\n"),
        display: false, // 不进聊天界面，只进模型上下文
      },
    };
  });

  // ③ 一轮结束：只累计，不判定（子代理会触发多次 agent_end，且 event.messages
  // 常常只带最后 1 条，逐次判定会把「调过 remember」误报成没调）。
  // 真正的判定在：新一条 user 消息（上一轮结束）或 session_shutdown（会话收尾）。
  pi.on("agent_end", async (event, ctx) => {
    const sessionId = sessionIdOf(ctx);
    const current = sessions.get(sessionId) || EMPTY_STATE;
    const messages = Array.isArray(event.messages) ? event.messages : [];
    if (sawRemember(messages)) {
      sessions.set(sessionId, { ...current, turnRemembered: true });
    }
    log(sawRemember(messages) ? "writeback_seen" : "turn_tick", {
      sessionId,
      messages: messages.length,
      turnRemembered: sessions.get(sessionId)?.turnRemembered === true,
    });
    // 自拍板留证：请示写工具被本轮真调用过就记下（红线：AI 绝不代替用户拍板）。
    const calls = sawAskWrites(messages);
    if (calls.length) log("ask_tool_called", { sessionId, calls });
    if (calls.length && ctx.hasUI) {
      ctx.ui.notify(`智枢：本轮调用了 ${calls.map((item) => item.name).join("/")}，请核对是不是用户亲口拍的板`, "warning");
    }
  });

  // ④ 手动入口：/asks 看清单，/zhishu-gate <query> 补查一次
  pi.registerCommand("asks", {
    description: "智枢：列出等你拍板的请示（五段式，只展开第一条）",
    handler: async (_args, ctx) => {
      try {
        const { rows, window } = await fetchPending(cfg);
        if (!rows.length) {
          ctx.ui.notify("智枢：没有等你拍板的请示", "info");
          if (ctx.hasUI) ctx.ui.setWidget("zhishu-asks", undefined);
          return;
        }
        const lines = [
          `等你拍板 ${rows.length} 条 · 时段内=${window.in_window ? "是" : "否"}`,
          renderAsk((await fetchAskDetail(cfg, rows[0].ask_key || "")) || rows[0]),
          ...rows.slice(1).map((row) => `- [${row.priority ?? "-"}] ${row.title}（${row.ask_key}）`),
        ];
        if (ctx.hasUI) ctx.ui.setWidget("zhishu-asks", lines);
        ctx.ui.notify(`智枢：${rows.length} 条等你拍板，已展开第一条`, "info");
      } catch (error) {
        ctx.ui.notify(`智枢：取请示失败（${String(error)}）`, "error");
      }
    },
  });

  pi.registerCommand("zhishu-writeback", {
    description: "智枢：查看未写回台账（本地 pending + 是否已上报服务端）",
    handler: async (_args, ctx) => {
      const arr = loadPending();
      if (!arr.length) {
        ctx.ui.notify("智枢：没有未写回记录", "info");
        return;
      }
      const lines = arr
        .slice(-10)
        .map((gap) => `- ${gap.ts} · ${gap.sessionId} · ${gap.reason}`);
      if (ctx.hasUI) ctx.ui.setWidget("zhishu-asks", lines);
      ctx.ui.notify(`智枢：未写回 ${arr.length} 条（最近 10 条已列出）`, "warning");
    },
  });

  pi.registerCommand("zhishu-gate", {
    description: "智枢：手动查一次 /gate 并列出命中的规则/事项/文档",
    handler: async (args, ctx) => {
      const query = String(args || "").trim();
      if (!query) {
        ctx.ui.notify("用法：/zhishu-gate <要查的事>", "info");
        return;
      }
      try {
        const data = await call<GateResponse>(
          cfg,
          "/gate",
          { method: "POST", body: JSON.stringify({ source: "pi", query, mode: "fast", role: "user" }) },
          5000,
        );
        const block = renderGate(data);
        if (ctx.hasUI) ctx.ui.setWidget("zhishu-asks", block ? block.split("\n") : ["智枢：/gate 无命中"]);
        ctx.ui.notify(block ? "智枢：/gate 命中已列在上方" : "智枢：/gate 无命中", "info");
      } catch (error) {
        ctx.ui.notify(`智枢：/gate 失败（${String(error)}）`, "error");
      }
    },
  });

  pi.on("session_shutdown", async (_event, ctx) => {
    const sessionId = sessionIdOf(ctx);
    // 会话收尾：给最后一轮一个明确判定（Paseo 单轮任务只有这里能判到）。
    judgeWriteback(sessionId, ctx, sessions.get(sessionId) || EMPTY_STATE, cfg);
    if (ctx.hasUI) ctx.ui.setWidget("zhishu-asks", undefined);
    log("session_shutdown", { sessionId });
  });

  void CONFIG_DIR_NAME; // 预留：项目级配置路径口径
}
