import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { estimateAbility, information, probability, selectMostInformative } from '../src/adaptive/irt.ts'
import { createLocalStore, type ChildProgress } from '../src/session/local.ts'
import { adaptivePool, fixedPlan, nextCondition } from '../src/setup/plans.ts'
import { setupView } from '../src/setup/view.ts'
import type { CompletedSession, Item } from '../src/types/index.ts'
import { asksAboutSize, matchesRule, matchesTarget } from '../src/game/targets.ts'
import { shape } from '../src/game/graphics.ts'

function memoryStorage() {
  const values = new Map<string, string>()
  return {
    get length() { return values.size },
    key: (index: number) => [...values.keys()][index] ?? null,
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => { values.set(key, value) },
    removeItem: (key: string) => { values.delete(key) },
  }
}

test('size and compound size questions use only large/small with a unique answer', () => {
  const { items }: { items: Item[] } = JSON.parse(readFileSync(
    new URL('../../content/question_bank.json', import.meta.url), 'utf8'))
  const questions = items.filter(asksAboutSize)
  assert.ok(questions.length > 0)
  for (const item of questions) {
    assert.deepEqual([...new Set(item.options.map((option) => option.features.size))].sort(), ['large', 'small'], item.item_id)
    const matching = item.options.filter((option) => matchesTarget(option.features, item))
    assert.deepEqual(matching.map((option) => option.option_id), [item.correct_option_id], item.item_id)
  }
})

test('nine-option levels bridge single-feature tasks to dense conjunction distractors', () => {
  const { items }: { items: Item[] } = JSON.parse(readFileSync(
    new URL('../../content/question_bank.json', import.meta.url), 'utf8'))
  assert.equal(items.find((item) => item.level === 0)!.options.length, 1)
  for (const item of items.filter((item) => item.level > 0)) {
    assert.equal(item.n_options, 9, item.item_id)
    assert.equal(item.options.length, 9, item.item_id)
    assert.equal(probability(-100, { difficulty: 0, optionCount: item.n_options }), 1 / 9)
    if (item.level !== 3 && item.level !== 4) continue
    const rule = item.target_rule!
    assert.ok('all' in rule && rule.all.length === 2, item.item_id)
    const matchingCounts = item.options.map((option) => rule.all
      .filter((term) => matchesRule(option.features, term)).length)
    assert.equal(matchingCounts.filter((count) => count === 2).length, 1, item.item_id)
    assert.equal(matchingCounts.filter((count) => count === 1).length, item.level === 3 ? 2 : 6, item.item_id)
    assert.equal(matchingCounts.filter((count) => count === 0).length, item.level === 3 ? 6 : 2, item.item_id)
    if (item.level === 3) {
      assert.deepEqual(rule.all.map((term) => 'feature' in term ? term.feature : '').sort(), ['color', 'shape'], item.item_id)
    }
  }
  const progress: ChildProgress = { round: 1, assignment: 0, seen: [], completed: [] }
  const exposed = new Set<string>()
  for (let assignment = 0; assignment < 140; assignment++) {
    const plan = fixedPlan(items, { ...progress, assignment }, 'R1')
    assert.equal(plan.length, 10)
    assert.equal(new Set(plan.map((item) => item.item_id)).size, 10)
    assert.deepEqual([...new Set(plan.map((item) => item.level))].sort(), [1, 2, 3, 4, 5])
    for (const item of plan) exposed.add(item.item_id)
  }
  assert.equal(exposed.size, 60)
})

test('AND/OR evaluate full branches and animal traits independently of appearance', () => {
  const dog = { shape: 'dog', color: 'red', size: 'small' } as const
  const duck = { shape: 'duck', color: 'blue', size: 'large' } as const
  assert.equal(matchesRule(dog, { feature: 'legs', value: 4 }), true)
  assert.equal(matchesRule(duck, { feature: 'legs', value: 4 }), false)
  assert.equal(matchesRule(duck, { feature: 'wings', value: true }), true)
  const rule = { any: [
    { all: [{ feature: 'color', value: 'red' }, { feature: 'shape', value: 'dog' }] },
    { all: [{ feature: 'color', value: 'blue' }, { feature: 'shape', value: 'duck' }] },
  ] } as const
  // Exercise the truth table, including cross-paired partial matches.
  const mutableRule = JSON.parse(JSON.stringify(rule))
  assert.equal(matchesRule(dog, mutableRule), true)
  assert.equal(matchesRule(duck, mutableRule), true)
  assert.equal(matchesRule({ ...dog, color: 'blue' }, mutableRule), false)
  assert.equal(matchesRule({ ...duck, color: 'red' }, mutableRule), false)
  assert.equal(matchesRule({ shape: 'square', color: 'red', size: 'small' }, { feature: 'legs', value: 0 }), false)
})

