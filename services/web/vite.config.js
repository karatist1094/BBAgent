import { defineConfig } from 'vite';
export default defineConfig({
  server: { proxy: Object.fromEntries(
    ['/auth', '/session', '/chat', '/runs', '/payments', '/health'].map(path => [path, 'http://127.0.0.1:8000'])
  ) }
});
