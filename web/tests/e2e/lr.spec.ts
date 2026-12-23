import { test, expect, type Page } from '@playwright/test'
import { readFileSync, writeFileSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { MODEL_SHA256, MODEL_VERSION, buildFeatures, loadDeliveryModel } from '../../src/adaptive/lr.ts'
import type { Item, Response } from '../../src/types/index.ts'

const items: Item[] = JSON.parse(readFileSync(new URL('../../../content/question_bank.json', import.meta.url), 'utf8')).items
const predictor = await loadDeliveryModel(readFileSync(new URL('../../../models/game-lr.json', import.meta.url), 'utf8'))
const namespace = 'demo-shape-hunt-default-rtdb'
async function database() {
  const response = await fetch(`http://127.0.0.1:9000/.json?ns=${namespace}`, { headers: { Authorization: 'Bearer owner' } })
  expect(response.ok).toBeTruthy()
  return await response.json()
}

async function setup(page: Page, testing: boolean, first: 'A' | 'B') {
  await page.goto(testing ? '/test?inspect=1' : '/')
  await page.locator(testing ? '#enter-test' : '#enter-preview').click()
  const tester = page.locator('#tester')
  if (testing) {
    await expect(tester).toHaveCount(0)
  } else {
    await expect(tester).toHaveAttribute('required', '')
    await tester.selectOption({ index: 1 })
  }
  await page.locator('[name=years][value="5"]').check()
  await page.locator('#months').selectOption('0')
  await page.locator('[name=round][value="2"]').check()
  await page.locator(`[name=first-condition][value="${first}"]`).check()
  await page.locator('#setup-form button[type=submit]').click()
}

async function answer(page: Page, index: number) {
  await expect(page.locator('.choice').first()).toBeDisabled()
  // Actual MP3 playback and ended event; no mocked Audio or fake clock.
  await expect(page.locator('.choice').first()).toBeEnabled({ timeout: 20_000 })
  await page.locator('.choice').nth(index).click()
}

async function playSession(page: Page, inspect: boolean, screenshotPath?: string, beforeLast?: () => Promise<void>) {
  await page.locator('#try-practice').click()
  await answer(page, 0)
  for (let seq = 1; seq <= 10; seq++) {
    await expect(page.locator('h1')).toContainText(`第 ${seq} 題`)
    if (inspect) {
      await expect(page.locator('#lr-model-version')).toHaveText(MODEL_VERSION)
      await expect(page.locator('#lr-inspect')).toContainText(`同場歷史 ${seq - 1} 題`)
    }
    if (seq === 10 && beforeLast) await beforeLast()
    await answer(page, seq % 9)
    if (screenshotPath && seq === 1) await page.screenshot({ path: screenshotPath, fullPage: true })
  }
  await expect(page.locator('h1')).toHaveText('尋寶完成！')
}

function verifySession(session: any) {
  expect(session.model_version).toBe(MODEL_VERSION)
  expect(session.selection_policy).toBe('lr-target-v2')
  expect(session.target_probability).toBe(0.92)
  const history: Response[] = []
  for (let seq = 1; seq <= 10; seq++) {
    const response = session.responses[String(seq)]
    const item = items.find((item) => item.item_id === response.question_id)!
    const p = predictor.predict(buildFeatures(session.age_month, history, item, seq))
    expect(Math.abs(p - response.p_predicted)).toBeLessThanOrEqual(1e-12)
    expect(response.theta_before).toBeUndefined()
    history.push(response)
  }
  expect(new Set(history.map((row) => row.question_id)).size).toBe(10)
}

test('built website uses delivered model: ten real-audio questions, downloadable decisions, no DB writes', async ({ page }, testInfo) => {
  const before = await database()
  const unexpected: string[] = []
  page.on('pageerror', (error) => unexpected.push(error.message))
  await setup(page, true, 'B')
  await playSession(page, true, testInfo.outputPath('lr-inspection-tablet.png'))
  const downloadPromise = page.waitForEvent('download')
  await page.locator('#download-evidence').click()
  const download = await downloadPromise
  const evidencePath = testInfo.outputPath('lr-evidence.json')
  await download.saveAs(evidencePath)
  const evidence = JSON.parse(readFileSync(evidencePath, 'utf8'))
  expect(evidence.model_sha256).toBe(MODEL_SHA256)
  verifySession(evidence.session)
  expect(evidence.decisions).toHaveLength(10)
  for (const decision of evidence.decisions) {
    const chosen = decision.candidates.find((row: any) => row.question_id === decision.selected_question_id)
    expect(chosen.distance).toBeLessThanOrEqual(Math.min(...decision.candidates.map((row: any) => row.distance)) + 1e-12)
    expect(chosen.p_correct).toBe(evidence.session.responses[String(decision.seq_num)].p_predicted)
  }
  await testInfo.attach('LR ten-question evidence', { path: evidencePath, contentType: 'application/json' })
  const verified = execFileSync(process.execPath,
    [fileURLToPath(new URL('../../scripts/verify-lr-evidence.mjs', import.meta.url)), evidencePath], { encoding: 'utf8' })
  expect(JSON.parse(verified).status).toBe('passed')
  expect(await database()).toEqual(before)
  expect(unexpected).toEqual([])
})

for (const first of ['A', 'B'] as const) {
  test(`built website → real Firebase adapter → Emulator: ${first} first, two complete nonoverlapping sessions`, async ({ page }, testInfo) => {
    const before = await database()
    const existing = new Set(Object.keys(before?.sessions ?? {}))
    await setup(page, false, first)
    await playSession(page, false, undefined, async () => { expect(await database()).toEqual(before) })
    await expect(page.locator('#finish-status')).toContainText('成功上傳')
    const between = await database()
    const firstSession: any = Object.entries(between.sessions).find(([id]) => !existing.has(id))![1]
    await page.locator('#next-session').click()
    await expect(page.locator('#tester')).toBeDisabled()
    await page.locator('#setup-form button[type=submit]').click()
    await playSession(page, false, undefined, async () => { expect(await database()).toEqual(between) })
    await expect(page.locator('#finish-status')).toContainText('成功上傳')
    await expect(page.locator('#lr-inspect')).toHaveCount(0)
    await expect(page.locator('#download-evidence')).toHaveCount(0)
    const after = await database()
    const added: any[] = Object.entries(after.sessions).filter(([id]) => !existing.has(id)).map(([, session]) => session)
    expect(added).toHaveLength(2)
    expect(firstSession.condition).toBe(first)
    expect(added[0].child_id).toBe(added[1].child_id)
    const b = added.find((session) => session.condition === 'B')
    const a = added.find((session) => session.condition === 'A')
    verifySession(b)
    expect(a.model_version ?? null).toBeNull()
    const idsA = new Set(Object.values(a.responses).filter(Boolean).map((row: any) => row.question_id))
    for (const row of Object.values(b.responses).filter(Boolean) as any[]) expect(idsA.has(row.question_id)).toBeFalsy()
    expect(typeof b.uploaded_at).toBe('number')
    const bId = Object.entries(after.sessions).find(([id, value]) => !existing.has(id) && (value as any).condition === 'B')![0]
    const aId = Object.entries(after.sessions).find(([id, value]) => !existing.has(id) && (value as any).condition === 'A')![0]
    const diagnostic = after.selection_diagnostics[bId]
    expect(diagnostic.session_id).toBe(bId)
    expect(after.selection_diagnostics[aId]).toBeUndefined()
    expect(Object.values(diagnostic.decisions).filter(Boolean)).toHaveLength(10)
    expect(diagnostic.decisions[1].history_count).toBe(0)
    expect(diagnostic.decisions[10].history_count).toBe(9)
    expect(await page.evaluate(() => Object.keys(localStorage).filter((key) => key.startsWith('shape-hunt:diagnostics:v1:pending:')))).toEqual([])
    const exportPath = testInfo.outputPath('firebase-root.json')
    writeFileSync(exportPath, JSON.stringify({ sessions: { [bId]: b, [aId]: a }, selection_diagnostics: { [bId]: diagnostic } }, null, 2))
    const report = JSON.parse(execFileSync(process.execPath,
      [fileURLToPath(new URL('../../scripts/diagnostics-report.mjs', import.meta.url)), exportPath, testInfo.outputPath('diagnostic-report')], { encoding: 'utf8' }))
    expect(report.verified_sessions).toBe(1)
    expect(report.decisions).toBe(10)
    expect(report.missing_diagnostics).toEqual([])
    await testInfo.attach('Firebase responses and diagnostics', { path: exportPath, contentType: 'application/json' })
  })
}

test('discard after a formal LR answer never uploads a session', async ({ page }) => {
  const before = await database()
  await setup(page, false, 'B')
  await page.locator('#try-practice').click()
  await answer(page, 0)
  await expect(page.locator('h1')).toContainText('第 1 題')
  await answer(page, 0)
  await expect(page.locator('h1')).toContainText('第 2 題')
  const zone = page.locator('#discard-zone')
  await zone.hover()
  await page.mouse.down()
  await expect(page.locator('#discard-dialog')).toBeVisible({ timeout: 6000 })
  await page.mouse.up()
  await page.locator('#discard-dialog button[value=discard]').click()
  await expect(page.locator('#setup-error')).toContainText('作廢')
  expect(await database()).toEqual(before)
  expect(await page.evaluate(() => Object.keys(localStorage).filter((key) => key.includes('draft:') || key.includes('pending:')))).toEqual([])
})
