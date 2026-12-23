import assert from 'node:assert/strict'
import { pathToFileURL } from 'node:url'
import { readFileSync } from 'node:fs'
import { buildFeatures, loadDeliveryModel, verifyDeliveryBank, MODEL_SHA256, SELECTION_POLICY, TARGET_PROBABILITY } from '../src/adaptive/lr.ts'
import { adaptivePool } from '../src/setup/plans.ts'

const model = await loadDeliveryModel(readFileSync(new URL('../../models/game-lr.json', import.meta.url), 'utf8'))
const bankRaw = readFileSync(new URL('../../content/question_bank.json', import.meta.url), 'utf8')
await verifyDeliveryBank(bankRaw)
const { items } = JSON.parse(bankRaw)
export function verifyEvidence(evidence) {
  const { session, decisions, model_sha256, initial_seen } = evidence
  assert.equal(model_sha256, MODEL_SHA256)
  assert.equal(session.model_version, model.model_version)
  assert.equal(session.bank_version, model.bank_version)
  const target = session.target_probability
  assert.ok((session.selection_policy === 'lr-target-v1' && target === 0.8) ||
    (session.selection_policy === SELECTION_POLICY && [0.9, TARGET_PROBABILITY].includes(target)))
  assert.equal(session.condition, 'B')
  assert.equal(session.round, 2)
  assert.equal(decisions.length, 10)
  assert.equal(Object.values(session.responses).filter(Boolean).length, 10)
  assert.ok(Array.isArray(initial_seen))
  const seen = [...initial_seen]
  const history = []
  let maxDifference = 0
  for (let seq = 1; seq <= 10; seq++) {
    const decision = decisions[seq - 1]
    const response = session.responses[String(seq)]
    assert.equal(decision.seq_num, seq)
    assert.equal(response.seq_num, seq)
    assert.equal(decision.history_count, seq - 1)
    if (decision.target_probability !== undefined) assert.equal(decision.target_probability, target)
    const pool = adaptivePool(items, { round: 2, assignment: 0, seen, completed: [] })
    assert.deepEqual(decision.candidates.map((row) => row.question_id), pool.map((item) => item.item_id))
    let best = Infinity
    for (const [i, item] of pool.entries()) {
      const row = decision.candidates[i]
      const values = buildFeatures(session.age_month, history, item, seq)
      values.forEach((value, j) => value === null ? assert.equal(row.values[j], null)
        : assert.ok(Math.abs(value - row.values[j]) <= 1e-12))
      const p = model.predict(values)
      const delta = Math.abs(p - row.p_correct)
      maxDifference = Math.max(maxDifference, delta)
      assert.ok(delta <= 1e-12)
      assert.ok(Math.abs(row.distance - Math.abs(p - target)) <= 1e-12)
      best = Math.min(best, row.distance)
    }
    const chosen = decision.candidates.find((row) => row.question_id === decision.selected_question_id)
    assert.ok(chosen && Math.abs(chosen.distance - best) < 1e-12)
    assert.equal(response.question_id, chosen.question_id)
    assert.equal(response.p_predicted, chosen.p_correct)
    assert.equal(response.theta_before, undefined)
    const item = items.find((item) => item.item_id === response.question_id)
    assert.equal(response.question_difficulty, item.level)
    assert.equal(response.is_correct, response.selected_option_id === item.correct_option_id)
    assert.equal(response.selected_option_id, item.options[response.selected_option].option_id)
    seen.push(response.question_id)
    history.push(response)
  }
  return { status: 'passed', model_version: model.model_version,
    target_probability: target, questions: 10, max_abs_difference: maxDifference,
    max_selection_ms: Math.max(...decisions.map((row) => row.elapsed_ms)) }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  if (!process.argv[2]) throw new Error('Usage: node scripts/verify-lr-evidence.mjs <downloaded-evidence.json>')
  console.log(JSON.stringify(verifyEvidence(JSON.parse(readFileSync(process.argv[2], 'utf8'))), null, 2))
}
