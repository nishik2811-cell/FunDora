// End-to-end: sign in → upload both eyes → real model result → clinician review → report.
// Prereqs: backend + frontend running (see .claude/launch.json), a trained model in ml/models/, accounts seeded with
// e2e/seed_users.py, and decoded dataset images in ml/data/images/ (ml/decode.py).
// Run: npx playwright test   (from frontend/)
import { expect, test, type Page } from '@playwright/test'
import { readFileSync, readdirSync } from 'node:fs'
import { resolve } from 'node:path'

const env = Object.fromEntries(
  readFileSync(process.env.E2E_ENV_FILE ?? resolve(import.meta.dirname, 'test-users.env'), 'utf8').trim().split('\n').map((l) => l.split('=') as [string, string]),
)
const images = resolve(import.meta.dirname, '../../ml/data/images')
const sample = (i: number) => resolve(images, readdirSync(images).sort()[i])

async function signIn(page: Page, role: 'SCREENER' | 'REVIEWER') {
  await page.goto('/login')
  await page.getByLabel('Username').fill(env[`E2E_${role}_USER`])
  await page.getByLabel('Password').fill(env[`E2E_${role}_PASSWORD`])
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
}

test('screen both eyes, review, and download the report', async ({ page }) => {
  await signIn(page, 'REVIEWER')
  await page.getByRole('link', { name: 'New screening' }).first().click()

  // Client-side validation rejects non-images before anything is uploaded.
  const inputs = page.locator('input[type=file]')
  await inputs.nth(0).setInputFiles({ name: 'notes.txt', mimeType: 'text/plain', buffer: Buffer.from('hello') })
  await expect(page.getByRole('alert').filter({ hasText: 'not a JPG or PNG' })).toBeVisible()

  await inputs.nth(0).setInputFiles(sample(0))
  await inputs.nth(1).setInputFiles(sample(1))
  await page.getByLabel('Patient reference (optional)').fill(`E2E-${Date.now()}`)
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Screen both eyes' }).click()

  // Results page: polled until analysis completes.
  await expect(page.getByText('AI screening result').first()).toBeVisible({ timeout: 60_000 })
  await expect(page.getByRole('tab', { name: /Right eye/ })).toBeVisible()
  await expect(page.getByRole('tab', { name: /Left eye/ })).toBeVisible()
  await expect(page.getByText(/^Model /).first()).toBeVisible()

  // Viewer controls work.
  await page.getByRole('button', { name: 'Zoom in' }).click()
  await expect(page.getByText('125%')).toBeVisible()

  // Clinician review: confirm the AI grade, add a note, sign off.
  await page.route('**/workflow/resume', (route) => route.abort('failed'), { times: 1 })
  for (const group of await page.getByRole('radiogroup').all()) {
    if (!await group.getByRole('radio', { checked: true }).count()) await group.getByRole('radio', { name: /^Severe/ }).click()
  }
  await page.getByPlaceholder('Overall note (optional)').fill('E2E review note')
  await page.getByRole('button', { name: /Sign off review|Save new review/ }).click()
  await expect(page.getByText('Review saved')).toBeVisible()
  await expect(page.getByText('E2E review note')).toBeVisible()
  await expect(page.getByText(/continuation could not be confirmed/)).toBeVisible()
  await page.reload()
  const continued = page.waitForResponse((response) => response.url().endsWith('/workflow/resume') && response.request().method() === 'POST')
  await page.getByRole('button', { name: 'Continue with saved review' }).click()
  expect((await continued).status()).toBe(200)
  // Retrying the interrupted workflow must preserve the original sign-off.
  const id = page.url().split('/').pop()
  const saved = await (await page.request.get(`/api/screenings/${id}`)).json()
  expect(saved.reviews).toHaveLength(1)
  expect(saved.reviews.at(-1).eye_results.every((e: { grade: string | null }) => e.grade)).toBe(true)

  // Report is a real PDF.
  const href = await page.getByRole('link', { name: 'Download report' }).getAttribute('href')
  const res = await page.request.get(href!)
  expect(res.status()).toBe(200)
  expect(res.headers()['content-type']).toContain('application/pdf')
})

test('a corrupt image is refused and a non-fundus image is ungradable, not graded', async ({ page }) => {
  await signIn(page, 'SCREENER')
  await page.goto('/app/screen')
  const slot = page.locator('input[type=file]').nth(0)
  await page.getByRole('checkbox').check()

  // Valid PNG header, broken pixel data: the server refuses it with a clear message.
  const corrupt = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAIAAAAlC+aJAAAAQ0lEQVR4nO3PQQ0AIBDAsIF/z+CBNxqk4jPJmT0zM5oN8Fh3BwQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQE7PwBJ+8CfQHKu3gAAAAASUVORK5CYII=', 'base64')
  await slot.setInputFiles({ name: 'corrupt.png', mimeType: 'image/png', buffer: corrupt })
  await page.getByRole('button', { name: 'Screen image' }).click()
  await expect(page.getByRole('alert').filter({ hasText: 'could not be decoded' })).toBeVisible()

  // A flat grey 64x64 PNG decodes fine but is not a retina.
  const grey = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAIAAAAlC+aJAAAAYElEQVR4nO3PQQ0AIBDAMED5SUcEj4ZkVbDtmVk/OzrgVQNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgNaA1oDWgPaBaIsAgBhHc02AAAAAElFTkSuQmCC', 'base64')
  await page.getByRole('button', { name: 'Replace' }).click()
  await slot.setInputFiles({ name: 'grey.png', mimeType: 'image/png', buffer: grey })
  await page.getByRole('button', { name: 'Screen image' }).click()
  await expect(page.getByRole('heading', { name: 'Image could not be assessed' })).toBeVisible({ timeout: 60_000 })
  await expect(page.getByText('does not look like a retinal')).toBeVisible()
  await expect(page.getByText(/Retake the photo/)).toBeVisible()
})
