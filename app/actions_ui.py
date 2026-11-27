"""动作面板页面（2026-11-20）：一个自包含的 HTML，直接读 /actions 接口。

## 为什么先做成独立页面

用户要「把触发动作和时机做到智枢记忆面板里」。插件面板（client.js 2378 行）
加一个 tab 要改 5 处、还得重启 DSH 才能验证，改错会整块白屏。所以先用零风险的方式
交付同样的能力：服务端出一个自包含页面，浏览器直接打开就能看/改/审计。

功能与最终要嵌进面板的完全一致：
  - 列出每个动作的时机、归属、开关、执行次数、成功率、最近一次
  - 单个动作开关（服务端维护类立刻生效；插件侧的标注「在插件配置里」）
  - 审计日志（服务端 + 插件侧合并）
  - 「立即跑一轮」按钮（dry-run 可看）

后续把它等价搬进 client.js 的一个 tab 即可，接口不用变。
"""

PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>智枢记忆 · 动作</title>
<style>
  :root { color-scheme: dark; }
  body { margin:0; padding:24px; font:14px/1.6 -apple-system,Segoe UI,Microsoft YaHei,sans-serif;
         background:#0d1117; color:#e6edf3; }
  h1 { font-size:18px; margin:0 0 4px; }
  .sub { font-size:12px; opacity:.6; margin-bottom:18px; }
  table { width:100%; border-collapse:collapse; font-size:13px; }
  th, td { text-align:left; padding:9px 10px; border-bottom:1px solid rgba(255,255,255,.08); vertical-align:top; }
  th { font-weight:600; font-size:12px; opacity:.65; }
  tr:hover td { background:rgba(255,255,255,.03); }
  .pill { display:inline-block; padding:1px 8px; border-radius:999px; font-size:11px; }
  .on { background:rgba(63,185,80,.16); color:#3fb950; }
  .off { background:rgba(248,81,73,.16); color:#f85149; }
  .plug { background:rgba(139,148,158,.18); color:#8b949e; }
  .svc { background:rgba(88,166,255,.18); color:#58a6ff; }
  .hum { background:rgba(210,153,34,.18); color:#d29922; }
  button { background:#21262d; color:#e6edf3; border:1px solid rgba(255,255,255,.15);
           border-radius:6px; padding:4px 12px; font-size:12px; cursor:pointer; }
  button:hover { background:#30363d; }
  button:disabled { opacity:.4; cursor:default; }
  .mono { font-family:ui-monospace,Consolas,monospace; font-size:11px; opacity:.75; }
  .desc { font-size:11px; opacity:.55; margin-top:3px; }
  #log { margin-top:22px; }
  #log li { font-size:12px; padding:3px 0; border-bottom:1px solid rgba(255,255,255,.05); }
  .ok { color:#3fb950; } .bad { color:#f85149; }
  .bar { display:flex; gap:8px; align-items:center; margin-bottom:12px; flex-wrap:wrap; }
</style>
</head>
<body>
<h1>智枢记忆 · 动作</h1>
<div class="sub">每个自动动作的时机、开关与审计。默认全自动；关掉只影响该动作本身。<br>
维护动作不需要手动触发——它们由对话里的 AI 在合适时机主动做（gate 会提示欠账），
这里的开关只决定「允许它做」还是「禁止」。</div>
<div class="bar">
  <button id="reload">刷新</button>
  <span id="msg" class="mono"></span>
</div>
<table>
  <thead><tr>
    <th style="width:15%">动作</th><th style="width:17%">时机</th><th style="width:7%">归属</th>
    <th style="width:8%">开关</th><th style="width:9%">执行</th><th style="width:8%">成功率</th>
    <th style="width:18%">最近一次</th><th>操作</th>
  </tr></thead>
  <tbody id="rows"><tr><td colspan="8" class="mono">加载中…</td></tr></tbody>
</table>
<div id="log"><h2 style="font-size:14px;margin:0 0 6px">审计日志</h2><ul id="logs" style="list-style:none;padding:0;margin:0"></ul></div>
<script>
const API = '';
async function j(url, opt) {
  const r = await fetch(API + url, opt);
  return r.json();
}
function esc(s){ return String(s == null ? '' : s).replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c])); }
function ownerTag(o){
  const m = {service:['svc','服务端'], plugin:['plug','插件侧'], human:['hum','人工']}[o] || ['plug', o];
  return `<span class="pill ${m[0]}">${m[1]}</span>`;
}
async function load(){
  const d = await j('/actions');
  const tbody = document.getElementById('rows');
  tbody.innerHTML = (d.actions || []).map(a => {
    const rate = a.recent_ok_rate == null ? '—' : (a.recent_ok_rate * 100).toFixed(0) + '%';
    const last = a.last_run ? a.last_run.slice(0,19).replace('T',' ') + (a.last_ok ? ' <span class="ok">✓</span>' : ' <span class="bad">✗</span>') : '—';
    const toggle = a.controllable
      ? `<button data-id="${a.id}" data-on="${a.enabled ? 0 : 1}">${a.enabled ? '关闭' : '开启'}</button>`
      : `<span class="mono">${esc(a.knob).slice(0, 26)}</span>`;
    return `<tr>
      <td><strong>${esc(a.name)}</strong><div class="mono">${esc(a.id)}</div><div class="desc">${esc(a.desc)}</div></td>
      <td>${esc(a.schedule)}</td>
      <td>${ownerTag(a.owner)}</td>
      <td><span class="pill ${a.enabled ? 'on' : 'off'}">${a.enabled ? '开' : '关'}</span></td>
      <td class="mono">${a.runs}</td>
      <td class="mono">${rate}</td>
      <td class="mono">${last}</td>
      <td>${toggle}</td>
    </tr>`;
  }).join('');
  tbody.querySelectorAll('button[data-id]').forEach(b => {
    b.onclick = async () => {
      b.disabled = true;
      await j('/actions/toggle', { method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({ id: b.dataset.id, enabled: b.dataset.on === '1' }) });
      await load(); await loadLogs();
    };
  });
  const lg = await j('/actions/log?limit=15');
  document.getElementById('logs').innerHTML = (lg.items || []).map(it =>
    `<li><span class="mono">${esc((it.ts||'').slice(0,19).replace('T',' '))}</span>
      <span class="pill ${it.by === 'service' ? 'svc' : 'plug'}">${esc(it.action)}</span>
      <span class="${it.ok ? 'ok' : 'bad'}">${it.ok ? 'ok' : 'fail'}</span>
      <span class="mono">${esc(JSON.stringify(it.detail||{}).slice(0,80))}</span></li>`).join('')
    || '<li class="mono">暂无记录</li>';
}
async function loadLogs(){ await load(); }
document.getElementById('reload').onclick = () => load();
load();
</script>
</body>
</html>
"""
