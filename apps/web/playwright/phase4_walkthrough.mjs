import { chromium } from 'playwright'
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'

const OUT_DIR = process.env.WALKTHROUGH_OUT_DIR || '/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/ff8d0906-d917-4c75-a038-35acabeb3233/phase4_media'
mkdirSync(OUT_DIR, { recursive: true })

const BASE_URL = 'http://localhost:5173'
const consoleErrors = []

async function run() {
  const browser = await chromium.launch({ headless: true })
  const context = await browser.newContext({
    viewport: { width: 1280, height: 800 },
    recordVideo: { dir: OUT_DIR, size: { width: 1280, height: 800 } },
  })
  const page = await context.newPage()
  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text())
  })
  page.on('pageerror', (err) => consoleErrors.push(err.message))

  const results = []
  const assertStep = (name, ok, detail = '') => {
    results.push({ name, status: ok ? 'PASS' : 'FAIL', detail })
    if (!ok) throw new Error(`Step failed: ${name} (${detail})`)
  }

  // 1. Login as Manager
  await page.goto(`${BASE_URL}/login`, { waitUntil: 'networkidle' })
  await page.click('#demo-role-manager')
  await page.click('#btn-auth-submit')
  await page.waitForURL('**/people')
  assertStep('1. Manager login', true, 'Signed in as manager@peopleos.io')

  // 2. Goals & OKRs: verify & update Priya's KR from 85 -> 95
  await page.click('#nav-performance-goals')
  await page.waitForSelector('text=Harden Core Identity & Audit Platform Reliability')
  const krInput = page.locator('input[aria-label*="Reduce p95 People Directory API latency"]')
  await krInput.fill('95')
  await page.click('button:has-text("Save Progress Update")')
  await page.waitForSelector('text=97.5%')
  await page.screenshot({ path: join(OUT_DIR, '01_goals_okrs.png') })
  assertStep('2. Goals & OKRs progress rollup', true, 'Updated KR 85 -> 95 and verified 97.5% rollup')

  // 3. Feedback & Encrypted 1:1 Notes as Manager
  await page.click('#nav-performance-feedback')
  await page.waitForSelector('article:has-text("Confidential calibration note for manager")')
  const hasPrivateFeedback = await page.locator('article:has-text("Confidential calibration note for manager")').isVisible()
  assertStep('3a. Manager sees private_to_manager feedback', hasPrivateFeedback)

  await page.click('#tab-one-on-ones')
  await page.waitForSelector('text=CONFIDENTIAL MANAGER NOTE')
  await page.screenshot({ path: join(OUT_DIR, '02_manager_1on1_encrypted.png') })
  assertStep('3b. Manager sees decrypted AES-256-GCM 1:1 private notes', true)

  // 4. Review Cycles: AI Draft + Verbatim Approval Gate + Human Edit + Approve + Share
  await page.click('#nav-performance-reviews')
  await page.waitForSelector('text=2026 H2 Performance Review')
  const priyaRow = page.locator('tr', { hasText: 'Priya Nair' })
  await priyaRow.locator('button:has-text("Open Review")').click()
  await page.waitForSelector('#btn-generate-ai-draft')

  // Generate AI Draft
  await page.click('#btn-generate-ai-draft')
  await page.waitForSelector('#ai-draft-text')
  const aiText = await page.locator('#ai-draft-text').textContent()
  assertStep('4a. Generate AI review draft', Boolean(aiText && aiText.length > 20), 'AI suggestion + visible reasoning displayed')

  // Test human-in-the-loop gate: copy verbatim -> save -> approve MUST fail
  await page.click('#btn-copy-ai-draft')
  await page.click('#btn-save-manager-edit')
  await page.waitForTimeout(400)
  await page.click('#btn-approve-review')
  await page.waitForSelector('#review-studio-error')
  const gateError = await page.locator('#review-studio-error').textContent()
  await page.screenshot({ path: join(OUT_DIR, '03_ai_review_gate_blocked.png') })
  assertStep('4b. Verbatim AI draft approval blocked', Boolean(gateError && gateError.toLowerCase().includes('edit')), gateError || '')

  // Now meaningfully edit as human manager, rate 5, promote, save, approve, share
  const humanSummary =
    'Priya delivered exceptional ownership across PeopleOS core security, AES-256-GCM encryption, and mentoring this half. Strongly recommended for IC5 Staff promotion.'
  await page.fill('#manager-final-summary', humanSummary)
  await page.selectOption('#manager-rating-select', '5')
  await page.check('#manager-promo-checkbox')
  await page.click('#btn-save-manager-edit')
  await page.waitForTimeout(400)
  await page.click('#btn-approve-review')
  await page.waitForSelector('#btn-share-review')
  await page.screenshot({ path: join(OUT_DIR, '04_manager_approved_review.png') })
  await page.click('#btn-share-review')
  await page.waitForSelector('text=shared with employee')
  await page.click('button:has-text("Close")')
  assertStep('4c. Human edit, approval, and sharing', true, 'Transitioned to shared_with_employee')

  // 5. Switch to Employee (Priya Nair) and verify strict privacy isolation + acknowledgement
  await page.click('#btn-logout')
  await page.waitForURL('**/login')
  await page.click('#demo-role-employee')
  await page.click('#btn-auth-submit')
  await page.waitForURL('**/people')

  await page.click('#nav-performance-feedback')
  await page.waitForSelector('text=Continuous Feedback')
  const leakedPrivateFb = await page.locator('text=Confidential calibration note for manager').count()
  assertStep('5a. Employee cannot see private_to_manager feedback', leakedPrivateFb === 0)

  await page.click('#tab-one-on-ones')
  await page.waitForSelector('text=Encrypted and restricted strictly to the authoring manager.')
  const leakedPrivate1on1 = await page.locator('text=CONFIDENTIAL MANAGER NOTE').count()
  assertStep('5b. Employee cannot see encrypted manager 1:1 private notes', leakedPrivate1on1 === 0)

  await page.click('#nav-performance-reviews')
  await page.waitForSelector('text=shared with employee')
  await page.locator('button:has-text("Open Review")').first().click()
  await page.waitForSelector('#employee-shared-summary')
  const sharedText = await page.locator('#employee-shared-summary').textContent()
  const leakedAiDraft = await page.locator('#ai-draft-text').count()
  assertStep('5c. Employee sees approved final summary only (no raw AI draft)', Boolean(sharedText?.includes('exceptional ownership')) && leakedAiDraft === 0)

  await page.click('#btn-acknowledge-review')
  await page.waitForSelector('text=Acknowledged on')
  await page.screenshot({ path: join(OUT_DIR, '05_employee_acknowledged_review.png') })
  assertStep('5d. Employee acknowledges shared review', true)

  const videoPath = await page.video().path()
  await context.close()
  await browser.close()

  console.log(JSON.stringify({ results, consoleErrors, videoPath }, null, 2))
  if (consoleErrors.length > 0) {
    process.exitCode = 1
  }
}

run().catch((err) => {
  console.error(err)
  process.exit(1)
})
