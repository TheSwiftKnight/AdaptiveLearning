export const geometricShapes = ['circle', 'square', 'triangle', 'star', 'heart'] as const
export const everydayShapes = ['rabbit', 'watering_can', 'fish', 'umbrella', 'dog', 'cat', 'horse', 'duck', 'chicken', 'butterfly'] as const

export interface Features {
  color: 'red' | 'blue' | 'yellow' | 'green'
  shape: typeof geometricShapes[number] | typeof everydayShapes[number]
  size: 'small' | 'medium' | 'large'
}

export interface Option {
  option_id: string
  features: Features
}

export type TargetRule =
  | { [K in keyof Features]: { feature: K; value: Features[K] } }[keyof Features]
  | { feature: 'legs'; value: number }
  | { feature: 'wings'; value: boolean }
  | { all: TargetRule[] }
  | { any: TargetRule[] }

export interface Item {
  item_id: string
  level: number
  question_type: 'practice' | 'color' | 'size' | 'shape' | 'hybrid' | 'knowledge' | 'logic'
  prompt_text: string
  audio_ref: string
  target_features: Partial<Features>
  target_rule?: TargetRule
  options: Option[]
  correct_option_id: string
  n_options: number
  is_anchor: boolean
}

export type Condition = 'R1' | 'A' | 'B'

export interface Setup {
  child_id: string
  age_month: number
  round: 1 | 2
  condition: Condition
  order_in_round2: 1 | 2 | null
}

export interface Response {
  seq_num: number
  question_id: string
  question_difficulty: number
  question_type: Exclude<Item['question_type'], 'practice'>
  n_options: number
  selected_option: number
  selected_option_id: string
  is_correct: boolean
  response_time: number
  audio_replays: number
  presented_at: number
  theta_before?: number
  se_before?: number
  p_predicted?: number
  theta_after?: number
  se_after?: number
}

export interface SessionDraft extends Setup {
  started_at: number
  bank_version: string
  model_version: string | null
  selection_policy?: 'lr-target-v1' | 'lr-target-v2'
  target_probability?: number
  app_version: string
  device: string
  responses: Record<string, Response>
}

export interface CompletedSession extends SessionDraft {
  ended_at: number
}

export interface SelectionDiagnostics {
  schema_version: 'selection-diagnostics-v1'
  session_id: string
  model_version: string
  model_sha256: string
  bank_version: string
  bank_sha256: string
  selection_policy: string
  target_probability: number
  completed_at: number
  feature_names: string[]
  initial_seen: { count: number; question_ids: string[] }
  decisions: Record<string, {
    seq_num: number
    history_count: number
    elapsed_ms: number
    selected_question_id: string
    candidates: Record<string, {
      level: number
      p_correct: number
      distance: number
      selected: boolean
      values: (number | 'missing')[]
    }>
  }>
}
