import { readFileSync, existsSync, statSync } from 'node:fs'
import assert from 'node:assert/strict'
import { everydayShapes, geometricShapes, type Item } from '../src/types/index.ts'

const content = new URL('../../content/', import.meta.url)
const bank: { bank_version: string; items: Item[] } = JSON.parse(readFileSync(new URL('question_bank.json', content), 'utf8'))
const plans = JSON.parse(readFileSync(new URL('../src/setup/question-plans.json', import.meta.url), 'utf8'))
const model = JSON.parse(readFileSync(new URL('../../models/item_params_mock_v1.json', import.meta.url), 'utf8'))
const allowed = {
  color: ['red', 'blue', 'yellow', 'green'],
  shape: [...geometricShapes, ...everydayShapes],
  size: ['small', 'medium', 'large'],
}
const expectedTypes = [['practice'], ...Array.from({ length: 5 }, () => ['color', 'size', 'shape'])]
const targetKeys = { practice: ['shape'], color: ['color'], size: ['size'], shape: ['shape'], hybrid: ['color', 'shape'] }
const ids = new Map<string, Item>()
const prompts = new Map<string, string>()
assert.ok(bank.bank_version)
for (const item of bank.items) {
  const id = item.item_id
  assert.ok(typeof id === 'string' && id && !ids.has(id), `重複或無效的題號 ${id}`)
  ids.set(id, item)
  assert.ok(expectedTypes[item.level]?.includes(item.question_type), id)
  assert.equal(item.n_options, [1, 3, 6, 3, 9, 9][item.level], id)
  assert.equal(item.options.length, item.n_options, id)
  assert.equal(typeof item.is_anchor, 'boolean', id)
  assert.ok(!item.is_anchor || item.level > 0, id)
  assert.deepEqual(Object.keys(item.target_features).sort(), targetKeys[item.question_type], id)
  assert.equal(new Set(item.options.map((option) => option.option_id)).size, item.n_options, id)
  for (const option of item.options) {
    assert.ok(typeof option.option_id === 'string' && option.option_id, id)
    assert.deepEqual(Object.keys(option.features).sort(), Object.keys(allowed).sort(), id)
    for (const key of Object.keys(allowed) as (keyof typeof allowed)[]) {
      assert.ok(allowed[key].includes(option.features[key]), id)
    }
  }
  const varying = Object.keys(allowed).filter((key) => new Set(item.options.map(({ features }) => features[key as keyof typeof allowed])).size > 1)
  assert.equal(varying.length, [0, 1, 1, 2, 2, 3][item.level], id)
  if (item.question_type === 'size') {
    assert.ok(item.target_features.size === 'large' || item.target_features.size === 'small', `${id}：大小題只能找最大或最小`)
    assert.ok(item.options.every((option) => option.features.size !== 'medium'), `${id}：大小題不得含中等尺寸`)
    assert.match(item.prompt_text, item.target_features.size === 'large' ? /最大的/ : /最小的/, id)
  }
  const matches = item.options.filter((option) => Object.entries(item.target_features)
    .every(([key, value]) => option.features[key as keyof typeof allowed] === value))
  assert.deepEqual(matches.map((option) => option.option_id), [item.correct_option_id], id)
  assert.ok(typeof item.prompt_text === 'string' && item.prompt_text.trim(), id)
  assert.ok((item.prompt_text.match(/\p{Script=Han}/gu) ?? []).length >= 10, `${id}：語音指令需至少 10 個中文字（不計標點）`)
  assert.match(item.audio_ref, /^audio\/[a-z0-9-]+\.mp3$/)
  const audioFile = new URL(item.audio_ref, content)
  if (process.argv.includes('--require-audio')) assert.ok(existsSync(audioFile) && statSync(audioFile).size > 0, `缺少音檔：${item.audio_ref}`)
  assert.equal(prompts.get(item.audio_ref) ?? item.prompt_text, item.prompt_text, id)
  prompts.set(item.audio_ref, item.prompt_text)
}
assert.equal(bank.items.filter((item) => item.level === 0).length, 1)
assert.equal(plans.bank_version, bank.bank_version)
assert.equal(model.bank_version, bank.bank_version)
assert.equal(plans.round1.length, 140)
const anchorIds = bank.items.filter((item) => item.is_anchor).map((item) => item.item_id)
assert.ok(anchorIds.length >= 2 && anchorIds.length <= 3)
for (const plan of [plans.conditionA, ...plans.round1] as string[][]) {
  assert.equal(plan.length, 10)
  assert.equal(new Set(plan).size, 10)
  const levels = plan.map((id) => ids.get(id)?.level)
  assert.deepEqual([...new Set(levels)].sort(), [1, 2, 3, 4, 5])
  if (plan !== plans.conditionA) {
    assert.ok(anchorIds.every((id) => plan.includes(id)))
    assert.deepEqual(levels, [...levels].sort())
  }
}
for (let level = 1; level <= 5; level++) {
  assert.ok(bank.items.filter((item) => item.level === level).length >= 12)
  assert.ok(Number.isFinite(model.difficulty_by_level[level]))
}
console.log(`已驗證 ${bank.items.length} 題、${prompts.size} 份語音文字與兩輪出題表（音檔齊備檢查另跑 validate:audio）`)
