/**
 * ctx-guard · 上下文预算守卫（v2：每轮带真实用量）
 *
 * 2026-11-22 变更（用户要求）：
 *   - 从「每 N 轮一句自省」升级为「每轮带真实上下文百分比」，因为模型看不到自己的用量，
 *     只能靠人贴截图 → 出现过拿 80% 旧数字说话的事故。
 *   - 百分比来自 Host 服务 ctx.tokenMeter.contextPressure(session)，与界面面板同源。
 *   - 注入受「阶梯 + 变化量」双重约束，避免注入本身吃掉压缩收益：
 *       仅在 |Δ| ≥ deltaPct（默认 3）或跨越阶梯（默认 40/50/60）时注入。
 *   - 阶梯与档位来自 lib/settings.js 的 compaction 段，胶囊/设置页改完下一轮生效。
 *
 * 行格式（固定，便于正则与模型解析）：
 *   ctx 42% | 阈 40/50/60          常规
 *   ctx 51% | 该结构化压缩          跨过 50
 *   ctx 61% | 强制压缩 + 保尾部      跨过 60
 *
 * 兼容：tokenMeter 不可用时退回旧的「每 N 轮自省」模式，不报错、不阻塞。
 */
import { appendFileSync, mkdirSync } from 'node:fs';
import { randomUUID } from 'node:crypto';
import { homedir } from 'node:os';
import { dirname, join } from 'node:path';

import { readSettings } from '../lib/settings.js';

export const name = '@ysysluminous/dsh-ctx-guard';
// 不声明 inject：声明会让守卫在服务未就绪时不加载；改为运行时解析并降级。

const DEFAULTS = {
  enabled: true,
  mode: 'meter', // meter = 每轮用量；smart = 旧版每 N 轮；hard = 每轮旧提示；off
  noteEveryTurns: 8,
  noteMaxChars: 220,
  ladder: [40, 50, 60],
  deltaPct: 3,
  logPath: '',
};

const TURN_NOTE = (turn, every) =>
  `[预算自检] 本会话已 ${turn} 轮（每 ${every} 轮提示一次）：先判断这件事能否 3 个动作内解决；长内容写 mem.doc，回执只带 doc id。`;

const LADDER_LABEL = ['轻整理', '结构化压缩', '强制压缩 + 保尾部'];

function writeLog(path, row) {
  try {
    mkdirSync(dirname(path), { recursive: true });
    appendFileSync(path, `${JSON.stringify(row)}\n`, 'utf8');
  } catch { /* 日志失败不影响主流程 */ }
}

/** 百分比 → 已跨过几档（0..ladder.length）。 */
function ladderIndex(pct, ladder) {
  let idx = 0;
  for (let i = 0; i < ladder.length; i += 1) if (pct >= ladder[i]) idx = i + 1;
  return idx;
}

/** 读数：失败返回 null（调用方退回旧模式）。 */
function readPressure(ctx, agent) {
  try {
    const meter = (ctx && (ctx.tokenMeter || (typeof ctx.get === 'function' ? ctx.get('tokenMeter') : undefined)));
    const session = agent && agent.session;
    if (!meter || typeof meter.contextPressure !== 'function' || !session) return null;
    const p = meter.contextPressure(session);
    const used = Number(p && p.pressureTokens);
    const win = Number(p && p.contextWindow);
    if (!Number.isFinite(used) || !Number.isFinite(win) || win <= 0) return null;
    return { pct: Math.max(0, Math.min(100, Math.round((used / win) * 100))), used, win };
  } catch {
    return null;
  }
}

