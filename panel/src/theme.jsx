import { createContext, useContext, useEffect, useMemo, useState } from 'react';
import { ConfigProvider, theme as antdTheme } from 'antd';

// 全站亮/暗切换（2026-11-29 用户定，用 Ant Design 现成主题能力）：
// 口径三条——① 只在明暗之间切换，不给人配色面板；② 默认跟随系统；
// ③ 选择只存这台机器浏览器（localStorage），不写文件、不进日志、不进请求。
//
// 用 cssVar 模式：antd 把 token 落成 --ant-* 变量，页面里的边框/底色统一引用变量，
// 切主题时组件和自定义样式一起翻，不需要每页各写一套暗色常量。
// 后面接 x 插件面板时复用同一个 Provider，配色口径不用重来。

const KEY = 'zhishu.panel.theme';
const MODES = ['light', 'dark', 'system'];

const sysPrefersDark = () => {
  try { return !!window.matchMedia?.('(prefers-color-scheme: dark)')?.matches; } catch { return false; }
};

const readMode = () => {
  try {
    const v = localStorage.getItem(KEY);
    return MODES.includes(v) ? v : 'system';
  } catch { return 'system'; }
};

const ThemeCtx = createContext({ dark: false, mode: 'system', setMode: () => {} });

export function ThemeProvider({ children }) {
  const [mode, setModeState] = useState(readMode);
  const [systemDark, setSystemDark] = useState(sysPrefersDark);

  // 跟随系统时要跟着系统的明暗变化走，不能只在加载时读一次。
  useEffect(() => {
    const mq = window.matchMedia?.('(prefers-color-scheme: dark)');
    if (!mq?.addEventListener) return undefined;
    const onChange = (e) => setSystemDark(!!e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  const dark = mode === 'dark' || (mode === 'system' && systemDark);

  const setMode = (next) => {
    const v = MODES.includes(next) ? next : 'system';
    try { localStorage.setItem(KEY, v); } catch { /* 隐私模式存不下：本次会话生效，不报错 */ }
    setModeState(v);
  };

  // 浏览器原生控件（滚动条、表单控件、页边颜色）跟着一起动，避免「面板暗了窗口还白着」。
  useEffect(() => {
    const el = document.documentElement;
    el.dataset.theme = dark ? 'dark' : 'light';
    el.style.colorScheme = dark ? 'dark' : 'light';
  }, [dark]);

  const value = useMemo(() => ({ dark, mode, setMode }), [dark, mode]);
  const themeConfig = useMemo(() => ({
    cssVar: true,
    algorithm: dark ? antdTheme.darkAlgorithm : antdTheme.defaultAlgorithm,
    token: { colorPrimary: '#1677ff', borderRadius: 6 },
    // Layout 组件 token 默认值是写死的 #001529（antd es/layout/style/index.js L92/L98），
    // 浅色算法下不跟随翻色 → 「内容区白、顶栏黑」（t-20261202-fa4050）。
    // 这里显式映射回活别名 token，深浅两套都跟随算法；不算局部样式硬编码，属 token 修正。
    components: {
      Layout: {
        headerBg: 'colorBgContainer',
        siderBg: 'colorBgContainer',
        bodyBg: 'colorBgLayout',
      },
    },
  }), [dark]);

  return (
    <ThemeCtx.Provider value={value}>
      <ConfigProvider theme={themeConfig}>{children}</ConfigProvider>
    </ThemeCtx.Provider>
  );
}

export const useTheme = () => useContext(ThemeCtx);
