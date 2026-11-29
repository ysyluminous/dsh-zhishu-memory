/** ctx-guard 阶梯注入自测：断言「Δ≥3% 或跨阶梯才注入」，并打印实际注入行。
 * 用法：node dsh-plugin/tools/test-ctx-guard.mjs
 */
import { apply } from '../ctx-guard/index.js';

let pressure = 28;
const win = 1_000_000;
const injected = [];
const ctx = {
  on(_name, fn) { globalThis.__handler = fn; return () => {}; },
  effect(fn) { fn(); return () => {}; },
  tokenMeter: { contextPressure: () => ({ pressureTokens: Math.round((pressure / 100) * win), contextWindow: win }) },
};
apply(ctx, { logPath: process.env.TEMP + '/ctxg-test.jsonl' });
const agent = { id: 'a1', session: { id: 's1' }, inject: (m) => injected.push(m.content[0].text) };

const cases = [
  { pct: 28, expect: 'ctx 28% | 阈 40/50/60' },
  { pct: 30, expect: null },                     // Δ2，不注入
  { pct: 41, expect: 'ctx 41% | 轻整理' },        // 跨 40
  { pct: 44, expect: 'ctx 44% | 阈 40/50/60' },  // Δ3
  { pct: 50, expect: 'ctx 50% | 结构化压缩' },    // 跨 50
  { pct: 52, expect: null },                     // Δ2
  { pct: 61, expect: 'ctx 61% | 强制压缩 + 保尾部' }, // 跨 60
];

let failed = 0;
for (let i = 0; i < cases.length; i += 1) {
  pressure = cases[i].pct;
  const before = injected.length;
  await globalThis.__handler({ agent, step: 1, turn: i + 1 }, async () => ({ kind: 'enter' }));
  const added = injected.length > before ? injected.at(-1) : null;
  const ok = added === cases[i].expect;
  if (!ok) failed += 1;
  console.log(`${ok ? 'PASS' : 'FAIL'} ${String(cases[i].pct).padStart(3)}% -> ${added ?? '(未注入)'}`);
}
console.log(`\n注入 ${injected.length} 次 / 采样 ${cases.length} 次，失败 ${failed}`);
process.exit(failed ? 1 : 0);