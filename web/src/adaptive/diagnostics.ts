import { BANK_SHA256, FEATURE_NAMES, MODEL_SHA256 } from './lr.ts'
export type { SelectionDiagnostics } from '../types/index.ts'
import type { decisionEvidence } from './inspect.ts'
import type { CompletedSession, SelectionDiagnostics } from '../types/index.ts'

export function buildDiagnostics(id: string, session: CompletedSession, initialSeen: readonly string[],
  evidence: readonly ReturnType<typeof decisionEvidence>[]): SelectionDiagnostics {
  if (session.condition !== 'B' || Object.keys(session.responses).length !== 10 || evidence.length !== 10 ||
      !session.model_version || !session.selection_policy || !session.target_probability)
    throw new Error('Incomplete LR diagnostics')
  const decisions: SelectionDiagnostics['decisions'] = {}
  evidence.forEach((row, index) => {
    const seq = index + 1
    const response = session.responses[String(seq)]
    const chosen = row.candidates.find((candidate) => candidate.question_id === row.selected_question_id)
    if (row.seq_num !== seq || row.history_count !== index || row.target_probability !== session.target_probability ||
        !chosen || chosen.question_id !== response.question_id || chosen.p_correct !== response.p_predicted)
      throw new Error('Decision/response mismatch')
    decisions[String(seq)] = {
      seq_num: seq, history_count: index, elapsed_ms: row.elapsed_ms,
      selected_question_id: row.selected_question_id,
      candidates: Object.fromEntries(row.candidates.map((candidate) => [candidate.question_id, {
        level: candidate.level, p_correct: candidate.p_correct, distance: candidate.distance,
        selected: candidate.question_id === row.selected_question_id,
        values: candidate.values.map((value) => value === null ? 'missing' as const : value),
      }])),
    }
  })
  return {
    schema_version: 'selection-diagnostics-v1', session_id: id,
    model_version: session.model_version, model_sha256: MODEL_SHA256,
    bank_version: session.bank_version, bank_sha256: BANK_SHA256,
    selection_policy: session.selection_policy, target_probability: session.target_probability,
    completed_at: session.ended_at, feature_names: [...FEATURE_NAMES],
    initial_seen: { count: initialSeen.length, question_ids: [...initialSeen] }, decisions,
  }
}
