export interface ItemParameters {
  difficulty: number
  optionCount: number
}

export interface Observation extends ItemParameters {
  correct: boolean
}

export interface Ability {
  theta: number
  se: number
}

export function probability(theta: number, { difficulty, optionCount }: ItemParameters): number {
  const guess = 1 / optionCount
  return guess + (1 - guess) / (1 + Math.exp(difficulty - theta))
}

export function information(theta: number, item: ItemParameters): number {
  const logistic = 1 / (1 + Math.exp(item.difficulty - theta))
  const derivative = (1 - 1 / item.optionCount) * logistic * (1 - logistic)
  const p = probability(theta, item)
  return derivative ** 2 / (p * (1 - p))
}

const grid = Array.from({ length: 161 }, (_, index) => (index - 80) / 10)

export function estimateAbility(history: readonly Observation[]): Ability {
  if (!history.length) return { theta: 0, se: 1 }

  const weights = grid.map((theta) => {
    const logWeight = history.reduce((log, observation) => {
      const p = probability(theta, observation)
      return log + (observation.correct ? Math.log(p) : Math.log1p(-p))
    }, -(theta ** 2) / 2)
    return Math.exp(logWeight)
  })
  const total = weights.reduce((sum, weight) => sum + weight, 0)
  const theta = grid.reduce((sum, point, index) => sum + point * weights[index], 0) / total
  const variance = grid.reduce((sum, point, index) => sum + (point - theta) ** 2 * weights[index], 0) / total
  return { theta, se: Math.sqrt(variance) }
}

export function selectMostInformative<T extends ItemParameters>(
  theta: number,
  candidates: readonly T[],
  random: () => number,
): T | undefined {
  const scored = candidates.map((item) => ({ item, score: information(theta, item) }))
  const best = Math.max(...scored.map(({ score }) => score))
  const tied = scored.filter(({ score }) => Math.abs(score - best) < 1e-12)
  return tied[Math.floor(random() * tied.length)]?.item
}
