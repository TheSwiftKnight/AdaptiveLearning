// Run only through `npm run test:integration` against the local RTDB emulator.
import assert from 'node:assert/strict'
import { readFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { build } from 'vite'
import { loadDeliveryModel, selectNext, SELECTION_POLICY, TARGET_PROBABILITY } from '../src/adaptive/lr.ts'
import { adaptivePool } from '../src/setup/plans.ts'

const output = mkdtempSync(join(tmpdir(), 'shape-hunt-firebase-'))
const namespace = 'demo-shape-hunt-default-rtdb'
const origin = 'http://127.0.0.1:9000'
const testRunPrefix = `lr-${Date.now()}-`
async function admin(path: string) {
  if (path.startsWith('sessions/')) path = path.replace('sessions/', `sessions/${testRunPrefix}`)
  const res = await fetch(`${origin}/${path}.json?ns=${namespace}`, { headers: { Authorization: 'Bearer owner' } })
  assert.equal(res.status, 200)
  return res.json()
}
try {
  await build({
    configFile: false, logLevel: 'error',
    define: Object.fromEntries(Object.entries({ DEV: true, VITE_USE_EMULATOR: 'true', VITE_FIREBASE_PROJECT_ID: namespace, VITE_FIREBASE_DATABASE_URL: `https://${namespace}.firebaseio.com` }).map(([key, value]) => [`import.meta.env.${key}`, JSON.stringify(value)])),
    build: { ssr: 'src/firebase/index.ts', outDir: output, rollupOptions: { output: { entryFileNames: 'firebase.mjs' } } },
  })
  // Keep Firebase resolvable from the project rather than the temporary bundle directory.
  const source = readFileSync(join(output, 'firebase.mjs'), 'utf8')
    .replaceAll('"firebase/app"', JSON.stringify(import.meta.resolve('firebase/app')))
    .replaceAll('"firebase/database"', JSON.stringify(import.meta.resolve('firebase/database')))
  const { writeFileSync } = await import('node:fs')
  writeFileSync(join(output, 'firebase.mjs'), source)
  const { uploadSession: uploadAdapter, ensureChild } = await import(pathToFileURL(join(output, 'firebase.mjs')).href)
  const uploadSession = (id: string, payload: any, testing: boolean) => uploadAdapter(testRunPrefix + id, payload, testing)
  const session = JSON.parse(readFileSync(new URL('../../data/synthetic/completed_session.json', import.meta.url), 'utf8'))
  session.child_id = 'K7F3QM'
  const bank = JSON.parse(readFileSync(new URL('../../content/question_bank.json', import.meta.url), 'utf8'))
  const plan = JSON.parse(readFileSync(new URL('../src/setup/question-plans.json', import.meta.url), 'utf8')).round1[0]
  session.bank_version = bank.bank_version
  for (const [index, id] of plan.entries()) {
    const item = bank.items.find((candidate: { item_id: string }) => candidate.item_id === id)
    Object.assign(session.responses[String(index + 1)], {
      question_id: id, question_difficulty: item.level, question_type: item.question_type,
      n_options: item.n_options, selected_option: 0, selected_option_id: item.options[0].option_id,
      is_correct: item.options[0].option_id === item.correct_option_id,
    })
  }
  const before = await admin('')
  await uploadSession('test-must-not-write', session, true)
  await ensureChild('K7F3QM', true)
  assert.deepEqual(await admin(''), before)
  await ensureChild('K7F3QM', false)
  assert.equal(typeof (await admin('children/K7F3QM')).created_at, 'number')
  await uploadSession('integration-complete', session, false)
  const stored = await admin('sessions/integration-complete')
  assert.equal(stored.child_id, session.child_id)
  const responses = stored.responses
  assert.ok(responses !== null && typeof responses === 'object')
  // RTDB can encode the numeric response keys as an array with an unused index 0.
  const keys = Object.keys(responses)
  if (Array.isArray(responses) && responses[0] === null) keys.shift()
  const expectedKeys = Array.from({ length: 10 }, (_, index) => String(index + 1))
  assert.deepEqual(keys, expectedKeys)
  for (const key of expectedKeys) {
    const response = responses[Number(key)]
    assert.equal(response?.seq_num, Number(key))
    assert.equal(response.n_options, 9)
  }
  assert.equal(typeof stored.uploaded_at, 'number')
  const predictor = await loadDeliveryModel(readFileSync(new URL('../../models/game-lr.json', import.meta.url), 'utf8'))
  const lrSession = { ...session, round: 2, condition: 'B', order_in_round2: 1,
    model_version: predictor.model_version, selection_policy: SELECTION_POLICY,
    target_probability: TARGET_PROBABILITY, responses: {} as Record<string, any> }
  const progress = { round: 2 as const, assignment: 0, seen: [] as string[], completed: [] }
  const history: any[] = []
  for (let seq = 1; seq <= 10; seq++) {
    const decision = selectNext(predictor, 60, history, adaptivePool(bank.items, progress), () => 0)
    const item = decision.selected.item
    const response = { seq_num: seq, question_id: item.item_id, question_difficulty: item.level,
      question_type: item.question_type, n_options: 9, selected_option: 0,
      selected_option_id: item.options[0].option_id, is_correct: item.options[0].option_id === item.correct_option_id,
      response_time: 2, audio_replays: 0, presented_at: Date.now(), p_predicted: decision.selected.p_correct }
    history.push(response); progress.seen.push(item.item_id); lrSession.responses[String(seq)] = response
  }
  lrSession.age_month = 60
  await uploadSession('integration-lr-complete', lrSession, false)
  const savedLR = await admin('sessions/integration-lr-complete')
  assert.equal(savedLR.model_version, predictor.model_version)
  assert.equal(savedLR.target_probability, 0.92)
  await uploadSession('integration-lr-legacy-80', { ...lrSession, selection_policy: 'lr-target-v1', target_probability: 0.8 }, false)
  await uploadSession('integration-lr-comparison-90', { ...lrSession, target_probability: 0.9 }, false)
  for (let seq = 1; seq <= 10; seq++) assert.equal(savedLR.responses[seq].p_predicted, lrSession.responses[String(seq)].p_predicted)
  for (const [name, patch] of Object.entries({ 'wrong-model': { model_version: 'mock' }, 'wrong-target': { target_probability: 0.5 }, 'wrong-condition': { condition: 'A' } })) {
    await assert.rejects(uploadSession(`integration-lr-${name}`, { ...lrSession, ...patch }, false))
  }
  await assert.rejects(uploadSession('integration-lr-v2-wrong-80', { ...lrSession, target_probability: 0.8 }, false))
  await assert.rejects(uploadSession('integration-lr-v1-wrong-92', { ...lrSession, selection_policy: 'lr-target-v1' }, false))
  const missingPolicy = structuredClone(lrSession) as any
  delete missingPolicy.selection_policy
  await assert.rejects(uploadSession('integration-lr-no-policy', missingPolicy, false))
  for (const value of [undefined, -0.1, 1.1, '0.8']) {
    const invalid = structuredClone(lrSession)
    if (value === undefined) delete invalid.responses['1'].p_predicted
    else invalid.responses['1'].p_predicted = value
    await assert.rejects(uploadSession(`integration-lr-bad-p-${String(value).replace('.', '-')}`, invalid, false))
  }
  const mockDiagnosis = structuredClone(lrSession)
  mockDiagnosis.responses['1'].theta_before = 0
  await assert.rejects(uploadSession('integration-lr-mock-theta', mockDiagnosis, false))
  await assert.rejects(uploadSession('integration-complete', session, false))
  await assert.rejects(uploadSession('integration-incomplete', { ...session, responses: {} }, false))
  const read = await fetch(`${origin}/sessions/${testRunPrefix}integration-complete.json?ns=${namespace}`)
  assert.equal(read.status, 401)
  const deleted = await fetch(`${origin}/sessions/${testRunPrefix}integration-complete.json?ns=${namespace}`, { method: 'DELETE' })
  assert.equal(deleted.status, 401)
  console.log('PASS: real Firebase adapter → local RTDB; LR ten-question predictions/version, rejected bad model/target/policy/probability/mock theta; server timestamp, test-mode no-op, deny reads/overwrites/deletes/incomplete sessions')
} finally {
  rmSync(output, { recursive: true, force: true })
}
process.exit(0)
