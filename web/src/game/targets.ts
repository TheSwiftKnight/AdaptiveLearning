import type { Features, Item, TargetRule } from '../types/index.ts'

// Fish have no legs or wings; undefined means the picture is not in this animal task.
export const animalTraits: Partial<Record<Features['shape'], { legs: number; wings: boolean }>> = {
  dog: { legs: 4, wings: false }, cat: { legs: 4, wings: false }, horse: { legs: 4, wings: false },
  duck: { legs: 2, wings: true }, chicken: { legs: 2, wings: true },
  fish: { legs: 0, wings: false }, butterfly: { legs: 6, wings: true },
}

export function matchesRule(features: Features, rule: TargetRule): boolean {
  if ('all' in rule) return rule.all.every((child) => matchesRule(features, child))
  if ('any' in rule) return rule.any.some((child) => matchesRule(features, child))
  const value = rule.feature === 'legs' || rule.feature === 'wings'
    ? animalTraits[features.shape]?.[rule.feature] : features[rule.feature]
  return value === rule.value
}

export function matchesTarget(features: Features, item: Item): boolean {
  return item.target_rule ? matchesRule(features, item.target_rule)
    : Object.entries(item.target_features).every(([key, value]) => features[key as keyof Features] === value)
}

export function asksAboutSize(item: Item): boolean {
  function includesSize(rule: TargetRule): boolean {
    if ('all' in rule) return rule.all.some(includesSize)
    if ('any' in rule) return rule.any.some(includesSize)
    return rule.feature === 'size'
  }
  return item.target_features.size !== undefined || (item.target_rule !== undefined && includesSize(item.target_rule))
}
