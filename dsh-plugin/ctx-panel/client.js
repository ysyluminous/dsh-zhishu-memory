window.__ModuleLoader__.load({
  id: '@ysysluminous/dsh-ctx-panel',
  factory(require) {
    const React = require('react');
    const h = React.createElement;
    const { useCallback, useEffect, useState } = React;

    // 41034 已并入 mem-float 的 41033（一个插件只占一个端口）：压缩动作现在的地址是
    // `${41033}/ctx/compact`。41034 只留作**回退**——旧构建，或回滚期间 ctx-panel
    // 又单独监听时才会用到，所以老地址一次都不试就说「离线」是不行的。
    const LOOPBACK = !/^https?:$/.test(location.protocol || '') || ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
    // 公网/反代访问走同源前缀（与主面板 client.js 的 PATH_MAP 保持一致）。
    const PATHS = { 41033: '/zhishu-mem', 41034: '/zhishu-ctx' };
    const svcUrl = (port, path = '') => (LOOPBACK
      ? `http://127.0.0.1:${port}${path}`
      : `${location.origin}${PATHS[port] || ''}${path}`);
    const ENDPOINT = svcUrl(41033, '/ctx');
    const LEGACY_ENDPOINT = svcUrl(41034);

    /**
     * Call the control surface: new port first, old 41034 when the new one 404s
     * or the network fails. Keeps the panel usable on old builds / during a rollback.
     * @param {string} path - Path after the endpoint prefix.
     * @param {Record<string, unknown>} [init] - fetch options.
     * @returns {Promise<Response>} The response to read.
     */
    const call = async (path, init) => {
      try {
        const res = await fetch(`${ENDPOINT}${path}`, init);
        if (res.status !== 404) return res;
      } catch { /* 新口网络错误 → 试老口 */ }
      return fetch(`${LEGACY_ENDPOINT}${path}`, init);
    };

    const S = {
      bar: {
        display: 'flex', alignItems: 'center', gap: 10, height: 28, padding: '0 12px',
        fontSize: 12, color: 'var(--dsw-alias-text-secondary, #8b949e)',
        borderTop: '1px solid var(--dsw-alias-border-default, rgba(255,255,255,.08))',
      },
      track: {
        position: 'relative', width: 120, height: 6, borderRadius: 999, overflow: 'hidden',
        background: 'var(--dsw-alias-border-default, rgba(255,255,255,.14))', flex: '0 0 auto',
      },
      button: (primary, disabled) => ({
        appearance: 'none', fontSize: 12, lineHeight: '18px', padding: '2px 10px', borderRadius: 6,
        cursor: disabled ? 'not-allowed' : 'pointer', opacity: disabled ? 0.5 : 1,
        border: '1px solid var(--dsw-alias-border-default, rgba(255,255,255,.16))',
        background: primary ? 'var(--dsw-alias-accent-default, #2563eb)' : 'transparent',
        color: primary ? '#fff' : 'inherit',
      }),
    };

    const color = (pct) => (pct >= 60 ? '#f85149' : pct >= 40 ? '#d29922' : '#3fb950');

    function CtxPanel() {
      const [data, setData] = useState(null);
      const [busy, setBusy] = useState(false);
      const [notice, setNotice] = useState('');

      const refresh = useCallback(async () => {
        try {
          const res = await call('/ctx', { cache: 'no-store' });
          setData(await res.json());
        } catch {
          setData({ available: false, controller: false, reason: '控制器离线（41033 / 41034 都没答）' });
        }
      }, []);

      useEffect(() => {
        let alive = true;
        const tick = async () => { if (alive) await refresh(); };
        tick();
        const timer = setInterval(tick, 5000);
        return () => { alive = false; clearInterval(timer); };
      }, [refresh]);

      const compact = useCallback(async () => {
        setBusy(true);
        setNotice('压缩中…');
        try {
          const res = await call('/compact', { method: 'POST' });
          const out = await res.json();
          if (out.ok) {
            setNotice(`已压缩 ${out.beforePct ?? '?'}% → ${out.afterPct ?? '?'}%（${Math.round((out.ms || 0) / 100) / 10}s）`);
          } else {
            setNotice(`压缩失败：${out.error || res.status}`);
          }
          await refresh();
        } catch (error) {
          setNotice(`压缩请求失败：${String(error?.message || error)}`);
        } finally {
          setBusy(false);
          setTimeout(() => setNotice(''), 8000);
        }
      }, [refresh]);

      const ready = data && data.available;
      const pct = ready ? data.pct : null;
      const can = Boolean(ready && data.canCompact) && !busy;
      const pred = ready && data.predict ? data.predict : null;
      const last = data && Array.isArray(data.compactions) ? data.compactions.at(-1) : null;

      return h('div', { style: S.bar, role: 'status', 'aria-live': 'polite' },
        h('span', { style: { opacity: .75 } }, '上下文'),
        h('div', { style: S.track, 'aria-hidden': true },
          h('div', { style: { width: `${pct ?? 0}%`, height: '100%', background: pct == null ? 'transparent' : color(pct) } })),
        h('span', { style: { minWidth: 38 } }, pct == null ? '—' : `${pct}%`),
        ready && data.ladder
          ? h('span', { style: { opacity: .6 } }, `阈 ${data.ladder.join('/')}`)
          : null,
        pred && pred.next != null
          ? h('span', { style: { opacity: .6 } },
              pred.turns == null ? `下限 ${pred.next}%` : `约 ${pred.turns} 分钟后到 ${pred.next}%`)
          : null,
        h('button', {
          type: 'button', disabled: !can, onClick: compact,
          title: ready ? (data.canCompact ? '调用 compaction.compactNow' : 'compaction 服务未启用') : (data?.reason || '读取中'),
          style: S.button(true, !can),
        }, busy ? '压缩中' : '立即压缩'),
        last
          ? h('span', { style: { opacity: .55 } },
              `上次 ${String(last.t || '').slice(11, 16)} ${last.beforePct ?? '?'}%→${last.afterPct ?? '?'}%`)
          : null,
        notice ? h('span', { style: { color: 'var(--dsw-alias-accent-default, #2563eb)' } }, notice) : null
      );
    }

    return {
      inject: ['slots'],
      apply(ctx) {
        ctx.slots.inject('shell.bottom', () => ctx.slots.register({
          name: 'shell.bottom', id: 'ctx-panel', order: 10,
        }, CtxPanel));
      },
    };
  },
});
