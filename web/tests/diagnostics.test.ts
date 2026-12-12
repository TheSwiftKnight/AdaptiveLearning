import assert from 'node:assert/strict'
import { test } from 'node:test'
import { readFileSync } from 'node:fs'
import { buildDiagnostics } from '../src/adaptive/diagnostics.ts'
import { createDiagnosticsStore } from '../src/session/diagnostics.ts'
import { loadDeliveryModel, selectNext, MODEL_SHA256, SELECTION_POLICY } from '../src/adaptive/lr.ts'
import { decisionEvidence } from '../src/adaptive/inspect.ts'
import { adaptivePool } from '../src/setup/plans.ts'
import { makeReport, verifyDiagnostics } from '../scripts/diagnostics-report.mjs'
import type { CompletedSession, Response } from '../src/types/index.ts'

const bank = JSON.parse(readFileSync(new URL('../../content/question_bank.json', import.meta.url), 'utf8'))
const predictor = await loadDeliveryModel(readFileSync(new URL('../../models/game-lr.json', import.meta.url), 'utf8'))
export function fixture(id = 'diagnostics-unit') {
  const session: CompletedSession = { child_id: 'K7F3QM', age_month: 60, round: 2, condition: 'B',
    order_in_round2: 1, started_at: 100, ended_at: 200, bank_version: bank.bank_version,
    model_version: predictor.model_version, selection_policy: SELECTION_POLICY,
    target_probability: 0.92, app_version: 'fixture', device: 'fixture', responses: {} }
  const history: Response[] = [], decisions: ReturnType<typeof decisionEvidence>[] = []
  const progress = { round: 2 as const, assignment: 0, seen: [] as string[], completed: [] }
  for (let seq = 1; seq <= 10; seq++) {
    const decision = selectNext(predictor, 60, history, adaptivePool(bank.items, progress), () => 0)
    const item = decision.selected.item
    decisions.push(decisionEvidence(decision))
    const index = seq % 9
    const response: Response = { seq_num: seq, question_id: item.item_id, question_difficulty: item.level,
      question_type: item.question_type, n_options: 9, selected_option: index, selected_option_id: item.options[index].option_id,
      is_correct: item.options[index].option_id === item.correct_option_id, response_time: seq % 3 + 0.5,
      audio_replays: 0, presented_at: 100 + seq, p_predicted: decision.selected.p_correct }
    history.push(response); progress.seen.push(item.item_id); session.responses[String(seq)] = response
  }
  return { session, diagnostic: buildDiagnostics(id, session, [], decisions), decisions }
}

function memoryStorage() {
  const data = new Map<string, string>()
  return { get length() { return data.size }, key: (i: number) => [...data.keys()][i] ?? null,
    getItem: (key: string) => data.get(key) ?? null, setItem: (key: string, value: string) => { data.set(key, value) },
    removeItem: (key: string) => { data.delete(key) } }
}

test('diagnostic Firebase round-trip preserves missing inputs and replays every candidate; reports do not alter sessions', () => {
  const { session, diagnostic, decisions } = fixture()
  const original = structuredClone(session)
  assert.equal(diagnostic.model_sha256, MODEL_SHA256)
  const first = Object.values(diagnostic.decisions['1'].candidates)[0]
  assert.deepEqual(first.values.slice(11), ['missing', 'missing', 'missing', 'missing'])
  // RTDB drops empty arrays and can return numerically keyed objects.
  const stored: any = structuredClone(diagnostic)
  delete stored.initial_seen.question_ids
  stored.feature_names = Object.fromEntries(stored.feature_names.map((name: string, i: number) => [String(i), name]))
  stored.uploaded_at = 300
  const verified = verifyDiagnostics('diagnostics-unit', session, stored)
  assert.equal(verified.verification.questions, 10)
  assert.deepEqual(verified.evidence.decisions[0].candidates[0].values, decisions[0].candidates[0].values)
  const report = makeReport({ sessions: { 'diagnostics-unit': session, legacy: session }, selection_diagnostics: { 'diagnostics-unit': stored } })
  assert.equal(report.summary.length, 10)
  assert.equal(report.candidates.length, decisions.reduce((count, row) => count + row.candidates.length, 0))
  assert.equal(report.candidates.filter((row: any) => row.selected).length, 10)
  assert.deepEqual(report.missing, ['legacy'])
  assert.deepEqual(session, original)
  const changed = structuredClone(stored)
  Object.values(changed.decisions['2'].candidates).forEach((candidate: any) => { candidate.p_correct = 0.5 })
  assert.throws(() => verifyDiagnostics('diagnostics-unit', session, changed))
  delete changed.decisions['10']
  assert.throws(() => verifyDiagnostics('diagnostics-unit', session, changed))
  assert.throws(() => buildDiagnostics('x', session, [], decisions.slice(0, 9)), /Incomplete/)
})

test('diagnostics require uploaded responses; failure survives reload and retry never touches response/Sheet transports', async () => {
  const storage = memoryStorage(), { diagnostic } = fixture('retry')
  let uploaded = false, calls = 0
  const send = async () => { calls++; if (calls === 1) throw new Error('offline') }
  const queue = createDiagnosticsStore(false, storage, () => uploaded, send)
  queue.enqueue('retry', diagnostic)
  await assert.rejects(queue.upload('retry'), /Responses/)
  assert.equal(calls, 0)
  uploaded = true
  await assert.rejects(queue.upload('retry'), /offline/)
  const reloaded = createDiagnosticsStore(false, storage, () => uploaded, send)
  assert.deepEqual(reloaded.pendingIds(), ['retry'])
  await reloaded.upload('retry')
  assert.equal(calls, 2)
  assert.deepEqual(reloaded.pendingIds(), [])
  const testing = createDiagnosticsStore(true, storage, () => true, send)
  testing.enqueue('retry', diagnostic); await testing.upload('retry')
  assert.equal(storage.length, 0); assert.equal(calls, 2)
})

test('timed-out and simultaneous retries share the existing diagnostic write', async () => {
  const storage = memoryStorage(), { diagnostic } = fixture('timeout')
  let resolve!: () => void, calls = 0
  const queue = createDiagnosticsStore(false, storage, () => true, async () => {
    calls++; await new Promise<void>((done) => { resolve = done })
  }, 10)
  queue.enqueue('timeout', diagnostic)
  await assert.rejects(queue.upload('timeout'), /逾時/)
  const retry = queue.upload('timeout')
  resolve(); await retry
  assert.equal(calls, 1)
  assert.deepEqual(queue.pendingIds(), [])
})
