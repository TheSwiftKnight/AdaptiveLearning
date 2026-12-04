import { readFileSync, existsSync, statSync } from 'node:fs'
import assert from 'node:assert/strict'
import { everydayShapes, geometricShapes, type Item, type TargetRule } from '../src/types/index.ts'

import { animalTraits, asksAboutSize, matchesRule, matchesTarget } from '../src/game/targets.ts'

const content = new URL('../../content/', import.meta.url)
const bank: { bank_version: string; items: Item[] } = JSON.parse(readFileSync(new URL('question_bank.json', content), 'utf8'))
const plans = JSON.parse(readFileSync(new URL('../src/setup/question-plans.json', import.meta.url), 'utf8'))
const model = JSON.parse(readFileSync(new URL('../../models/item_params_mock_v1.json', import.meta.url), 'utf8'))
const allowed = {
  color: ['red', 'blue', 'yellow', 'green'],
  shape: [...geometricShapes, ...everydayShapes],
  size: ['small', 'medium', 'large'],
}
const expectedTypes = [['practice'], ['color', 'size', 'shape'], ['color', 'size', 'shape', 'knowledge'], ['logic'], ['logic'], ['logic']]
const targetKeys = { practice: ['shape'], color: ['color'], size: ['size'], shape: ['shape'], hybrid: ['color', 'shape'], knowledge: [], logic: [] }
function validateRule(rule: TargetRule, id: string, depth = 0): void {
  assert.ok(rule && typeof rule === 'object' && depth < 5, `${id}：無效或過深規則`)
  if ('all' in rule || 'any' in rule) {
    const key = 'all' in rule ? 'all' : 'any'
    assert.deepEqual(Object.keys(rule), [key], id)
    const children = 'all' in rule ? rule.all : rule.any
    assert.ok(Array.isArray(children) && children.length >= 2 && children.length <= 3, id)
    children.forEach((child) => validateRule(child, id, depth + 1))
  } else {
    assert.deepEqual(Object.keys(rule).sort(), ['feature', 'value'], id)
    if (rule.feature === 'legs') assert.ok([0, 2, 4, 6].includes(rule.value), id)
    else if (rule.feature === 'wings') assert.equal(typeof rule.value, 'boolean', id)
    else assert.ok(allowed[rule.feature]?.includes(rule.value), id)
  }
}
const ids = new Map<string, Item>()
const prompts = new Map<string, string>()
assert.ok(bank.bank_version)
for (const item of bank.items) {
  const id = item.item_id
  assert.ok(typeof id === 'string' && id && !ids.has(id), `重複或無效的題號 ${id}`)
  ids.set(id, item)
  assert.ok(expectedTypes[item.level]?.includes(item.question_type), id)
  assert.equal(item.n_options, item.level === 0 ? 1 : 9, id)
  assert.equal(item.options.length, item.n_options, id)
  assert.equal(typeof item.is_anchor, 'boolean', id)
  assert.ok(!item.is_anchor || item.level > 0, id)
  assert.deepEqual(Object.keys(item.target_features).sort(), targetKeys[item.question_type], id)
  if (item.question_type === 'knowledge' || item.question_type === 'logic') {
    assert.ok(item.target_rule, id)
    validateRule(item.target_rule, id)
    if (item.question_type === 'knowledge') assert.ok('feature' in item.target_rule, id)
    if (item.level === 3 || item.level === 4) {
      assert.ok('all' in item.target_rule && item.target_rule.all.length === 2, id)
      if (item.level === 3) {
        assert.deepEqual(item.target_rule.all.map((term) => 'feature' in term ? term.feature : '').sort(), ['color', 'shape'], id)
      }
    }
    if (item.level === 5) {
      const rule = item.target_rule
      assert.ok(('all' in rule && rule.all.length === 3) ||
        ('any' in rule && rule.any.length === 2 && rule.any.every((branch) => 'all' in branch && branch.all.length === 2)), id)
    }
  } else assert.equal(item.target_rule, undefined, id)
  assert.equal(new Set(item.options.map((option) => option.option_id)).size, item.n_options, id)
  for (const option of item.options) {
    assert.ok(typeof option.option_id === 'string' && option.option_id, id)
    assert.deepEqual(Object.keys(option.features).sort(), Object.keys(allowed).sort(), id)
    for (const key of Object.keys(allowed) as (keyof typeof allowed)[]) {
      assert.ok(allowed[key].includes(option.features[key]), id)
    }
  }
  const varying = Object.keys(allowed).filter((key) => new Set(item.options.map(({ features }) => features[key as keyof typeof allowed])).size > 1)
  assert.equal(varying.length, [0, 3, 3, 3, 3, 3][item.level], id)
  const shapeCount = new Set(item.options.map((option) => option.features.shape)).size
  if (item.level === 1) assert.equal(shapeCount, 3, `${id}：第一關使用三種圖案`)
  if (item.level === 2) assert.ok(shapeCount >= 5, `${id}：第二關至少使用五種圖案`)
  if (item.level >= 1 && item.level <= 3 && item.question_type === 'color') {
    const distractors = item.options.filter((option) => option.option_id !== item.correct_option_id)
    const colors = allowed.color.filter((color) => color !== item.target_features.color)
    const counts = colors.map((color) => distractors.filter((option) => option.features.color === color).length)
    assert.equal(counts.filter((count) => count > 0).length, Math.min(3, distractors.length), `${id}：錯誤選項需使用不同顏色`)
    assert.ok(Math.max(...counts) - Math.min(...counts) <= 1, `${id}：錯誤選項顏色數量需平衡`)
  }
  if (item.question_type === 'size') {
    assert.ok(item.target_features.size === 'large' || item.target_features.size === 'small', `${id}：大小題只能找最大或最小`)
    assert.match(item.prompt_text, item.target_features.size === 'large' ? /最大的/ : /最小的/, id)
  }
  if (asksAboutSize(item)) {
    assert.deepEqual([...new Set(item.options.map((option) => option.features.size))].sort(), ['large', 'small'], `${id}：含大小條件的題目只能使用大／小`)
  }
  assert.equal(new Set(item.options.map((option) => JSON.stringify([
    option.features.color, option.features.shape, option.features.size,
  ]))).size, item.n_options, `${id}：選項外觀不可重複`)
  const matches = item.options.filter((option) => matchesTarget(option.features, item))
  if (item.question_type === 'knowledge' || (JSON.stringify(item.target_rule) ?? '').includes('legs') || (JSON.stringify(item.target_rule) ?? '').includes('wings')) {
    assert.ok(item.options.every((option) => animalTraits[option.features.shape]), `${id}：動物題只用已定義特徵的動物`)
  }
  if (item.target_rule && 'all' in item.target_rule) {
    const terms = item.target_rule.all
    for (const term of terms) {
      const nearMisses = item.options.filter((option) => !matchesRule(option.features, term) &&
        terms.filter((other) => other !== term).every((other) => matchesRule(option.features, other))).length
      if (item.level === 3 || item.level === 4) {
        assert.equal(nearMisses, item.level === 3 ? 1 : 3, `${id}：中高關卡近似干擾數量不符`)
      } else assert.ok(nearMisses >= 1, `${id}：缺少單條件近似干擾`)
    }
  }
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
