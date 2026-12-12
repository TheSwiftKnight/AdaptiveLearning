import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { test } from 'node:test'
import { buildFeatures, createPredictor, loadDeliveryModel, verifyDeliveryBank, MODEL_SHA256, MODEL_VERSION, selectNext, sessionTarget, TARGET_PROBABILITY } from '../src/adaptive/lr.ts'
import { inspectView } from '../src/adaptive/inspect.ts'
import { adaptivePool, fixedPlan } from '../src/setup/plans.ts'
import type { Item, Response } from '../src/types/index.ts'

const raw = readFileSync(new URL('../../models/game-lr.json', import.meta.url), 'utf8')
const model = JSON.parse(raw)
const predictor = await loadDeliveryModel(raw)
const bank = JSON.parse(readFileSync(new URL('../../content/question_bank.json', import.meta.url), 'utf8'))
const items: Item[] = bank.items
const vectors = JSON.parse(readFileSync(new URL('./fixtures/final-lr/vectors.json', import.meta.url), 'utf8'))
const receipt = JSON.parse(readFileSync(new URL('./fixtures/final-lr/delivery-receipt.json', import.meta.url), 'utf8'))
const manifest = JSON.parse(readFileSync(new URL('./fixtures/final-lr/handoff-manifest.json', import.meta.url), 'utf8'))

test('exact delivered model bytes, receipt, manifest and vector identity agree; tampering fails closed', async () => {
  assert.equal(receipt.files['game-lr.json'], MODEL_SHA256)
  assert.equal(manifest.files['game-lr.json'], MODEL_SHA256)
  const vectorRaw = readFileSync(new URL('./fixtures/final-lr/vectors.json', import.meta.url), 'utf8')
  const vectorHash = createHash('sha256').update(vectorRaw.replaceAll('\r\n', '\n')).digest('hex')
  assert.equal(vectorHash, receipt.files['vectors.json'])
  assert.equal(vectorHash, manifest.files['vectors.json'])
  for (const version of [model.model_version, receipt.model_version, manifest.model_version, vectors.bundle.model_version])
    assert.equal(version, MODEL_VERSION)
  assert.equal(predictor.bank_version, bank.bank_version)
  await assert.rejects(loadDeliveryModel(raw + ' '), /SHA-256/)
  const bankRaw = readFileSync(new URL('../../content/question_bank.json', import.meta.url), 'utf8')
  await verifyDeliveryBank(bankRaw)
  await assert.rejects(verifyDeliveryBank(bankRaw.replace('prototype-0.5.0', 'prototype-0.5.1')), /bank mismatch/)
  assert.throws(() => createPredictor({ ...model, model_version: 'mock' }), /identity/)
})

for (const [name, entry] of Object.entries(vectors.cases) as [string, any][]) {
  test(`Python parity from raw request → bank-derived correctness → features → LR: ${name}`, () => {
    const request = entry.request
    const history = request.response_history.map((row: any) => ({
      ...row,
      is_correct: row.selected_option_id === items.find((item) => item.item_id === row.question_id)!.correct_option_id,
    }))
    const predictions = entry.expected_by_model.logistic_regression.predictions
    for (const [i, id] of request.candidate_question_ids.entries()) {
      const item = items.find((item) => item.item_id === id)!
      const values = buildFeatures(request.child_profile.age_month, history, item, request.seq_num, request.mode)
      const expected = entry.inputs_by_model.logistic_regression[i]
      assert.equal(expected.question_id, id)
      values.forEach((value, j) => expected.values[j] === null
        ? assert.equal(value, null)
        : assert.ok(value !== null && Math.abs(value - expected.values[j]) <= 1e-12, `${id}/${j}`))
      assert.equal(predictions[i].question_id, id)
      assert.ok(Math.abs(predictor.predict(values) - predictions[i].p_correct) <= 1e-12)
    }
  })
}

test('features preserve zero; empty histories impute; invalid/future/practice history is rejected', () => {
  const item = items.find((item) => item.level === 2)!
  assert.deepEqual(buildFeatures(60, [], item, 1).slice(10), [0, null, null, null, null])
  const history = [{ seq_num: 1, question_id: 'other', is_correct: false, response_time: 0, audio_replays: 0 }]
  assert.deepEqual(buildFeatures(60, history, item, 2).slice(10), [1, 0, 0, 0, 0])
  assert.throws(() => buildFeatures(60, history, item, 1))
  assert.throws(() => buildFeatures(60, [], item, 2))
  assert.throws(() => buildFeatures(60, [], items.find((item) => item.level === 0)!, 1))
  assert.throws(() => predictor.predict(Array(15).fill(undefined)))
  assert.throws(() => selectNext(predictor, 60, [], [], () => 0))
})

