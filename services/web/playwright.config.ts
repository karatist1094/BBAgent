import { defineConfig } from '@playwright/test';
export default defineConfig({
  testDir: './e2e',
  use: { baseURL: 'http://127.0.0.1:5173', channel: process.env.BBAGENT_TEST_BROWSER },
  webServer: [
    { command: 'python -m uvicorn backend.app:app --port 8000', port: 8000, env: { BBAGENT_DB: ':memory:' } },
    { command: 'npm run dev', port: 5173 }
  ]
});
