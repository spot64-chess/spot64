import { defineConfig } from '@playwright/test';
import { resolve } from 'node:path';

const port = Number(process.env.DEMO_PORT ?? 8266);
if (!Number.isInteger(port) || port < 1024 || port > 65535) throw new Error('DEMO_PORT must be a port from 1024 to 65535');
const baseURL = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: '.',
  testMatch: 'demo.ts',
  workers: 1,
  timeout: 600_000,
  reporter: 'list',
  outputDir: '../../test-results/offline-demo',
  use: { baseURL, serviceWorkers: 'block', viewport: { width: 1440, height: 900 }, colorScheme: 'light' },
  webServer: {
    command: `bash serve.sh ${port}`,
    cwd: resolve(import.meta.dirname, '../design'),
    url: `${baseURL}/health`,
    timeout: 240_000,
    gracefulShutdown: { signal: 'SIGTERM', timeout: 10_000 },
    reuseExistingServer: false,
  },
});
