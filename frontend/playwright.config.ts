import { defineConfig } from '@playwright/test'

// Assumes the dev servers are already running (see .claude/launch.json).
export default defineConfig({
  testDir: 'e2e',
  timeout: 120_000,
  use: { baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:5173', trace: 'retain-on-failure' },
  reporter: 'list',
})
