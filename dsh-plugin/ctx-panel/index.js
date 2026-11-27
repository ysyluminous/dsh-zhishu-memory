/**
 * ctx-panel · Host 侧（上下文面板的手动压缩动作）
 *
 * 面板数字已经改走客户端本地的 `contextPressure` 投影（与内置 usage 计量同源），
 * 不再通过本机 HTTP 读 Host 状态。这个控制口只保留一个动作接口：
 *
 *   POST /compact?session=<sessionId>
 *     调 ctx.compaction.compactNow，返回压缩前后用量与耗时。
 *
 * 数据源（cordis_inspect 已核实）：
 *   ctx.sessions.get(sessionId)                      -> Session
 *   ctx.sessionController.resolveAgent(sessionId)    -> { agent } | { error }
 *   ctx.tokenMeter.contextPressure(session)          -> { pressureTokens, contextWindow }
 *   ctx.compaction.compactNow(agent, signal)         -> CompactionResult | null
 *
 * 为什么不用 ctx.agents.get：宿主插件是 app 级 Context，agents 注册在会话级
 * Context 上，直接 get/list 拿不到活跃会话；sessionController.resolveAgent
 * 是 Host 官方用来跨 Context 解析（必要时恢复）Agent 的入口。
 *
 * 降级：没有 sessionId -> 400；解析不到会话/Agent -> 503；
 *       compaction 缺失 -> 503（2026-11-25 从 409 改成 503：挂载方要能把
 *       「这个动作现在不可用」和「服务拒绝」分开，前端也按 5xx 显示红点）。
 *
 * ---- 2026-11-25 端口合并（用户批「做吧」）----
 * 一个插件只占一个端口：41034 不再默认监听，压缩动作并进 mem-float 的 41033，
 * 外层路径是 `/ctx/compact`（mem-float 把 `/ctx/` 前缀剥掉后交给本文件的
 * `createCompactHandler`），query 原样带上。
 * 为什么这么做：两个插件各开一个口纯属浪费；更要紧的是 41034 不通时，从外面
 * 根本分不清是 ctx-panel 没加载还是记忆服务挂了——现在只有 41033 一个入口。
 * 回滚（恢复 41034 独立监听）：设环境变量 MEM_CTX_PANEL_PORT=41034，或在 loader
 * config 里写 `standalonePort: 41034`，然后重载 DSH；代码其它部分不用动。
 */
import { createServer } from 'node:http';
import { appendFileSync, mkdirSync } from 'node:fs';
import { homedir } from 'node:os';
import { dirname, join } from 'node:path';

export const name = '@ysysluminous/dsh-ctx-panel';
// 不声明 inject：声明会让入口在服务未就绪时不加载（实测 41034 直接没起）。
// 改为运行时解析，拿不到就降级——保证控制口一定在，客户端至少能看到原因。

const DEFAULTS = {
  host: process.env.MEM_CTX_PANEL_HOST || '0.0.0.0',
  // 41034 只作为「回滚口」存在：默认不监听，见 apply()。
  port: 41034,
  // 显式给端口才单独监听（0 = 不监听，走 mem-float 的 41033 /ctx/*）。
  standalonePort: 0,
  ladder: '40/50/60',
  logPath: '',
};

function parseLadder(raw) {
  const arr = String(raw || '40/50/60').split(/[/,，\s]+/).filter(Boolean).map(Number);
  return arr.length === 3 && arr.every(Number.isFinite) ? arr : [40, 50, 60];
}

function ladderIndex(pct, ladder) {
  let idx = 0;
  for (let i = 0; i < ladder.length; i += 1) if (pct >= ladder[i]) idx = i + 1;
  return idx;
}

/**
 * 建一个只处理 `POST /compact` 的请求处理器。
 *
 * 抽成导出函数就是为了被别的插件挂载：mem-float 在自己的 41033 上把 `/ctx/*`
 * 的请求转进来，并且**用 mem-float 自己的 app 级 ctx** 调这个工厂（两个插件
 * 都是 app 级 Context，服务解析口径一致）。所以这里不 import 任何宿主单例，
 * 全都从传入的 ctx 现取。
 *
 * 返回的处理器**永不抛**：所有失败都变成 JSON + 状态码（挂载方的 41033 不能
 * 因为压缩失败而整个挂掉）。挂载方需要先剥掉自己的路径前缀（`/ctx/compact`
 * -> `/compact`），query 原样保留——handler 自己解析 `?session=`。
 * @param {import('@deepseek-ai/cordis').Context} ctx - app 级 Context。
 * @param {{config?: Record<string, unknown>}} [options] - ladder / logPath 覆盖。
 * @returns {(req: import('node:http').IncomingMessage, res: import('node:http').ServerResponse) => Promise<void>} 请求处理器。
 */
