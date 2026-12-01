import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
export default defineConfig({
  base: '/',
  plugins: [react()],
  server: { port: 51134, strictPort: true, host: '127.0.0.1',
    proxy: { '/console/api': 'http://127.0.0.1:51123', '/health': 'http://127.0.0.1:51123' } },
});
