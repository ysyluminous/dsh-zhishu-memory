/**
 * zhishu-memory gate for OpenCode V2.
 *
 * 作用：每个新用户消息在第一次模型调用前，POST 本地 zhishu-memory 的 /gate，
 * 把「规则/红线 → 事项导航 → 相关文档」注入 system prompt；同一轮只注入一次。
 * 这就是 DSH 插件 agent/pre-step 门控的 OpenCode 等价物。
 *
 * 配置：不复制密钥。运行时从 ~/.config/opencode/opencode.jsonc 的
 * zhishu-memory MCP 条目里取 url + x-api-key；也可用环境变量覆盖：
 *   ZHISHU_MEMORY_URL, ZHISHU_MEMORY_API_KEY
 */
import { appendFileSync, existsSync, mkdirSync, readFileSync } from "node:fs";
import { execFile } from "node:child_process";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { Plugin } from "@opencode/plugin";

const LOG = join(homedir(), ".local", "share", "opencode", "zhishu-memory-gate.log");
const CONFIG = join(homedir(), ".config", "opencode", "opencode.jsonc");
const BUDGET = 3500;
// 2026-11-27：/gate 走 L1 索引快车道（服务端 P50<500ms，冷启动预热后同量级），
// 1500ms 是留给机器抖动与并发探针的余量；超时只降级成一行提醒，不再阻断。
const TIMEOUT_MS = 1500;

/**
 * 岗位漂移护栏（2026-12-07，t-20261207-ab4886）。
 * mem.post 是岗位唯一真源，agents/*.md 是 tools/post_sync.py 的生成物。
 * 这里只在 setup 跑一次 `post_sync --check` 做只读校验：有漂移就记日志 + 本轮 system 加一行警告。
 * 不写任何业务数据；python 缺失/读库失败一律降级成 unavailable，不影响会话。
 */
const REPO_ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const POST_SYNC = process.env.POST_SYNC_PY || join(REPO_ROOT, "tools", "post_sync.py");
const DRIFT_MARK = "## 岗位漂移警告";
const DRIFT_LINE =
  "## 岗位漂移警告：agents/*.md 与 mem.post 不一致，跑 post_sync --render";

type DriftState = { state: "ok" | "drift" | "unavailable"; detail: string; files?: string[] };

function checkPostDrift(): Promise<DriftState> {
  return new Promise((resolve) => {
    if (!existsSync(POST_SYNC)) {
      resolve({ state: "unavailable", detail: `missing ${POST_SYNC}` });
      return;
    }
    const python = process.env.POST_SYNC_PYTHON || "python";
    execFile(
      python,
      [POST_SYNC, "--check", "--json"],
      { cwd: REPO_ROOT, timeout: 8000, windowsHide: true, maxBuffer: 1024 * 1024 },
      (error, stdout, stderr) => {
        const out = String(stdout || "").trim();
        const err = String(stderr || "").trim();
        // 退出码 0=零漂移；1=有漂移；2=读库失败；其余（ENOENT/超时）按不可用处理
        const code = error && typeof error.code === "number" ? error.code : error ? -1 : 0;
        if (code === 0) {
          resolve({ state: "ok", detail: out || "no drift" });
          return;
        }
        if (code === 1) {
          let files: string[] = [];
          try {
            const parsed = JSON.parse(out) as { drift?: Array<{ file?: string }> };
            files = (parsed.drift || []).map((d) => d.file || "").filter(Boolean);
          } catch {
            // 非 JSON 输出时退回原文，仍然算漂移
          }
          resolve({ state: "drift", detail: out || err || "drift", files });
          return;
        }
        resolve({ state: "unavailable", detail: err || out || `exit ${code}` });
      },
    );
  });
}


/**
 * 进程内去重兜底（2026-11-27）。
 * 实测：同一句用户消息在 4 分钟里被注入了 7 次——ctx.storage 的去重在有些调用路径上
 * 不生效（hook 可能拿到新的 system 数组，storage 也可能异步失败），所以再加一层内存 Map。
 *
 * 2026-11-27 二次修正：一轮里平均有 ~40 次模型调用，而 system 每次重建，
 * 「每轮只注入一次」等于 39 次调用看不到规则。现在改成：
 *   第一次 → 全量索引（规则/事项/文档标题+描述+路径）
 *   同轮后续 → 一行轻量提醒 + 规则标题（约 150 字），成本可忽略、规则不丢。
 */
const lastTurnBySession = new Map<string, { query: string; rules: string[] }>();
const LIGHT_MARK = "## 记忆门控（继续生效）";

/** 系统生成的伪用户消息不查记忆：checkpoint 摘要、子会话启动语 */
const SYSTEM_QUERY = /^<conversation-checkpoint>|are a subagent spawned by another session/i;

type MemoryConfig = { baseUrl: string; apiKey: string };

function log(event: string, data: Record<string, unknown>) {
  try {
    mkdirSync(dirname(LOG), { recursive: true });
    appendFileSync(LOG, `${new Date().toISOString()} ${event} ${JSON.stringify(data)}\n`, "utf8");
  } catch {
    // 日志失败不能影响会话
  }
}