export function createCompactHandler(ctx, options = {}) {
  /** 运行时取服务：ctx[name] 优先，其次 ctx.get(name)（Cordis 两种都见过）。 */
  const resolve = (name) => {
    try {
      if (ctx && ctx[name]) return ctx[name];
      if (ctx && typeof ctx.get === 'function') return ctx.get(name) || undefined;
    } catch { /* 取不到就降级 */ }
    return undefined;
  };
  const cfg = { ...DEFAULTS, ...(options.config || {}) };
  const ladder = parseLadder(cfg.ladder);
  const logPath = cfg.logPath || join(homedir(), '.dsh', 'zhishu-memory', 'ctx-panel.jsonl');

  const log = (row) => {
    try {
      mkdirSync(dirname(logPath), { recursive: true });
      appendFileSync(logPath, `${JSON.stringify(row)}\n`, 'utf8');
    } catch { /* 日志失败不影响主流程 */ }
  };

  /** 精确按 sessionId 取会话；绝不回退到别的会话，避免压错对象。 */
  const sessionOf = (sessionId) => {
    if (!sessionId) return null;
    try {
      const sessions = resolve('sessions');
      if (sessions && typeof sessions.get === 'function') {
        const found = sessions.get(sessionId);
        if (found) return found;
      }
      const agents = resolve('agents');
      if (agents && typeof agents.get === 'function') {
        const agent = agents.get(sessionId);
        if (agent?.session) return agent.session;
      }
    } catch { /* 取不到按无会话处理 */ }
    return null;
  };

  /** 优先走 sessionController（跨 Context 正确），其次现场 agents.get。 */
  const agentOf = async (sessionId) => {
    const controller = resolve('sessionController');
    if (controller && typeof controller.resolveAgent === 'function') {
      const result = await controller.resolveAgent(sessionId);
      if (result?.agent) return result.agent;
      if (result?.error) {
        const message = result.error.message || String(result.error);
        throw new Error(message);
      }
    }
    const agents = resolve('agents');
    const live = agents && typeof agents.get === 'function' ? agents.get(sessionId) : null;
    if (live) return live;
    throw new Error('没有活跃会话');
  };

  /** 根上下文没有时，退到 Agent 自己的 Context（服务可能挂在 preset 作用域）。 */
  const scoped = (agent, scopedName) => {
    try {
      if (agent?.ctx && typeof agent.ctx.get === 'function') return agent.ctx.get(scopedName) || undefined;
    } catch { /* 取不到就降级 */ }
    return undefined;
  };

  const pressureOf = (session, agent) => {
    if (!session) return null;
    const shape = (used, win) => {
      if (!Number.isFinite(used) || !Number.isFinite(win) || win <= 0) return null;
      return { used, window: win, pct: Math.max(0, Math.min(100, Math.round((used / win) * 100))) };
    };
    // 优先读面板同源的 contextPressure 投影 wire view（含 projectedTokens，
    // 压缩后会立刻反映 surface 缩减）；失败再退到 tokenMeter 的原始字段。
    try {
      const projections = resolve('sessionProjections') || scoped(agent, 'sessionProjections');
      if (projections && typeof projections.snapshot === 'function') {
        const snap = projections.snapshot(session, ['contextPressure']);
        const p = snap?.values?.contextPressure;
        const out = shape(Number(p?.projectedTokens ?? p?.pressureTokens), Number(p?.contextWindow));
        if (out) return out;
      }
    } catch { /* 投影不可读就走下面的原始计量 */ }
    try {
      const meter = resolve('tokenMeter') || scoped(agent, 'tokenMeter');
      if (!meter || typeof meter.contextPressure !== 'function') return null;
      const p = meter.contextPressure(session);
      return shape(Number(p?.pressureTokens), Number(p?.contextWindow));
    } catch {
      return null;
    }
  };

  const compact = async (sessionId) => {
    if (!sessionId) return { ok: false, code: 400, error: '缺少 session 参数' };
    const startedAt = Date.now();
    let agent;
    try {
      agent = await agentOf(sessionId);
    } catch (error) {
      return { ok: false, code: 503, error: `解析不到会话/Agent：${String(error?.message || error)}` };
    }
    const compaction = resolve('compaction') || scoped(agent, 'compaction');
    if (!compaction || typeof compaction.compactNow !== 'function') {
      return {
        ok: false,
        code: 503,
        error: 'compaction 服务未启用（ctx.compaction 不存在，压缩动作现在不可用）',
        errorKind: 'unavailable',
      };
    }
    const before = pressureOf(agent.session || sessionOf(sessionId), agent);
    try {
      const result = await compaction.compactNow(agent, AbortSignal.timeout(120000));
      const after = pressureOf(agent.session || sessionOf(sessionId), agent);
      const row = {
        t: new Date().toISOString(),
        session: agent?.session?.id ?? sessionId,
        beforePct: before?.pct ?? null,
        afterPct: after?.pct ?? null,
        ms: Date.now() - startedAt,
        summarized: Boolean(result),
      };
      log(row);
      return { ok: true, ...row };
    } catch (error) {
      const row = {
        t: new Date().toISOString(), session: sessionId,
        error: String(error?.message || error), ms: Date.now() - startedAt,
      };
      log(row);
      return { ok: false, code: 500, error: `压缩失败：${row.error}` };
    }
  };

  const send = (res, code, payload) => {
    res.writeHead(code, {
      'Content-Type': 'application/json; charset=utf-8',
      'Access-Control-Allow-Origin': '*',
      'Access-Control-Allow-Methods': 'POST,OPTIONS',
      'Access-Control-Allow-Headers': 'content-type',
      'Cache-Control': 'no-store',
    });
    res.end(JSON.stringify(payload ?? {}));
  };

  return async (req, res) => {
    try {
      if (req.method === 'OPTIONS') {
        res.writeHead(204, {
          'Access-Control-Allow-Origin': '*',
          'Access-Control-Allow-Methods': 'POST,OPTIONS',
          'Access-Control-Allow-Headers': 'content-type',
        });
        return res.end();
      }
      // base 固定写死：挂载方可能把本 handler 用在别的主机名/端口上，
      // 只解析 pathname 与 query，不依赖监听口。
      const url = new URL(req.url || '/', 'http://127.0.0.1');
      const sid = url.searchParams.get('session') || undefined;
      if (req.method === 'POST' && url.pathname === '/compact') {
        const out = await compact(sid);
        return send(res, out.ok ? 200 : out.code || 500, out);
      }
      return send(res, 404, { ok: false, error: 'not found' });
    } catch (error) {
      try {
        return send(res, 500, { ok: false, error: String(error?.message || error) });
      } catch {
        return undefined; // 连接已断，没得回
      }
    }
  };
}

