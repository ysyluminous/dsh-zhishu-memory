// 智能体规则覆盖（2026-11-30 拍板 B 方案）：单独一个请求模块，不动 api.js。
import { useEffect, useState } from 'react';

async function getJSON(url, init) {
  const r = await fetch(url, { headers: { Accept: 'application/json' }, credentials: 'include', ...init });
  let body = null;
  try { body = await r.json(); } catch { /* 交给下面按 HTTP 状态处理 */ }
  if (!r.ok || (body && body.ok === false)) {
    const err = new Error(body?.error || `HTTP ${r.status}`);
    err.status = r.status;
    err.loginHint = body?.login || body?.hint || '';
    throw err;
  }
  return body;
}

async function postJSON(url, payload) {
  return getJSON(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    credentials: 'include',
    body: JSON.stringify(payload ?? {}),
  });
}

export const apiAgents = {
  coverage: () => getJSON('/console/api/compat/coverage'),
  sync: (ids) => postJSON('/console/api/compat/coverage/sync', ids ? { ids } : {}),
  check: () => postJSON('/console/api/compat/coverage/check', {}),
  watch: () => getJSON('/console/api/compat/coverage/watch'),
  watchSet: (payload) => postJSON('/console/api/compat/coverage/watch', payload),
  rules: () => getJSON('/console/api/compat/rules'),
  ruleCreate: (payload) => postJSON('/console/api/compat/rules', payload),
  ruleUpdate: (payload) => postJSON('/console/api/compat/rules/update', payload),
  ruleDelete: (payload) => postJSON('/console/api/compat/rules/delete', payload),
};

// 带 tick 的加载：reload() 会真的重新发请求（api.js 的 useLoad 只在依赖变化时重跑）。
export function useAsync(loader, deps = []) {
  const [tick, setTick] = useState(0);
  const [state, setState] = useState({ loading: true, data: null, error: null });
  useEffect(() => {
    let on = true;
    setState((s) => ({ ...s, loading: true }));
    loader().then(
      (data) => on && setState({ loading: false, data, error: null }),
      (error) => on && setState({ loading: false, data: null, error }),
    );
    return () => { on = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { ...state, reload: () => setTick((t) => t + 1) };
}
