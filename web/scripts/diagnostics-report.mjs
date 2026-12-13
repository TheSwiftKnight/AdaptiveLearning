import assert from 'node:assert/strict'
import { existsSync, readFileSync, mkdirSync, writeFileSync } from 'node:fs'
import { resolve, join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { verifyEvidence } from './verify-lr-evidence.mjs'
import { BANK_SHA256, FEATURE_NAMES, MODEL_SHA256 } from '../src/adaptive/lr.ts'

const items = JSON.parse(readFileSync(new URL('../../content/question_bank.json', import.meta.url), 'utf8')).items
const numbered = (node) => Object.keys(node ?? {}).sort((a, b) => Number(a) - Number(b)).map((key) => node[key])

/** Decode Firebase arrays/objects without losing missing feature positions. */
export function verifyDiagnostics(id, session, diagnostic) {
  assert.equal(diagnostic.schema_version, 'selection-diagnostics-v1')
  assert.equal(diagnostic.session_id, id)
  assert.equal(diagnostic.bank_sha256, BANK_SHA256)
  assert.equal(diagnostic.model_sha256, MODEL_SHA256)
  assert.equal(diagnostic.model_version, session.model_version)
  assert.equal(diagnostic.bank_version, session.bank_version)
  assert.equal(diagnostic.selection_policy, session.selection_policy)
  assert.equal(diagnostic.target_probability, session.target_probability)
  assert.equal(diagnostic.completed_at, session.ended_at)
  assert.equal(typeof diagnostic.uploaded_at, 'number')
  assert.deepEqual(numbered(diagnostic.feature_names), [...FEATURE_NAMES])
  const initialSeen = numbered(diagnostic.initial_seen.question_ids)
  assert.equal(initialSeen.length, diagnostic.initial_seen.count)
  assert.equal(new Set(initialSeen).size, initialSeen.length)
  assert.ok(initialSeen.every((id) => items.some((item) => item.item_id === id)))
  assert.deepEqual(Object.keys(diagnostic.decisions).filter((key) => diagnostic.decisions[key] !== null).sort((a, b) => Number(a) - Number(b)),
    Array.from({ length: 10 }, (_, i) => String(i + 1)))
  const decisions = numbered(diagnostic.decisions).filter(Boolean).map((row) => {
    assert.ok(Number.isFinite(row.elapsed_ms) && row.elapsed_ms >= 0)
    const entries = Object.entries(row.candidates)
    assert.equal(entries.filter(([, candidate]) => candidate.selected === true).length, 1)
    const candidates = items.filter((item) => row.candidates[item.item_id]).map((item) => {
      const candidate = row.candidates[item.item_id]
      assert.equal(candidate.level, item.level)
      assert.equal(candidate.selected, item.item_id === row.selected_question_id)
      const values = numbered(candidate.values)
      assert.equal(values.length, 15)
      assert.ok(values.every((value, index) => Number.isFinite(value) || (index >= 11 && value === 'missing')))
      return { question_id: item.item_id, level: candidate.level, p_correct: candidate.p_correct,
        distance: candidate.distance, values: values.map((value) => value === 'missing' ? null : value) }
    })
    assert.equal(candidates.length, entries.length)
    return { seq_num: row.seq_num, history_count: row.history_count, elapsed_ms: row.elapsed_ms,
      selected_question_id: row.selected_question_id, target_probability: diagnostic.target_probability, candidates }
  })
  const evidence = { session, decisions, initial_seen: initialSeen, model_sha256: diagnostic.model_sha256 }
  return { evidence, verification: verifyEvidence(evidence) }
}

export function makeReport(root) {
  assert.ok(root.sessions && typeof root.sessions === 'object', 'Export the database root containing sessions')
  const summary = [], candidates = [], missing = [], checks = []
  for (const id of Object.keys(root.selection_diagnostics ?? {})) {
    assert.ok(root.sessions[id], `Orphan diagnostics: ${id}`)
    const { evidence, verification } = verifyDiagnostics(id, root.sessions[id], root.selection_diagnostics[id])
    checks.push({ session_id: id, ...verification })
    for (const decision of evidence.decisions) {
      const response = evidence.session.responses[String(decision.seq_num)]
      const previous = evidence.session.responses[String(decision.seq_num - 1)]
      const chosen = decision.candidates.find((row) => row.question_id === decision.selected_question_id)
      summary.push({ session_id: id, seq_num: decision.seq_num, previous_correct: previous?.is_correct ?? '',
        previous_level: previous?.question_difficulty ?? '', question_id: chosen.question_id, level: chosen.level,
        p_correct: chosen.p_correct, target_probability: evidence.session.target_probability,
        distance: chosen.distance, is_correct: response.is_correct, response_time: response.response_time,
        candidate_count: decision.candidates.length, elapsed_ms: decision.elapsed_ms })
      for (const candidate of decision.candidates) candidates.push({ session_id: id, seq_num: decision.seq_num,
        question_id: candidate.question_id, level: candidate.level, p_correct: candidate.p_correct,
        target_probability: evidence.session.target_probability, distance: candidate.distance,
        selected: candidate.question_id === chosen.question_id,
        ...Object.fromEntries(FEATURE_NAMES.map((name, i) => [`feature_${name}`, candidate.values[i] ?? 'missing'])) })
    }
  }
  for (const [id, session] of Object.entries(root.sessions))
    if (session.condition === 'B' && session.selection_policy && !root.selection_diagnostics?.[id]) missing.push(id)
  return { summary, candidates, checks, missing }
}

const csv = (rows) => rows.length ? '\uFEFF' + [Object.keys(rows[0]), ...rows.map((row) => Object.values(row))]
  .map((row) => row.map((value) => '"' + String(value).replaceAll('"', '""') + '"').join(',')).join('\r\n') + '\r\n' : '\uFEFF'

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  if (!process.argv[2] || !process.argv[3]) throw new Error('Usage: node scripts/diagnostics-report.mjs <root-export.json> <new-output-directory>')
  const root = JSON.parse(readFileSync(process.argv[2], 'utf8').replace(/^\uFEFF/, ''))
  const report = makeReport(root)
  const output = resolve(process.argv[3])
  assert.ok(!existsSync(output), 'Output directory must be new; existing reports are never overwritten')
  mkdirSync(output)
  writeFileSync(join(output, 'selection-summary.csv'), csv(report.summary))
  writeFileSync(join(output, 'selection-candidates.csv'), csv(report.candidates))
  writeFileSync(join(output, 'sessions.json'), JSON.stringify({ sessions: root.sessions, ...(root.children ? { children: root.children } : {}) }, null, 2))
  const result = { status: 'passed', verified_sessions: report.checks.length, decisions: report.summary.length,
    candidate_rows: report.candidates.length, missing_diagnostics: report.missing, checks: report.checks }
  writeFileSync(join(output, 'verification.json'), JSON.stringify(result, null, 2))
  console.log(JSON.stringify({ ...result, output }, null, 2))
}
