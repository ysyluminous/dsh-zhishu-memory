/** ctx-panel 自测：假 ctx 起真 HTTP，验证 /compact 的前后读数、错误码与纯函数。 */
import { apply, parseLadder, ladderIndex } from '../ctx-panel/index.js';

let pct = 28, compacted = 0, resolved = 0;
const fakeSession = { id: 's1' };
const fakeAgent = { id: 'a1', session: fakeSession };
const ctx = {
  effect(fn) { const d = fn(); globalThis.__dispose = d; return d; },
  sessions: { get: (id) => (id === 's1' ? fakeSession : undefined) },
  sessionController: {
    resolveAgent: async (id) => {
      resolved += 1;
      if (id === 's1') return { agent: fakeAgent };
      return { error: { message: `session "${id}" not found` } };
    },
  },
  // 面板同源的投影 wire view：projectedTokens 优先，压缩后随 pct 变化。
  sessionProjections: {
    snapshot: (session, keys) => ({
      values: {
        contextPressure: {
          pressureTokens: 1,
          projectedTokens: Math.round((pct / 100) * 1_000_000),
          contextWindow: 1_000_000,
        },
      },
    }),
  },
  tokenMeter: {
    contextPressure: (session) => ({
      pressureTokens: Math.round((pct / 100) * 1_000_000),
      contextWindow: 1_000_000,
    }),
  },
  compaction: {
    compactNow: async (agent) => {
      if (agent !== fakeAgent) throw new Error('wrong agent');
      compacted += 1;
      pct = 12;
      return { ok: true };
    },
  },
};
apply(ctx, { port: 41039, ladder: '40/50/60', logPath: process.env.TEMP + '/ctxp-test.jsonl' });
await new Promise((r) => setTimeout(r, 400));

let ok = 0, fail = 0;
const check = (name, cond, detail) => { if (cond) { ok += 1; console.log('PASS ' + name); } else { fail += 1; console.log('FAIL ' + name + ' :: ' + JSON.stringify(detail)); } };
const call = async (path, init) => {
  const res = await fetch('http://127.0.0.1:41039' + path, init);
  let body = {};
  try { body = await res.json(); } catch { /* 空响应 */ }
  return { status: res.status, body };
};

check('阶梯解析', parseLadder('40/50/60').join('/') === '40/50/60', parseLadder('bad'));
check('档位下标 28% -> 0', ladderIndex(28, [40, 50, 60]) === 0, ladderIndex(28, [40, 50, 60]));
check('档位下标 55% -> 2', ladderIndex(55, [40, 50, 60]) === 2, ladderIndex(55, [40, 50, 60]));

const gone = await call('/ctx');
check('GET /ctx 已下线（只留 POST /compact）', gone.status === 404, gone);

const noSid = await call('/compact', { method: 'POST' });
check('缺 session 返回 400', noSid.status === 400 && noSid.body.ok === false, noSid);

const r = await call('/compact?session=s1', { method: 'POST' });
check('压缩成功且记录前后值', r.status === 200 && r.body.ok === true
  && r.body.beforePct === 28 && r.body.afterPct === 12, r.body);
check('走 sessionController.resolveAgent', resolved === 1, resolved);
check('compactNow 被调用一次', compacted === 1, compacted);

const b = await call('/compact?session=s1', { method: 'POST' });
check('二次压缩前值已变 12%', b.status === 200 && b.body.beforePct === 12 && b.body.afterPct === 12, b.body);
check('compactNow 累计两次', compacted === 2, compacted);

const unknown = await call('/compact?session=nope', { method: 'POST' });
check('解析不到会话返回 503', unknown.status === 503 && unknown.body.ok === false, unknown);

console.log(`\n通过 ${ok} / 失败 ${fail}`);
process.exit(fail ? 1 : 0);
