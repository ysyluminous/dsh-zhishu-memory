// Skill 库面板接口（2026-12-01 用户拍板新建）：单独一个请求模块，不动 api.js / apiAgents.js。
// 与 apiAgents 保持同一套 getJSON/postJSON 行为，出错时带上后端给的 loginHint。
import { useEffect, useState } from 'react';

const BASE = '/console/api/skills';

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

const qs = (obj) => {
  const p = new URLSearchParams();
  Object.entries(obj || {}).forEach(([k, v]) => {
    if (v !== undefined && v !== null && String(v) !== '') p.set(k, String(v));
  });
  const s = p.toString();
  return s ? `?${s}` : '';
};

export const apiSkills = {
  list: (params) => getJSON(`${BASE}${qs(params)}`),
  detail: (id) => getJSON(`${BASE}/detail${qs({ id })}`),
  stats: (days = 30) => getJSON(`${BASE}/stats${qs({ days })}`),
  hits: (params) => getJSON(`${BASE}/hits${qs(params)}`),
  save: (payload) => postJSON(`${BASE}/save`, payload),
  remove: (payload) => postJSON(`${BASE}/delete`, payload),
  toggle: (payload) => postJSON(`${BASE}/toggle`, payload),
  import: (payload) => postJSON(`${BASE}/import`, payload),
};

// 与 apiAgents.useAsync 同一实现（reload 会真的重新发请求），这里再放一份是为了
// 不让 SkillLibrary 依赖 apiAgents（那个模块将来可能被拆走）。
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