test('redesigned bank has unique answers, rendered animals and both OR branches represented', () => {
  const { items }: { items: Item[] } = JSON.parse(readFileSync(
    new URL('../../content/question_bank.json', import.meta.url), 'utf8'))
  const branches = new Set<number>()
  for (const item of items) {
    assert.deepEqual(item.options.filter((option) => matchesTarget(option.features, item))
      .map((option) => option.option_id), [item.correct_option_id], item.item_id)
    for (const option of item.options) {
      const svg = shape(option.features)
      assert.doesNotMatch(svg, /undefined|NaN/)
      assert.match(svg, /<(path|circle|rect|ellipse) /)
    }
    if (item.target_rule && 'any' in item.target_rule) {
      const correct = item.options.find((option) => option.option_id === item.correct_option_id)!
      const rules = item.target_rule.any
      branches.add(rules.findIndex((rule) => matchesRule(correct.features, rule)))
      for (const rule of rules) {
        if (!('all' in rule)) continue
        for (const term of rule.all) {
          assert.ok(item.options.some((option) => !matchesTarget(option.features, item) &&
            !matchesRule(option.features, term) && rule.all.filter((other) => other !== term)
              .every((other) => matchesRule(option.features, other))), `${item.item_id}: missing OR near miss`)
        }
      }
    }
  }
  assert.deepEqual([...branches].sort(), [0, 1])
})

test('formal setup requires a tester and defaults to Round 2; testing skips the tester and keeps both rounds', () => {
  const view = setupView()
  const testView = setupView(true)
  assert.match(view, /<select id="tester" name="tester" required>/)
  assert.doesNotMatch(testView, /(?:id|name|for)="tester"/)
  assert.match(view, /name="round" value="1" disabled/)
  assert.match(view, /name="round" value="2" checked/)
  assert.doesNotMatch(view, /name="round" value="2"[^>]*disabled/)
  assert.match(view, /LR 適性選題/)
  assert.match(testView, /name="round" value="1" checked/)
  assert.doesNotMatch(testView, /name="round" value="1"[^>]*disabled/)
})

test('EAP matches the Python reference for 3-, 6- and 9-option items', () => {
  const observations = Array.from({ length: 10 }, (_, index) => ({
    difficulty: index / 3 - 1.5,
    optionCount: [3, 6, 9][index % 3],
    correct: index % 3 !== 0,
  }))
  const histories = [[], observations.slice(0, 1), observations.slice(0, 3), observations]
  const expected = JSON.parse(execFileSync(process.env.PYTHON ?? (process.platform === 'win32' ? 'python' : 'python3'), ['tests/irt-reference.py'], {
    input: JSON.stringify(histories),
    encoding: 'utf8',
  }))
  for (const [index, history] of histories.entries()) {
    const { theta, se } = estimateAbility(history)
    assert.ok(Math.abs(theta - expected[index].theta) < 1e-6)
    assert.ok(Math.abs(se - expected[index].se) < 1e-6)
  }
})

test('candidate selection maximizes Fisher information using the fixed guess rate', () => {
  const options = [
    { difficulty: -2, optionCount: 3 },
    { difficulty: 0.2, optionCount: 9 },
    { difficulty: 3, optionCount: 9 },
  ]
  assert.equal(probability(-100, options[0]), 1 / 3)
  assert.equal(probability(-100, options[1]), 1 / 9)
  const selected = selectMostInformative(0, options, () => 0)!
  assert.equal(information(0, selected), Math.max(...options.map((item) => information(0, item))))
})

