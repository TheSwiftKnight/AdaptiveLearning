import type { Item, Response } from '../types/index.ts'

export const MODEL_VERSION = 't8-eng-0ffe1852377afb88cbc2f718096bdc22cee263b8df616366cdd00e0c6e38554a'
export const MODEL_SHA256 = '3c3ff2deb7fbf1d632796ce0bc70e6174cdeff80a089cc268531a9510de0f2c7'
export const BANK_SHA256 = 'f7cfb149f03d3a00b3afddfd646d26610b2b0998bf4d2fc47d1d3ffbfd6bb5e4'
export const SELECTION_POLICY = 'lr-target-v2'
export const TARGET_PROBABILITY = 0.92

export function sessionTarget(testing: boolean, inspecting: boolean, requested: string | null): number {
  return testing && inspecting && requested === '0.9' ? 0.9 : TARGET_PROBABILITY
}
export const FEATURE_NAMES = [
  'age_month', 'question_difficulty', 'n_options', 'seq_num',
  'type_color', 'type_shape', 'type_size', 'type_hybrid', 'type_knowledge', 'type_logic',
  'history_count', 'historical_accuracy', 'recent_accuracy',
  'historical_mean_response_time', 'historical_mean_audio_replays',
] as const

interface Model {
  schema_version: string
  model_version: string
  bank_version: string
  positive_class: number
  ordered_feature_names: string[]
  coefficients: number[]
  imputer_statistics: number[]
  scaler_mean: number[]
  scaler_scale: number[]
  intercept: number
}

type PriorResponse = Pick<Response, 'seq_num' | 'question_id' | 'is_correct' | 'response_time' | 'audio_replays'>
export interface Prediction {
  item: Item
  values: (number | null)[]
  p_correct: number
  distance: number
}
export interface Decision {
  target_probability: number
  selected: Prediction
  candidates: Prediction[]
  history_count: number
  seq_num: number
  elapsed_ms: number
}

export function buildFeatures(age: number, history: readonly PriorResponse[], item: Item, seq: number,
  mode: 'sequential' | 'frozen_prefix' = 'sequential'): (number | null)[] {
  if (!Number.isInteger(age) || age < 24 || age > 96) throw new Error('Invalid age_month')
  if (!Number.isInteger(seq) || seq < 1 || seq > 10 || history.length >= seq ||
      (mode === 'sequential' && history.length !== seq - 1)) throw new Error('Invalid history prefix')
  if (item.level < 1 || item.level > 5 || item.question_type === 'practice' || item.n_options !== 9)
    throw new Error('Expected a formal nine-option question')
  const seen = new Set<string>()
  for (const [i, response] of history.entries()) {
    if (response.seq_num !== i + 1 || response.question_id === item.item_id || seen.has(response.question_id) ||
        typeof response.is_correct !== 'boolean' || !Number.isFinite(response.response_time) || response.response_time < 0 ||
        !Number.isInteger(response.audio_replays) || response.audio_replays < 0) throw new Error('Invalid prior response')
    seen.add(response.question_id)
  }
  const mean = (values: number[]) => values.reduce((sum, value) => sum + value / values.length, 0)
  const accuracy = (rows: readonly PriorResponse[]) => mean(rows.map((row) => Number(row.is_correct)))
  return [age, item.level, item.n_options, seq,
    ...['color', 'shape', 'size', 'hybrid', 'knowledge', 'logic'].map((name) => Number(item.question_type === name)),
    history.length,
    history.length ? accuracy(history) : null,
    history.length ? accuracy(history.slice(-3)) : null,
    history.length ? mean(history.map((row) => row.response_time)) : null,
    history.length ? mean(history.map((row) => row.audio_replays)) : null,
  ]
}

export function createPredictor(model: Model) {
  if (model.schema_version !== 'game-logistic-regression-v1' || model.model_version !== MODEL_VERSION ||
      model.bank_version !== 'prototype-0.5.0' || model.positive_class !== 1 ||
      JSON.stringify(model.ordered_feature_names) !== JSON.stringify(FEATURE_NAMES)) throw new Error('Model identity mismatch')
  for (const key of ['coefficients', 'imputer_statistics', 'scaler_mean', 'scaler_scale'] as const) {
    if (model[key].length !== 15 || !model[key].every(Number.isFinite)) throw new Error('Invalid model parameters')
  }
  if (!Number.isFinite(model.intercept) || model.scaler_scale.some((scale) => scale <= 0)) throw new Error('Invalid model scale')
  return {
    model_version: model.model_version,
    bank_version: model.bank_version,
    predict(values: readonly (number | null)[]) {
      if (values.length !== 15) throw new Error('Invalid feature dimension')
      let z = model.intercept
      values.forEach((entry, i) => {
        const value = entry === null ? model.imputer_statistics[i] : entry
        if (typeof value !== 'number' || !Number.isFinite(value)) throw new Error('Invalid feature value')
        z += (value - model.scaler_mean[i]) / model.scaler_scale[i] * model.coefficients[i]
      })
      if (!Number.isFinite(z)) throw new Error('Nonfinite model score')
      return z >= 0 ? 1 / (1 + Math.exp(-z)) : Math.exp(z) / (1 + Math.exp(z))
    },
  }
}
export type Predictor = ReturnType<typeof createPredictor>

/** Verify the exact delivered bytes, including in the built website. No fallback model. */
export async function loadDeliveryModel(raw: string): Promise<Predictor> {
  const hash = await sha256(raw)
  if (hash !== MODEL_SHA256) throw new Error('Delivered model SHA-256 mismatch')
  return createPredictor(JSON.parse(raw))
}

async function sha256(raw: string) {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(raw))
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('')
}

export async function verifyDeliveryBank(raw: string) {
  // Git checkouts can use CRLF; the delivered bank uses LF.
  if (await sha256(raw.replaceAll('\r\n', '\n')) !== BANK_SHA256) throw new Error('Delivered question bank mismatch')
}

export function chooseClosest(candidates: readonly Prediction[], random: () => number): Prediction {
  if (!candidates.length) throw new Error('No eligible questions')
  const best = Math.min(...candidates.map((row) => row.distance))
  const tied = candidates.filter((row) => Math.abs(row.distance - best) < 1e-12)
  const draw = random()
  if (!Number.isFinite(draw) || draw < 0 || draw >= 1) throw new Error('Invalid random draw')
  return tied[Math.floor(draw * tied.length)]
}

export function selectNext(predictor: Predictor, age: number, history: readonly PriorResponse[],
  items: readonly Item[], random: () => number, target = TARGET_PROBABILITY): Decision {
  const started = performance.now()
  if (!Number.isFinite(target) || target <= 0 || target >= 1) throw new Error('Invalid target probability')
  const candidates = items.map((item) => {
    const values = buildFeatures(age, history, item, history.length + 1)
    const p_correct = predictor.predict(values)
    return { item, values, p_correct, distance: Math.abs(p_correct - target) }
  })
  const selected = chooseClosest(candidates, random)
  return { selected, candidates, target_probability: target, history_count: history.length, seq_num: history.length + 1, elapsed_ms: performance.now() - started }
}