test('92% default and 90% comparison are isolated to explicit test inspection; labels match the actual target', () => {
  assert.equal(TARGET_PROBABILITY, 0.92)
  assert.equal(sessionTarget(true, true, '0.9'), 0.9)
  for (const [testing, inspecting, requested] of [[false, true, '0.9'], [true, false, '0.9'], [true, true, '0.8'], [true, true, null]] as const)
    assert.equal(sessionTarget(testing, inspecting, requested), 0.92)
  const progress = { round: 2 as const, assignment: 0, seen: [], completed: [] }
  for (const target of [0.9, 0.92]) {
    const decision = selectNext(predictor, 60, [], adaptivePool(items, progress), () => 0, target)
    assert.equal(decision.target_probability, target)
    assert.match(inspectView(decision), new RegExp(`距離 ${target * 100}%`))
    assert.ok(Math.abs(decision.selected.distance - Math.abs(decision.selected.p_correct - target)) < 1e-12)
  }
})

test('actual delivered model determines selection; target/history alter rankings; ties are reproducible', () => {
  const progress = { round: 2 as const, assignment: 0, seen: [], completed: [] }
  const pool = adaptivePool(items, progress)
  const initial = selectNext(predictor, 60, [], pool, () => 0)
  assert.equal(initial.selected.distance, Math.min(...initial.candidates.map((row) => row.distance)))
  const easier = selectNext(predictor, 60, [], pool, () => 0, 0.99)
  assert.notEqual(initial.selected.item.item_id, easier.selected.item.item_id)
  const history = [{ seq_num: 1, question_id: initial.selected.item.item_id, is_correct: false, response_time: 8, audio_replays: 2 }]
  const after = selectNext(predictor, 60, history, pool.filter((item) => item.item_id !== history[0].question_id), () => 0)
  const common = after.selected.item.item_id
  assert.notEqual(after.selected.p_correct, initial.candidates.find((row) => row.item.item_id === common)!.p_correct)
  const a = { ...pool[0], item_id: 'tie-a' }; const b = { ...pool[0], item_id: 'tie-b' }
  assert.equal(selectNext(predictor, 60, [], [a, b], () => 0).selected.item.item_id, 'tie-a')
  assert.equal(selectNext(predictor, 60, [], [a, b], () => 0.999).selected.item.item_id, 'tie-b')
})

test('both Round 2 orders finish ten LR questions without A/B overlap; a new session resets history', () => {
  for (const firstCondition of ['A', 'B'] as const) {
    const progress = { round: 2 as const, assignment: 0, firstCondition, seen: [] as string[], completed: [] }
    const plan = fixedPlan(items, progress, 'A')
    if (firstCondition === 'A') progress.seen.push(...plan.map((item) => item.item_id))
    const history: Response[] = []
    for (let seq = 1; seq <= 10; seq++) {
      const decision = selectNext(predictor, 60, history, adaptivePool(items, progress), () => 0)
      const row = decision.selected; const item = row.item
      assert.equal(decision.history_count, seq - 1)
      assert.ok(!progress.seen.includes(item.item_id))
      assert.ok(!plan.some((fixed) => fixed.item_id === item.item_id))
      progress.seen.push(item.item_id)
      history.push({ seq_num: seq, question_id: item.item_id, question_difficulty: item.level,
        question_type: item.question_type as Response['question_type'], n_options: 9,
        selected_option: 0, selected_option_id: item.options[0].option_id,
        is_correct: seq % 3 !== 0, response_time: seq / 2, audio_replays: 0, presented_at: seq,
        p_predicted: row.p_correct })
    }
    if (firstCondition === 'B') assert.deepEqual(fixedPlan(items, progress, 'A').map((item) => item.item_id), plan.map((item) => item.item_id))
    assert.equal(selectNext(predictor, 60, [], adaptivePool(items, progress), () => 0).history_count, 0)
  }
})
