import { defineConfig } from '@playwright/test';

// Test backend runs in an ephemeral Docker container on 127.0.0.1:8001.
export default defineConfig({
  testDir: './tests',
  workers: 1,
  retries: 0,
  use: {
    baseURL: 'http://127.0.0.1:5174',
    viewport: { width: 1440, height: 1000 },
    trace: 'retain-on-failure',
  },
  webServer: {
    command: 'npm run dev -- --port 5174 --bypass-lock',
    url: 'http://127.0.0.1:5174',
    env: { FIGDEX_API_TARGET: 'http://127.0.0.1:8001' },
  },
});
