import { randomUUID } from 'node:crypto';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig } from '@playwright/test';

const port = 3100;
const baseURL = 'http://127.0.0.1:' + port;

export default defineConfig({
  testDir: './tests',
  fullyParallel: false,
  workers: 1,
  use: {
    baseURL,
    channel: process.env.PLAYWRIGHT_CHANNEL,
    trace: 'retain-on-failure',
  },
  webServer: {
    command: 'uv run --locked python -m uvicorn app.main:app --no-access-log --host 127.0.0.1 --port ' + port,
    cwd: fileURLToPath(new URL('../api/', import.meta.url)),
    url: baseURL + '/api/v1/health',
    reuseExistingServer: false,
    env: {
      INCIDENT_DB: join(tmpdir(), 'incident-browser-' + randomUUID() + '.sqlite3'),
      LLM_PROVIDER: 'mock',
      LIVE_API_ENABLED: 'false',
    },
  },
});