export function apply(ctx, config) {
  const cfg = { ...DEFAULTS, ...(config || {}) };
  const handler = createCompactHandler(ctx, { config: cfg });

  // 默认不再自己监听 41034：/compact 已经由 mem-float 的 41033 在 /ctx/* 上
  // 转进来（一个插件一个端口）。只有显式给了端口才照旧单独开——那是回滚路径。
  const standalonePort = Number(process.env.MEM_CTX_PANEL_PORT || cfg.standalonePort || 0) || 0;
  if (standalonePort <= 0) {
    console.log('[ctx-panel] 不再单独监听 41034：POST /compact 已并入 mem-float 41033 的 /ctx/compact。回滚：设 MEM_CTX_PANEL_PORT=41034 后重载 DSH');
    return;
  }

  const host = cfg.host;
  const server = createServer(handler);

  server.on('error', (error) => {
    console.error(`[ctx-panel] ${host}:${standalonePort} 监听失败：${error?.message}`);
  });
  server.listen(standalonePort, host, () => {
    console.log(`[ctx-panel] 独立压缩口就绪 http://${host}:${standalonePort}（回滚模式，阈 ${parseLadder(cfg.ladder).join('/')}）`);
  });

  ctx.effect(() => () => {
    try { server.close(); } catch { /* 已关闭 */ }
  }, 'ctx-panel: control server');
}

export { parseLadder, ladderIndex };