function loadConfig(): MemoryConfig | null {
  const envUrl = process.env.ZHISHU_MEMORY_URL;
  const envKey = process.env.ZHISHU_MEMORY_API_KEY;
  if (envUrl && envKey) {
    return { baseUrl: envUrl.replace(/\/mcp\/?$/, ""), apiKey: envKey };
  }
  try {
    const text = readFileSync(CONFIG, "utf8");
    const block = text.match(/"zhishu-memory"\s*:\s*\{[\s\S]{0,600}?\}/)?.[0] || "";
    const url = block.match(/"url"\s*:\s*"([^"]+)"/)?.[1] || "";
    const key = block.match(/"x-api-key"\s*:\s*"([^"]+)"/)?.[1] || "";
    if (!url || !key) return null;
    return { baseUrl: url.replace(/\/mcp\/?$/, ""), apiKey: key };
  } catch {
    return null;
  }
}

function partText(part: unknown): string {
  if (typeof part === "string") return part;
  if (part && typeof part === "object" && typeof (part as { text?: unknown }).text === "string") {
    return (part as { text: string }).text;
  }
  return "";
}

function contentText(content: unknown): string {
  if (typeof content === "string") return content;
  if (Array.isArray(content)) return content.map(partText).join("");
  return "";
}

function lastUserText(messages: ReadonlyArray<{ role?: string; content?: unknown }>): string {
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const message = messages[i];
    if (message?.role !== "user") continue;
    const text = contentText(message.content).trim();
    if (text) return text;
  }
  return "";
}

function clip(text: string, max: number): string {
  if (text.length <= max) return text;
  const cut = text.slice(0, Math.max(1, max - 20));
  const at = cut.lastIndexOf("\n");
  return `${at > 0 ? cut.slice(0, at) : cut}\n…（已按预算截断）`;
}

function renderGate(data: Record<string, unknown>): string {
  const context = typeof data.context === "string" ? data.context : "";
  if (context.trim()) {
    return [
      "## 记忆门控（zhishu-memory 自动注入 · L1 索引）",
      "按「规则/红线 → 事项 → 文档」排列；本块只有标题+描述+路径，正文按需 doc_get(path)（一次最多 2 篇）。",
      "",
      clip(context.trim(), BUDGET),
      "",
      "收尾：结论必须 remember（decision/rule/postmortem），并 review(pass)；规则/红线优先于主任务。",
    ].join("\n");
  }

  const rules = Array.isArray(data.rules) ? data.rules : [];
  const results = Array.isArray(data.results) ? data.results : [];
  if (rules.length === 0 && results.length === 0) return "";
  const lines = ["## 记忆门控（zhishu-memory 自动注入）", ""];
  for (const rule of rules.slice(0, 6)) {
    const item = rule as { kind?: string; priority?: number; title?: string; snippet?: string };
    lines.push(`- [${item.kind || "rule"}/${item.priority ?? "-"}] ${item.title || ""}`);
    if (item.snippet) lines.push(`  ${item.snippet}`);
  }
  for (const doc of results.slice(0, 5)) {
    const item = doc as { kind?: string; title?: string; snippet?: string };
    lines.push(`- [${item.kind || "doc"}] ${item.title || ""}`);
    if (item.snippet) lines.push(`  ${item.snippet}`);
  }
  lines.push("", "收尾：结论必须 remember（decision/rule/postmortem），并 review(pass)。");
  return clip(lines.join("\n"), BUDGET);
}

/** 从 gate 响应里取规则标题，供同轮后续调用的轻量提醒复用 */
function ruleTitles(data: Record<string, unknown>): string[] {
  const rules = Array.isArray(data.rules) ? data.rules : [];
  return rules
    .map((rule) => {
      const item = rule as { title?: string };
      return typeof item.title === "string" ? item.title : "";
    })
    .filter(Boolean);
}

/** 同轮后续调用的轻量提醒：门控标记 + 规则标题，约 150 字 */
function renderLight(rules: readonly string[]): string {
  const lines = [
    LIGHT_MARK,
    "本轮门控已加载，规则继续生效：",
    ...rules.slice(0, 8).map((title) => `- ${title}`),
    "",
    "要更多再调 search；收尾照常 remember + review(pass)。",
  ];
  return clip(lines.join("\n"), 200);
}

