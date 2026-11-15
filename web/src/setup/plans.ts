import plans from './question-plans.json' with { type: 'json' }
import type { ChildProgress } from '../session/local.ts'
import type { Condition, Item } from '../types/index.ts'

export function round2Order({ firstCondition, assignment }: ChildProgress): ['A', 'B'] | ['B', 'A'] {
  const first = firstCondition ?? (assignment % 2 === 0 ? 'A' : 'B')
  return first === 'A' ? ['A', 'B'] : ['B', 'A']
}

export function fixedPlan(items: readonly Item[], progress: ChildProgress, condition: 'R1' | 'A'): Item[] {
  const ids = condition === 'A' ? plans.conditionA : plans.round1[progress.assignment % plans.round1.length]
  const seen = new Set(progress.seen)
  const reserved = new Set(ids)
  const byId = new Map(items.map((item) => [item.item_id, item]))
  const used = new Set<string>()
  return ids.map((id) => {
    const original = byId.get(id)!
    const replacement = seen.has(id) && items.find((item) =>
      item.level === original.level && !reserved.has(item.item_id) &&
      !seen.has(item.item_id) && !used.has(item.item_id),
    )
    const item = replacement || original
    used.add(item.item_id)
    return item
  })
}

export function adaptivePool(items: readonly Item[], progress: ChildProgress): Item[] {
  const excluded = new Set([...plans.conditionA, ...progress.seen])
  return items.filter((item) => item.level > 0 && !excluded.has(item.item_id))
}

export function nextCondition(progress: ChildProgress): Condition | undefined {
  const order = progress.round === 1 ? ['R1'] as const : round2Order(progress)
  return order.find((condition) => !progress.completed.includes(condition))
}
