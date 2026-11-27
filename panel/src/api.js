import { useEffect, useState } from 'react';

// 所有请求只在这里：页面组件不写裸 fetch，换接口只改这一处。
async function getJSON(url, init) {
  const r = await fetch(url, { headers: { Accept: 'application/json' }, ...init });
  let body = null;
  try { body = await r.json(); } catch { /* 非 JSON 交给下面按 HTTP 状态处理 */ }
  if (!r.ok || (body && body.ok === false)) {
    throw new Error(body?.error || `HTTP ${r.status}`);
  }
  return body;
}

async function postJSON(url, payload) {
  return getJSON(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(payload ?? {}),
  });
}

const qs = (obj) => {
  const p = new URLSearchParams();
  Object.entries(obj || {}).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') p.set(k, String(v));
  });
  const s = p.toString();
  return s ? `?${s}` : '';
};

export const api = {
  overview: () => getJSON('/console/api/overview'),
  convs: ({ q = '', limit = 20, offset = 0 } = {}) =>
    getJSON(`/console/api/convs${qs({ q, limit, offset })}`),
  conv: (id) => getJSON(`/console/api/conv${qs({ id })}`),
  docs: ({ q = '', kind = '', limit = 20, offset = 0 } = {}) =>
    getJSON(`/console/api/docs${qs({ q, kind, limit, offset })}`),
  doc: (path) => getJSON(`/console/api/doc${qs({ path })}`),
  quiz: ({ limit = 200, offset = 0 } = {}) => getJSON(`/console/api/quiz${qs({ limit, offset })}`),
  gate: ({ q = '', source = '', limit = 20, offset = 0 } = {}) =>
    getJSON(`/console/api/gate${qs({ q, source, limit, offset })}`),
  ctx: ({ limit = 20, offset = 0, conversation_id = '' } = {}) =>
    getJSON(`/console/api/ctx${qs({ limit, offset, conversation_id })}`),
  ctxDetail: (id) => getJSON(`/console/api/ctx/detail${qs({ id })}`),
  mcp: () => getJSON('/console/api/mcp'),
  compat: () => getJSON('/console/api/compat'),
  compatPreview: (id) => getJSON(`/console/api/compat/preview${qs({ id })}`),
  compatApply: (id) => postJSON('/console/api/compat/apply', { id }),
  compatPrompt: () => getJSON('/console/api/compat/prompt'),
  compatSavePrompt: (text) => postJSON('/console/api/compat/prompt', { text }),
};

// 加载 / 错误 / 重试三态一处管好，避免每个页面重复写 useEffect。
export function useLoad(loader, deps = []) {
  const [tick, setTick] = useState(0);
  const [state, setState] = useState({ data: null, loading: true, error: null });
  useEffect(() => {
    let alive = true;
    setState({ data: null, loading: true, error: null });
    Promise.resolve()
      .then(loader)
      .then(
        (data) => alive && setState({ data, loading: false, error: null }),
        (error) => alive && setState({ data: null, loading: false, error }),
      );
    return () => { alive = false; };
  }, [...deps, tick]);
  return { ...state, reload: () => setTick((t) => t + 1) };
}