test('testing keeps responses out of storage, and preview retries complete sessions once', async () => {
  const storage = memoryStorage()
  const tabStorage = memoryStorage()

  // 注入可控制的 uploader：呼叫 fail() 讓它失敗，呼叫 succeed() 讓它成功
  let calls = 0
  let shouldFail = false
  const uploader = async (id: string, session: CompletedSession) => {
    calls++
    if (shouldFail) throw new Error('模擬傳送失敗')
    return { uploadedAt: Date.now() }
  }

  const preview = createLocalStore(false, storage, tabStorage, uploader)
  const testing = createLocalStore(true, storage, tabStorage, uploader)
  const session: CompletedSession = JSON.parse(readFileSync(
    new URL('../../data/synthetic/completed_session.json', import.meta.url), 'utf8',
  ))

  // 測試版：所有操作都是 no-op，storage 保持空白
  testing.saveDraft('example', session)
  testing.enqueue('example', session)
  await testing.upload('example')
  assert.equal(storage.length, 0)
  assert.equal(calls, 0)

  // 正式版：draft 存入 storage
  preview.saveDraft('example', session)
  assert.equal(storage.length, 1)
  assert.throws(() => preview.enqueue('example', { ...session, responses: {} }))
  assert.deepEqual(preview.pendingIds(), [])
  preview.enqueue('example', session)
  preview.clearDraft()
  assert.deepEqual(preview.pendingIds(), ['example'])

  // 上傳失敗：pending 保留
  shouldFail = true
  await assert.rejects(preview.upload('example'))
  assert.deepEqual(preview.pendingIds(), ['example'])

  // 上傳成功（同時呼叫兩次，確保冪等）
  shouldFail = false
  await Promise.all([preview.upload('example'), preview.upload('example')])
  assert.deepEqual(preview.pendingIds(), [])
  assert.equal(calls, 2)
  assert.equal(storage.length, 1)
  assert.ok(storage.key(0)?.endsWith('receipt:example'))
})

test('local assignment is separated by mode and round', () => {
  const storage = memoryStorage()
  const tab = memoryStorage()
  const store = createLocalStore(false, storage, tab)
  const progress: ChildProgress = { round: 2, assignment: 0, seen: [], completed: [] }
  store.saveChild('K7F3QM', progress)
  assert.equal(store.nextAssignment(2), 1)
  assert.equal(store.nextAssignment(1), 0)
  assert.equal(createLocalStore(true, storage, tab).nextAssignment(2), 0)
})

test('Round 2 honors the chosen order, and B cannot consume the fixed A questions', () => {
  const { items }: { items: Item[] } = JSON.parse(readFileSync(
    new URL('../../content/question_bank.json', import.meta.url), 'utf8',
  ))
  const aFirst: ChildProgress = { round: 2, assignment: 1, firstCondition: 'A', seen: [], completed: [] }
  const bFirst: ChildProgress = { round: 2, assignment: 0, firstCondition: 'B', seen: [], completed: [] }
  assert.equal(nextCondition(aFirst), 'A')
  assert.equal(nextCondition(bFirst), 'B')
  const plan = fixedPlan(items, aFirst, 'A')
  assert.deepEqual(fixedPlan(items, bFirst, 'A'), plan)
  const pool = adaptivePool(items, bFirst)
  assert.ok(pool.length >= 10 && pool.every((item) => item.level > 0 && !plan.includes(item)))
  bFirst.seen = pool.slice(0, 10).map((item) => item.item_id)
  bFirst.completed = ['B']
  assert.equal(nextCondition(bFirst), 'A')
  assert.deepEqual(fixedPlan(items, bFirst, 'A'), plan)
  aFirst.seen = [plan[0].item_id]
  const retry = fixedPlan(items, aFirst, 'A')
  assert.equal(retry[0].level, plan[0].level)
  assert.notEqual(retry[0].item_id, plan[0].item_id)
  assert.equal(new Set(retry).size, 10)
})

test('timed-out uploads preserve pending data and reuse the write when retried', async () => {
  const storage = memoryStorage()
  let calls = 0
  let complete!: (result: { uploadedAt: number }) => void
  const store = createLocalStore(false, storage, memoryStorage(), () => {
    calls++
    return new Promise((resolve) => { complete = resolve })
  }, 10)
  const session = JSON.parse(readFileSync(new URL('../../data/synthetic/completed_session.json', import.meta.url), 'utf8'))
  store.enqueue('offline', session)
  await assert.rejects(store.upload('offline'), /逾時/)
  assert.deepEqual(store.pendingIds(), ['offline'])
  const retry = store.upload('offline')
  complete({ uploadedAt: Date.now() })
  await retry
  assert.equal(calls, 1)
  assert.deepEqual(store.pendingIds(), [])
})