export function apply(ctx, config) {
  const cfg = { ...DEFAULTS, ...(config || {}) };
  const logPath = cfg.logPath || join(homedir(), '.dsh', 'zhishu-memory', 'ctx-guard.jsonl');
  // 每会话的注入状态：上次注入的百分比与档位
  const lastState = new Map();

  ctx.effect(() => ctx.on('agent/pre-step', async (event, next) => {
    const decision = await next();
    try {
      const live = readSettings({
        noteEveryTurns: cfg.noteEveryTurns,
        noteMaxChars: cfg.noteMaxChars,
        ctxGuardEnabled: cfg.enabled,
        ctxGuardMode: cfg.mode,
        compactionLadder: cfg.ladder,
        ctxDeltaPct: cfg.deltaPct,
      });
      const mode = String(live.ctxGuardMode || 'smart');
      if (!live.ctxGuardEnabled || mode === 'off') return decision;
      if (decision?.kind !== 'enter') return decision;

      const { agent, step, turn } = event || {};
      if (step !== 1) return decision;
      const currentTurn = Number(turn) || 0;
      const sessionKey = agent?.session?.id ?? agent?.id ?? 'unknown';

      // ---- meter 模式：每轮带真实百分比 ----
      if (mode === 'meter' || mode === 'hard' || mode === 'smart') {
        const pressure = readPressure(ctx, agent);
        if (pressure) {
          const ladderRaw = live.compactionLadder;
          const parsed = Array.isArray(ladderRaw)
            ? ladderRaw.map(Number)
            : String(ladderRaw || '40/50/60').split(/[/,，\s]+/).filter(Boolean).map(Number);
          const ladder = parsed.length === 3 && parsed.every((n) => Number.isFinite(n))
            ? parsed
            : cfg.ladder;
          const delta = Math.max(1, Number(live.ctxDeltaPct) || cfg.deltaPct);
          const idx = ladderIndex(pressure.pct, ladder);
          const prev = lastState.get(sessionKey) || { pct: -999, idx: 0 };

          const crossed = idx !== prev.idx;
          const moved = Math.abs(pressure.pct - prev.pct) >= delta;
          // smart 模式额外要求轮次到点；meter/hard 每轮都评估，但同样受 Δ/阶梯约束
          const due = mode === 'smart'
            ? currentTurn % Math.max(1, Number(live.noteEveryTurns) || 8) === 0
            : true;

          if (!crossed && !(moved && due)) {
            return decision; // 用量没显著变化，不重复注入
          }

          const text = crossed && idx > 0
            ? `ctx ${pressure.pct}% | ${LADDER_LABEL[idx - 1]}`
            : `ctx ${pressure.pct}% | 阈 ${ladder.join('/')}`;

          if (typeof agent?.inject === 'function') {
            agent.inject({
              id: `ctx-guard-${randomUUID()}`,
              role: 'user',
              content: [{ type: 'text', text }],
              source: { kind: 'ctx-guard' },
            });
          }
          lastState.set(sessionKey, { pct: pressure.pct, idx });
          writeLog(logPath, {
            t: new Date().toISOString(),
            agent: agent?.id ?? null,
            session: sessionKey,
            turn: currentTurn,
            step,
            pct: pressure.pct,
            used: pressure.used,
            window: pressure.win,
            ladderIdx: idx,
            crossed,
            chars: text.length,
            mode: 'meter',
          });
          return decision;
        }
      }

      // ---- 退回旧模式（tokenMeter 不可用时） ----
      const every = Math.max(1, Number(live.noteEveryTurns) || 8);
      const maxChars = Math.max(60, Number(live.noteMaxChars) || 220);
      if (mode !== 'hard' && currentTurn % every !== 0) return decision;
      let text = TURN_NOTE(currentTurn, every);
      if (text.length > maxChars) text = `${text.slice(0, maxChars - 1)}…`;
      if (typeof agent?.inject === 'function') {
        agent.inject({
          id: `ctx-guard-${randomUUID()}`,
          role: 'user',
          content: [{ type: 'text', text }],
          source: { kind: 'ctx-guard' },
        });
      }
      writeLog(logPath, {
        t: new Date().toISOString(), agent: agent?.id ?? null, session: sessionKey,
        turn: currentTurn, step, chars: text.length, mode: `${mode}(fallback)`, every,
      });
    } catch (error) {
      writeLog(logPath, { t: new Date().toISOString(), error: String(error?.message || error) });
    }
    return decision;
  }, { prepend: true }), 'ctx-guard: pre-step budget note');
}

export { ladderIndex, readPressure };
