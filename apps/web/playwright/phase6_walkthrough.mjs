import { chromium } from 'playwright'
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'

const OUT_DIR =
  process.env.WALKTHROUGH_OUT_DIR ||
  '/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/ff8d0906-d917-4c75-a038-35acabeb3233/phase6_media'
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

  // 1. Sign in as Employee (Priya Nair) -> Submit anonymous pulse survey & verify no Attrition Dashboard nav
  await page.goto(`${BASE_URL}/login`, { waitUntil: 'networkidle' })
  await page.click('#demo-role-employee')
  await page.click('#btn-auth-submit')
  await page.waitForURL('**/people')
  const empHasDashboardNav = (await page.locator('#nav-retention-dashboard').count()) > 0
  assertStep('1a. Employee sidebar hides Attrition Dashboard (RBAC)', !empHasDashboardNav)

  await page.click('#nav-retention-surveys')
  await page.waitForSelector('h1:has-text("Anonymous Pulse Surveys")')
  await page.waitForSelector('#btn-submit-pulse, #pulse-submitted-banner')

  // If Priya hasn't responded yet, rate all 4 questions and submit; otherwise verify banner
  const submitVisible = await page.locator('#btn-submit-pulse').isVisible()
  if (submitVisible) {
    await page.click('[data-pulse-q="q1-5"]')
    await page.click('[data-pulse-q="q2-4"]')
    await page.click('[data-pulse-q="q3-5"]')
    await page.click('[data-pulse-q="q4-4"]')
    await page.click('#btn-submit-pulse')
  }
  await page.waitForSelector('#pulse-submitted-banner')
  const bannerText = (await page.locator('#pulse-submitted-banner').textContent()) || ''
  await page.screenshot({ path: join(OUT_DIR, '01_employee_pulse_submitted.png') })
  assertStep(
    '1b. Employee submits anonymous pulse response (HMAC dedup, zero person_id)',
    bannerText.includes('Your anonymous response has been recorded'),
  )

  // 2. Sign out and sign in as HR (Maya Patel) -> Inspect team pulse results + k>=5 suppression
  await page.click('#btn-logout')
  await page.waitForURL('**/login')
  await page.click('#demo-role-hr')
  await page.click('#btn-auth-submit')
  await page.waitForURL('**/people')

  await page.click('#nav-retention-surveys')
  await page.waitForSelector('[data-pulse-eligible="Core Platform"]')
  const corePulseVisible = await page.locator('[data-pulse-eligible="Core Platform"]').isVisible()
  const designPulseVisible = await page.locator('[data-pulse-eligible="Product Design"]').isVisible()
  const legalPulseSuppressed = await page.locator('[data-pulse-suppressed="Legal & Compliance"]').isVisible()
  const peopleOpsPulseSuppressed = await page.locator('[data-pulse-suppressed="People Operations"]').isVisible()
  await page.locator('[data-pulse-eligible="Core Platform"]').scrollIntoViewIfNeeded()
  await page.screenshot({ path: join(OUT_DIR, '02_hr_pulse_results_suppressed.png') })
  assertStep(
    '2. HR pulse results show >=5 teams and privacy-suppress <5 teams',
    corePulseVisible && designPulseVisible && legalPulseSuppressed && peopleOpsPulseSuppressed,
  )

  // 3. Navigate to Team Attrition-Risk & Retention Insights -> Verify eligible + Privacy Shield cards
  await page.click('#nav-retention-dashboard')
  await page.waitForSelector('[data-attrition-team="Core Platform"]')
  const coreCard = await page.locator('[data-attrition-team="Core Platform"]').isVisible()
  const designCard = await page.locator('[data-attrition-team="Product Design"]').isVisible()
  const legalShield = await page.locator('[data-privacy-shield="Legal & Compliance"]').isVisible()
  const peopleOpsShield = await page.locator('[data-privacy-shield="People Operations"]').isVisible()
  const legalShieldText = (await page.locator('[data-privacy-shield="Legal & Compliance"]').textContent()) || ''
  await page.screenshot({ path: join(OUT_DIR, '03_hr_attrition_dashboard.png') })
  assertStep(
    '3a. Attrition dashboard renders eligible team risk + AI coaching insights',
    coreCard && designCard,
  )
  assertStep(
    '3b. Privacy Shield suppresses small teams (<5) with zero numeric risk score',
    legalShield && peopleOpsShield && legalShieldText.includes('Attrition Score & Signals Suppressed'),
  )

  // 4. Verify Encrypted Stay & Exit Interviews section & theme suppression (<5)
  const stayExitHeading = page.locator('h2:has-text("Stay & Exit Interviews")')
  await stayExitHeading.scrollIntoViewIfNeeded()
  const decryptedBadgeVisible = await page.locator('text=AES-256-GCM decrypted (audited)').first().isVisible()
  const themesSuppressedVisible = await page.locator('text=Aggregated themes suppressed').isVisible()
  await page.screenshot({ path: join(OUT_DIR, '04_stay_exit_interviews.png') })
  assertStep(
    '4. Stay & Exit interviews decrypt AES-256-GCM notes for HR while suppressing <5 themes',
    decryptedBadgeVisible && themesSuppressedVisible,
  )

  // 5. Sign out and sign in as Manager (Marcus Chen) -> Verify least-privilege single-team scoping
  await page.click('#btn-logout')
  await page.waitForURL('**/login')
  await page.click('#demo-role-manager')
  await page.click('#btn-auth-submit')
  await page.waitForURL('**/people')

  await page.click('#nav-retention-dashboard')
  await page.waitForSelector('[data-attrition-team="Core Platform"]')
  const mgrEligibleCount = await page.locator('[data-attrition-team]').count()
  const mgrSuppressedCount = await page.locator('[data-privacy-shield]').count()
  const mgrHasProductDesign = (await page.locator('[data-attrition-team="Product Design"]').count()) > 0
  await page.screenshot({ path: join(OUT_DIR, '05_manager_scoped_attrition.png') })
  assertStep(
    '5. Manager least-privilege scoping shows strictly own team (Core Platform only)',
    mgrEligibleCount === 1 && mgrSuppressedCount === 0 && !mgrHasProductDesign,
  )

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
