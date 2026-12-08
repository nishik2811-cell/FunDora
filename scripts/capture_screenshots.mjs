// Capture README screenshots from a running FunDora (see scripts/screenshots.sh, which starts an isolated instance).
// Usage: node scripts/capture_screenshots.mjs <users.env> <right-eye image> <left-eye image>
import { chromium } from '../frontend/node_modules/playwright/index.mjs'
import { readFileSync, mkdirSync } from 'node:fs'
import { resolve } from 'node:path'

const [usersFile, rightEye, leftEye] = process.argv.slice(2)
const env = Object.fromEntries(readFileSync(usersFile, 'utf8').trim().split('\n').map((l) => l.split('=')))
const out = resolve(import.meta.dirname, '../docs/screenshots')
mkdirSync(out, { recursive: true })
const BASE = 'http://localhost:5173'

const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 })
const shot = (name, opts = {}) => page.screenshot({ path: `${out}/${name}.png`, ...opts })

await page.goto(BASE + '/')
await page.waitForLoadState('networkidle')
await shot('landing')

await page.goto(BASE + '/login')
await page.getByLabel('Username').fill(env.E2E_REVIEWER_USER)
await page.getByLabel('Password').fill(env.E2E_REVIEWER_PASSWORD)
await page.getByRole('button', { name: 'Sign in' }).click()
await page.getByRole('heading', { name: 'Overview' }).waitFor()

if (rightEye && leftEye) {
  await page.goto(BASE + '/app/screen')
  const inputs = page.locator('input[type=file]')
  await inputs.nth(0).setInputFiles(rightEye)
  await inputs.nth(1).setInputFiles(leftEye)
  await page.getByLabel('Patient reference (optional)').fill('DEMO-01')
  await page.getByRole('checkbox').check()
  await shot('new-screening')
  await page.getByRole('button', { name: 'Screen both eyes' }).click()
  await page.getByText('AI screening result').first().waitFor({ timeout: 120_000 })
  await page.waitForTimeout(1500)
  // Results: open the eye with the higher grade, side-by-side heatmap view.
  const tabs = page.getByRole('tab')
  if (await tabs.count() > 1) await tabs.nth(1).click()
  await page.getByRole('radio', { name: 'Side by side' }).click()
  await page.waitForTimeout(800)
  await shot('results')
  await page.getByRole('heading', { name: 'Screening workflow' }).scrollIntoViewIfNeeded()
  await page.waitForTimeout(500)
  await shot('workflow-review')
  await page.goto(BASE + '/app')
  await page.waitForLoadState('networkidle')
  await shot('dashboard')
}

await page.goto(BASE + '/app/model')
await page.waitForLoadState('networkidle')
await shot('model', { fullPage: false })
await browser.close()
console.log('screenshots saved to', out)