async function postGate(cfg: MemoryConfig, query: string, sessionID: string): Promise<Record<string, unknown>> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  try {
    const response = await fetch(`${cfg.baseUrl}/gate`, {
      method: "POST",
      headers: { "content-type": "application/json", "x-api-key": cfg.apiKey },
      body: JSON.stringify({
        source: "opencode",
        conversation_id: sessionID,
        query,
        role: "user",
        // L1 索引快车道：只返回 规则/事项/文档 的标题+描述+路径，正文按需 doc_get
        mode: "fast",
      }),
      signal: controller.signal,
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return (await response.json()) as Record<string, unknown>;
  } finally {
    clearTimeout(timer);
  }
}

export default Plugin.define({
  id: "zhishu-memory-gate",
  async setup(ctx) {
    // 岗位漂移只读校验：失败/超时都不影响会话，只是少了那行警告
    let drift: DriftState = { state: "unavailable", detail: "not checked" };
    try {
      drift = await checkPostDrift();
    } catch (error) {
      drift = { state: "unavailable", detail: String(error) };
    }
    log("post_drift", { state: drift.state, detail: drift.detail.slice(0, 500), files: drift.files || [] });

    const cfg = loadConfig();
    if (!cfg) {
      log("disabled", { reason: "zhishu-memory MCP config not found" });
      return;
    }

    await ctx.session.hook("context", async (event) => {
      const sessionID = String(event.sessionID);
      // 漂移警告与本轮任务无关，放在最前面：任何一次调用都能看到
      if (drift.state === "drift") {
        const already = event.system.some(
          (part) => typeof part.text === "string" && part.text.includes(DRIFT_MARK),
        );
        if (!already) event.system.push({ type: "text", text: DRIFT_LINE });
      }
      const query = lastUserText(event.messages as ReadonlyArray<{ role?: string; content?: unknown }>);
      if (!query) return;
      // checkpoint 摘要 / 子会话启动语是系统生成的，不当作任务去查记忆
      if (SYSTEM_QUERY.test(query)) return;
      const fullMarker = "## 记忆门控（zhishu-memory 自动注入）";
      // 同一个 system 数组里已注入过就别重复 push（实测 system 每次模型调用会重建）
      if (
        event.system.some(
          (part) =>
            typeof part.text === "string" &&
            (part.text.includes(fullMarker) || part.text.includes(LIGHT_MARK)),
        )
      ) return;

      // 同一句用户消息 = 同一轮。system 每次重建，所以后续调用仍要 push，
      // 但只推轻量提醒 + 规则标题，成本可忽略、规则不丢。
      const prior = lastTurnBySession.get(sessionID);
      if (prior?.query === query) {
        event.system.push({ type: "text", text: renderLight(prior.rules) });
        log("injected_light", { sessionID, query: query.slice(0, 80), rules: prior.rules.length });
        return;
      }

      // 新轮：直接查 gate。L1 索引是 150ms 级，跨重启重复查一次也比
      // 「storage 命中但拿不到规则标题」便宜——旧版正是这样推出空 light 的。
      let data: Record<string, unknown> | null = null;
      try {
        data = await postGate(cfg, query, sessionID);
      } catch (error) {
        // 失败不写 dedupe：本轮后续调用会继续重试，服务端恢复就能补上
        lastTurnBySession.delete(sessionID);
        log("failed", { sessionID, query: query.slice(0, 120), error: String(error) });
        event.system.push({
          type: "text",
          text: "## 记忆门控（本轮失败）\nzhishu-memory /gate 未取到；动手前先调 gate/search，收尾照常 remember。",
        });
        return;
      }

      const titles = ruleTitles(data);
      lastTurnBySession.set(sessionID, { query, rules: titles });

      const block = renderGate(data);
      if (!block) {
        log("empty", { sessionID, query: query.slice(0, 120) });
        return;
      }
      event.system.push({ type: "text", text: block });
      log("injected", { sessionID, query: query.slice(0, 120), chars: block.length });
    });

    await ctx.session.hook("experimental.idle", async ({ sessionID }) => {
      try {
        const messages = await ctx.session.context({ sessionID });
        // 子会话没有回写义务，别给它挂提醒（挂了也没人清）
        if (/are a subagent spawned by another session/i.test(
          JSON.stringify(messages.slice(0, 2)),
        )) {
          return;
        }
        // 2026-11-27 二次修：只扫「本轮的收尾段」——从最后一条 user 消息往后。
        // 之前固定取 last 120，长会话里上一轮的 remember 会一直留在窗口内，
        // 本轮明明没写也判 ok（实测 03:34 那轮 0 次 remember，日志仍报 ok）。
        const list = messages as ReadonlyArray<{ role?: string }>;
        let cut = Math.max(0, list.length - 120);
        for (let i = list.length - 1; i >= 0; i -= 1) {
          if (list[i]?.role === "user") {
            cut = i;
            break;
          }
        }
        const recent = JSON.stringify(list.slice(cut));
        const wrote = /remember\s*\(/.test(recent) || recent.includes("zhishu-memory_remember");
        log(wrote ? "idle_writeback_ok" : "idle_writeback_missing", {
          sessionID: String(sessionID),
          messages: list.length,
          turnMessages: list.length - cut,
        });
        if (!wrote) {
          await ctx.session.instructions.entry.put({
            sessionID,
            key: "zhishu-memory-writeback",
            value: "上一轮结束未见 zhishu-memory remember。本轮若有结论/规则/复盘，先补写并 review(pass)。",
          });
        } else {
          await ctx.session.instructions.entry.remove({ sessionID, key: "zhishu-memory-writeback" });
        }
      } catch (error) {
        log("idle_failed", { sessionID: String(sessionID), error: String(error) });
      }
    });
  },
});
