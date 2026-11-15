import { readFileSync, writeFileSync } from 'node:fs'
import type { Item } from '../src/types/index.ts'

const bank: { bank_version: string; items: Item[] } = JSON.parse(
  readFileSync(new URL('../../content/question_bank.json', import.meta.url), 'utf8'),
)
const levels = [1, 2, 3, 4, 5, 6]
const pools = levels.map((level) => bank.items.filter((item) => item.level === level && !item.is_anchor))
const anchors = bank.items.filter((item) => item.is_anchor)
const cursors = levels.map(() => 0)
const round1 = Array.from({ length: 140 }, (_, index) => {
  const items = [...anchors]
  const extra = Array.from({ length: 2 + anchors.length }, (_, offset) => levels[(index + offset) % levels.length])
  for (const level of [...levels, ...extra].slice(0, 10 - anchors.length)) {
    const pool = pools[level - 1]
    items.push(pool[cursors[level - 1]++ % pool.length])
  }
  return items.sort((a, b) => a.level - b.level).map((item) => item.item_id)
})
const conditionA = [1, 2, 3, 1, 3, 4, 5, 6, 4, 6].map((level, index) => pools[level - 1][index % 9].item_id)
writeFileSync(new URL('../src/setup/question-plans.json', import.meta.url),
  JSON.stringify({ bank_version: bank.bank_version, round1, conditionA }, null, 2) + '\n')
