// Run only through `npm run test:integration` against the local RTDB emulator.
import assert from 'node:assert/strict'
import { readFileSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { build } from 'vite'

const output = mkdtempSync(join(tmpdir(), 'shape-hunt-firebase-'))
const namespace = 'demo-shape-hunt-default-rtdb'
const origin = 'http://127.0.0.1:9000'
async function admin(path: string) {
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
  const { uploadSession, ensureChild } = await import(pathToFileURL(join(output, 'firebase.mjs')).href)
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
  await assert.rejects(uploadSession('integration-complete', session, false))
  await assert.rejects(uploadSession('integration-incomplete', { ...session, responses: {} }, false))
  const read = await fetch(`${origin}/sessions/integration-complete.json?ns=${namespace}`)
  assert.equal(read.status, 401)
  const deleted = await fetch(`${origin}/sessions/integration-complete.json?ns=${namespace}`, { method: 'DELETE' })
  assert.equal(deleted.status, 401)
  console.log('PASS: real Firebase adapter → local RTDB; server timestamp, 10 responses, test-mode no-op, deny reads/overwrites/deletes/incomplete sessions')
} finally {
  rmSync(output, { recursive: true, force: true })
}
process.exit(0)
