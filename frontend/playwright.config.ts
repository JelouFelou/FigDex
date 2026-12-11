import { defineConfig } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import path from 'node:path';

const root = path.resolve(import.meta.dirname, '..');
const python = path.join(root, 'backend', '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const testDataDir = process.env.FIGDEX_E2E_DATA_DIR ?? path.join(root, '.cache', 'e2e', randomUUID());
process.env.FIGDEX_E2E_DATA_DIR = testDataDir;

export default defineConfig({
  testDir: './tests',
  workers: 1,
  retries: 0,
  use: {
    baseURL: 'http://127.0.0.1:5174',
    viewport: { width: 1440, height: 1000 },
    trace: 'retain-on-failure',
    channel: process.env.FIGDEX_TEST_CHROME ? 'chrome' : undefined,
  },
  webServer: [
    ...(!process.env.FIGDEX_E2E_EXTERNAL_BACKEND ? [{
      command: `"${python}" -m app.devserver --port 8001`,
      cwd: path.join(root, 'backend'),
      url: 'http://127.0.0.1:8001/api/v1/health',
      env: {
        FIGDEX_DATA_DIR: testDataDir,
        FIGDEX_CATALOG_AUTO_SYNC: 'false',
        FIGDEX_ALLOWED_ORIGINS: '["http://127.0.0.1:5174"]',
      },
    }] : []),
    {
      // Isolated ports/data allow tests alongside the user's development server.
      command: 'npm run dev -- --port 5174 --bypass-lock',
      url: 'http://127.0.0.1:5174',
      env: { FIGDEX_API_TARGET: 'http://127.0.0.1:8001' },
    },
  ],
});
