import { join, resolve } from 'node:path';
import { tmpdir } from 'node:os';
import { defineConfig, devices } from '@playwright/test';

// Keep mock and live workers on separate server runs.
// Workers do not see CLI arguments, so the main process exports the mode.
if (process.argv.some((argument) => argument.includes('edge-live'))) {
  process.env.OV_E2E_LIVE = '1';
}
const live = process.env.OV_E2E_LIVE === '1';
// GitHub runners use bundled Chromium; local runs (which also set CI for pnpm) use Edge.
const browser = process.env.GITHUB_ACTIONS
  ? devices['Desktop Chrome']
  : { ...devices['Desktop Edge'], channel: 'msedge' };
const output = join(tmpdir(), 'ov-playwright', live ? 'live' : 'mock');
const python = resolve(
  '..',
  '.venv',
  process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python',
);

export default defineConfig({
  testDir: 'e2e',
  outputDir: join(output, 'results'),
  fullyParallel: !live,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  workers: live ? 1 : 2,
  timeout: live ? 180_000 : 60_000,
  expect: { timeout: live ? 60_000 : 15_000 },
  reporter: [
    ['list'],
    ['html', { outputFolder: join(output, 'report'), open: 'never' }],
  ],
  use: {
    baseURL: 'http://127.0.0.1:4173',
    contextOptions: { reducedMotion: 'reduce' },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'edge',
      testIgnore: '**/live/**',
      use: { ...browser },
    },
    {
      name: 'edge-live',
      testMatch: '**/live/**/*.spec.ts',
      use: {
        ...browser,
        serviceWorkers: 'block',
      },
    },
  ],
  webServer: [
    ...(live
      ? [
          {
            command: '"' + python + '" e2e/start-api.py',
            url: 'http://127.0.0.1:8000/api/v1/health',
            timeout: 180_000,
            reuseExistingServer: false,
          },
        ]
      : []),
    {
      command:
        'node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 4173 --strictPort',
      url: 'http://127.0.0.1:4173',
      env: {
        VITE_API_MOCKS: live ? 'false' : 'true',
        VITE_GUIDED_DEMO_AUTO_OFFER: 'false',
        CI: 'true',
      },
      reuseExistingServer: false,
    },
  ],
});
