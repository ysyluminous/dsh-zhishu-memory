// 扫码配对协议的前端唯一实现，与 Flutter 端 `MemPairCodec`（lib/features/mem/core/
// mem_pair_payload.dart）同口径：协议 `zhishu://mem/add?v=1&url=<enc>&key=<enc>&name=<可选>`。
//
// 为什么和 Dart 各写一份而不共享：两端技术栈不同，且协议本身只有「拼 query」+
// 「解 query」两件事，重复的代价远低于引入跨语言代码生成的成本。改动协议必须两边同步。

export const PAIR_PROTOCOL = 'zhishu://mem/add';

const STORAGE_KEY = 'mem.panel.baseUrl';

/** 去空白 + 去尾斜杠（`/console/api/...` 是相对路径，带尾斜杠会拼成 `//console`）。 */
export function normalizeBaseUrl(raw) {
  const text = (raw ?? '').trim();
  if (!text) return '';
  return text.replace(/\/+$/, '');
}

/**
 * 与 Flutter `MemConnection.validateBaseUrl` 同规则：
 * 非空、http/https、有 host、不以 `/` 结尾。返回 null 表示通过。
 */
export function validateBaseUrl(raw) {
  const text = (raw ?? '').trim();
  if (!text) return '请填写服务地址';
  let url;
  try {
    url = new URL(text);
  } catch {
    return '地址需形如 http://192.168.31.11:41012';
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') {
    return '只支持 http:// 或 https://';
  }
  if (!url.hostname) return '地址需形如 http://192.168.31.11:41012';
  if (text.endsWith('/')) return '地址不要以 / 结尾';
  return null;
}

/** 与 Flutter `MemConnection.validateApiKey` 同规则。 */
export function validateApiKey(raw) {
  const text = (raw ?? '').trim();
  if (!text) return '请填写 API Key';
  if (text.length < 8) return 'API Key 看起来不完整';
  return null;
}

/** 掩码展示：只露后 4 位，绝不整串回显。 */
export function maskKey(raw) {
  const key = (raw ?? '').trim();
  if (!key) return '未配置';
  if (key.length <= 4) return '••••';
  return `••••••${key.slice(-4)}`;
}

/**
 * 编码配对串。 encodeURIComponent 不会产出 `+`，Dart 侧 queryParameters 也按
 * 百分号解码，两边对同一串的还原结果一致。
 */
export function buildPairUrl({ baseUrl, apiKey, name }) {
  const query = [
    'v=1',
    `url=${encodeURIComponent(normalizeBaseUrl(baseUrl))}`,
    `key=${encodeURIComponent((apiKey ?? '').trim())}`,
  ];
  const trimmedName = (name ?? '').trim();
  if (trimmedName) query.push(`name=${encodeURIComponent(trimmedName)}`);
  return `${PAIR_PROTOCOL}?${query.join('&')}`;
}

/**
 * 服务地址的三级取值：面板上手动记过一次 > 构建期 VITE_PANEL_PUBLIC_BASE_URL >
 * 当前站点 origin（面板与 /console/api 同源反代，手机访问面板的地址即服务地址）。
 */
export function resolveBaseUrl(locationOrigin) {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved && saved.trim()) return saved.trim();
  } catch {
    // 隐私模式等场景下 localStorage 可能不可用：静默退到下一级。
  }
  const fromEnv = import.meta.env?.VITE_PANEL_PUBLIC_BASE_URL?.trim();
  if (fromEnv) return fromEnv;
  return locationOrigin || '';
}

export function saveBaseUrl(raw) {
  try {
    window.localStorage.setItem(STORAGE_KEY, normalizeBaseUrl(raw));
  } catch {
    // 存不下就只用本次会话的值，不报错打扰用户。
  }
}

export function clearSavedBaseUrl() {
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* 同上 */
  }
}

export const BASE_URL_STORAGE_KEY = STORAGE_KEY;
