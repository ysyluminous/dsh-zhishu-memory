import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// nginx 里前端挂在根路径，接口同源反代到 app:41012。
// 本地 npm run dev 时把 /console/api 转给宿主上的 python 服务。
export default defineConfig({
  base: '/',
  plugins: [react()],
  build: { outDir: 'dist', emptyOutDir: true },
  server: {
    port: 41014,
    proxy: {
      '/console/api': 'http://127.0.0.1:41012',
      '/health': 'http://127.0.0.1:41012',
    },
  },
});
