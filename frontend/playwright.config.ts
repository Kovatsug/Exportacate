import { defineConfig, devices } from '@playwright/test';

/**
 * Configuracao dos testes E2E (Playwright).
 *
 * O ambiente e montado em dois servidores:
 *
 * - a **API Flask**, com um banco SQLite exclusivo e dados deterministicos
 *   (`backend/scripts/e2e.py`);
 * - o **frontend Next.js**, que fala com a API apenas pelo BFF.
 *
 * Os testes exercitam o isolamento multi-tenant com **contextos de browser
 * independentes** (`browser.newContext()`): cada contexto tem o seu proprio
 * cookie jar, e portanto a sua propria sessao.
 */

const PORTA_API = 5000;
const PORTA_WEB = 3100;

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: [['list']],
  timeout: 60_000,
  expect: { timeout: 15_000 },
  use: {
    baseURL: `http://127.0.0.1:${PORTA_WEB}`,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  webServer: [
    {
      command: `poetry run python scripts/e2e.py --serve --port ${PORTA_API}`,
      cwd: '../backend',
      url: `http://127.0.0.1:${PORTA_API}/health`,
      reuseExistingServer: !process.env.CI,
      timeout: 180_000,
      stdout: 'pipe',
      stderr: 'pipe',
      env: {
        DATABASE_URL: 'sqlite:///e2e.db',
        FLASK_ENV: 'development',
        PYTHONUNBUFFERED: '1',
      },
    },
    {
      command: `npm run dev -- --port ${PORTA_WEB}`,
      url: `http://127.0.0.1:${PORTA_WEB}/login`,
      reuseExistingServer: !process.env.CI,
      timeout: 240_000,
      stdout: 'pipe',
      stderr: 'pipe',
      env: {
        BACKEND_URL: `http://127.0.0.1:${PORTA_API}`,
        NEXT_PUBLIC_API_URL: `http://127.0.0.1:${PORTA_API}`,
      },
    },
  ],
});
