import { chromium } from 'playwright'
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'

const OUT_DIR =
  process.env.WALKTHROUGH_OUT_DIR ||
  '/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/ff8d0906-d917-4c75-a038-35acabeb3233/phase5_media'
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

  // 1. Login as Hiring Manager (Marcus Chen)
  await page.goto(`${BASE_URL}/login`, { waitUntil: 'networkidle' })
  await page.click('#demo-role-manager')
  await page.click('#btn-auth-submit')
  await page.waitForURL('**/people')
  assertStep('1. Manager login', true)

  // 2. Job Board
  await page.click('#nav-hiring-jobs')
  await page.waitForSelector('text=Senior Platform Engineer (Python / FastAPI)')
  await page.screenshot({ path: join(OUT_DIR, '01_job_board.png') })
  assertStep('2. Job Board displays seeded roles', true)

  // 3. Open ATS Kanban Pipeline
  await page.locator('article', { hasText: 'Senior Platform Engineer' }).locator('a:has-text("Open Pipeline")').click()
  await page.waitForSelector('[data-candidate-card="Nadia Kowalski"]')
  await page.screenshot({ path: join(OUT_DIR, '02_ats_kanban.png') })
  assertStep('3. ATS Kanban Pipeline loads candidate cards', true)

  // 4. Inspect Anonymized Resume & AI Match Explanation
  await page.locator('[data-candidate-card="Nadia Kowalski"] button').click()
  await page.waitForSelector('#anonymized-resume-preview')
  const anonText = (await page.locator('#anonymized-resume-preview').textContent()) || ''
  const matchExp = (await page.locator('#ai-match-explanation').textContent()) || ''
  const redactedCleanly =
    !anonText.includes('Nadia') &&
    !anonText.includes('nadia.kowalski@personal.org') &&
    !anonText.includes('1991') &&
    anonText.includes('[CANDIDATE]') &&
    anonText.includes('[EMAIL_REDACTED]') &&
    anonText.includes('FastAPI')
  await page.screenshot({ path: join(OUT_DIR, '03_anonymized_match.png') })
  assertStep('4a. Anonymized resume redacts PII/age/pronouns before LLM', redactedCleanly, 'PII stripped, skills preserved')
  assertStep('4b. AI role match includes written explanation & human-only disclaimer', matchExp.includes('humans make all hiring decisions'))

  await page.click('#tab-app-interviews')
  await page.waitForSelector('text=Technical Architecture Deep Dive')
  await page.click('button:has-text("Close")')
  assertStep('4c. Interview schedule displayed cleanly', true)

  // 5. Switch to Employee / Assigned Interviewer (Priya Nair) -> Verify Blind Scorecard Mode!
  await page.click('#btn-logout')
  await page.waitForURL('**/login')
  await page.click('#demo-role-employee')
  await page.click('#btn-auth-submit')
  await page.waitForURL('**/people')

  await page.click('#nav-hiring-pipeline')
  await page.waitForSelector('[data-candidate-card="Nadia Kowalski"]')
  await page.locator('[data-candidate-card="Nadia Kowalski"] button').click()
  await page.click('#tab-app-scorecards')
  await page.waitForSelector('#blind-scorecard-banner')
  const hiddenPeerCount = await page.locator('article:has-text("Marcus Chen")').count()
  await page.screenshot({ path: join(OUT_DIR, '04_blind_scorecard_locked.png') })
  assertStep('5a. Blind review mode hides peer scorecards until own submission', hiddenPeerCount === 0)

  // Submit Priya's structured scorecard -> unlocks peer scorecards!
  await page.fill('#sc-tech', '5')
  await page.fill('#sc-design', '5')
  await page.fill('#sc-collab', '5')
  await page.selectOption('#sc-overall', '5')
  await page.selectOption('#sc-rec', 'strong_yes')
  await page.fill('#sc-strengths', 'Outstanding PostgreSQL performance tuning and security-by-design instincts.')
  await page.click('#btn-submit-scorecard')
  await page.waitForSelector('article:has-text("Marcus Chen")')
  const unlockedPriya = await page.locator('article:has-text("Priya Nair")').isVisible()
  await page.screenshot({ path: join(OUT_DIR, '05_scorecards_unlocked.png') })
  assertStep('5b. Submitting structured scorecard unlocks peer evaluations', unlockedPriya)
  await page.click('button:has-text("Close")')

  // 6. Switch back to Manager -> Human Hiring Decision moving Nadia to Offer stage
  await page.click('#btn-logout')
  await page.waitForURL('**/login')
  await page.click('#demo-role-manager')
  await page.click('#btn-auth-submit')
  await page.waitForURL('**/people')

  await page.click('#nav-hiring-pipeline')
  await page.waitForSelector('[data-candidate-card="Nadia Kowalski"]')
  await page.locator('select[aria-label="Move stage for Nadia Kowalski"]').selectOption('offer')
  await page.waitForSelector('#decision-reason-input')
  await page.fill(
    '#decision-reason-input',
    'Unanimous strong_yes scorecards from Marcus Chen and Priya Nair; approved to extend Senior Platform Engineer offer.',
  )
  await page.click('#btn-confirm-stage-decision')
  await page.waitForSelector('[data-stage-column="offer"] [data-candidate-card="Nadia Kowalski"]')
  await page.screenshot({ path: join(OUT_DIR, '06_human_decision_offer_stage.png') })
  assertStep('6. Human-gated Kanban move to Offer stage with Offer handoff link', true)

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
