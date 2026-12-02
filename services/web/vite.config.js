import { defineConfig } from 'vite';
const bff = process.env.BBAGENT_BFF_URL || 'http://127.0.0.1:8000';
export default defineConfig({
  server: { proxy: Object.fromEntries(
    ['/api', '/auth', '/session', '/chat', '/runs', '/payments', '/health'].map(path => [path, bff])
  ) }
});
