// UI contract tests: explicit API fixtures, no server or patient database writes.
// Build first: npm run build && npx playwright test patients.spec.ts
import { expect, test } from '@playwright/test'
import { resolve } from 'node:path'

const dist = process.env.E2E_DIST ?? resolve(import.meta.dirname, '../dist')

test.beforeEach(async ({ page }) => {
  await page.route('http://fundora.test/**', async (route) => {
    const path = new URL(route.request().url()).pathname
    if (path === '/api/auth/me') return route.fulfill({ json: { user: { id: 'test-user', name: 'Test reviewer', role: 'reviewer' } } })
    if (path === '/api/model') return route.fulfill({ json: { ready: false } })
    if (path === '/api/screenings') return route.fulfill({ json: { items: [], total: 0, page: 1, page_size: 1 } })
    if (path.startsWith('/api/')) return route.fulfill({ status: 404, json: { error: { message: 'Unexpected test request' } } })
    return route.fulfill({ path: path.startsWith('/assets/') ? resolve(dist, '.' + path) : resolve(dist, 'index.html') })
  })
})

test('patient API counts, pagination and search reset', async ({ page }) => {
  const requests: URL[] = []
  await page.route('http://fundora.test/api/patients?*', async (route) => {
    const url = new URL(route.request().url())
    requests.push(url)
    const current = Number(url.searchParams.get('page'))
    const q = url.searchParams.get('q')
    const items = q ? [] : [{ id: `patient-${current}`, reference: `TEST-REF-${current}`, screenings: 137,
      last_screened_at: '2026-11-18T00:00:00Z', last_status: 'completed' }]
    return route.fulfill({ json: { items, total: q ? 0 : 26, page: current, page_size: 25 } })
  })
  await page.goto('http://fundora.test/app/patients')
  await expect(page.getByText('137 screenings')).toBeVisible()
  await expect(page.getByRole('link', { name: /TEST-REF-1/ })).toHaveAttribute('href', '/app/patients/patient-1')
  await expect(page.getByRole('button', { name: 'Previous' })).toBeDisabled()
  await page.getByRole('button', { name: 'Next' }).click()
  await expect(page.getByText('26 patients · Page 2 of 2')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Next' })).toBeDisabled()
  await page.getByRole('button', { name: 'Previous' }).click()
  await expect(page.getByText('26 patients · Page 1 of 2')).toBeVisible()
  await page.getByRole('button', { name: 'Next' }).click()
  await expect(page.getByText('26 patients · Page 2 of 2')).toBeVisible()
  await page.getByRole('textbox', { name: 'Search patient reference' }).fill('missing')
  await expect(page.getByText('No patient matches')).toBeVisible()
  expect(requests.at(-1)?.searchParams.get('page')).toBe('1')
  expect(requests.at(-1)?.searchParams.get('q')).toBe('missing')
})

test('patient errors can be retried and empty records stay empty on mobile', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  let fail = true
  await page.route('http://fundora.test/api/patients?*', (route) => fail
    ? route.fulfill({ status: 503, json: { error: { message: 'Patient service unavailable' } } })
    : route.fulfill({ json: { items: [], total: 0, page: 1, page_size: 25 } }))
  await page.goto('http://fundora.test/app/patients')
  await expect(page.getByRole('alert')).toContainText('Patient service unavailable', { timeout: 20_000 })
  fail = false
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByText('No patients yet')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Next' })).toBeDisabled()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
})
