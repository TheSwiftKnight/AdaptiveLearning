import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import vm from 'node:vm'
import { createTesterLogStore, sendTesterLog, type TesterLog } from '../src/session/tester-log.ts'
import type { CompletedSession } from '../src/types/index.ts'

const session: CompletedSession = JSON.parse(readFileSync(
  new URL('../../data/synthetic/completed_session.json', import.meta.url), 'utf8'))
const id = '0123456789abcdef0123456789abcdef'
function memoryStorage() {
  const values = new Map<string, string>()
  return {
    get length() { return values.size },
    key: (i: number) => [...values.keys()][i] ?? null,
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => { values.set(key, value) },
    removeItem: (key: string) => { values.delete(key) },
  }
}

test('testing and incomplete sessions never enqueue or send tester logs', async () => {
  const storage = memoryStorage()
  let calls = 0
  const send = async () => { calls++ }
  const testing = createTesterLogStore(true, storage, send)
  testing.enqueue(id, session, 'T01')
  await testing.upload(id)
  assert.deepEqual(testing.pendingIds(), [])
  assert.equal(storage.length, 0)
  assert.equal(calls, 0)
  const production = createTesterLogStore(false, storage, send)
  assert.throws(() => production.enqueue(id, { ...session, responses: {} }, 'T01'))
  assert.throws(() => production.enqueue(id, session, 'unknown'))
  assert.equal(storage.length, 0)
})

test('failed Sheet logs survive reload with original tester and omit responses', async () => {
  const storage = memoryStorage()
  const first = createTesterLogStore(false, storage, async () => { throw new Error('offline') })
  first.enqueue(id, session, 'T07')
  await assert.rejects(first.upload(id))
  let sent: TesterLog | undefined
  let release!: () => void
  let calls = 0
  const reloaded = createTesterLogStore(false, storage, async (record) => {
    calls++
    sent = record
    await new Promise<void>((resolve) => { release = resolve })
  })
  reloaded.enqueue(id, session, 'T01') // Must not reattribute an existing pending record.
  const one = reloaded.upload(id)
  const two = reloaded.upload(id)
  assert.equal(calls, 1)
  assert.equal(sent!.tester_name, '林冠呈')
  assert.equal(sent!.completed_at, session.ended_at)
  assert.equal('responses' in sent!, false)
  assert.equal('tester_id' in session, false)
  release()
  await Promise.all([one, two])
  assert.deepEqual(reloaded.pendingIds(), [])
  await reloaded.upload(id)
  assert.equal(calls, 1)
})

function scriptHarness() {
  const rows: unknown[][] = []
  const openedBooks: string[] = []
  const openedSheets: string[] = []
  let locked = false
  const range = (row: number, column: number, count: number, width: number) => ({
    setFontWeight() {}, setNumberFormat() {},
    getValues: () => rows.slice(row - 1, row - 1 + count).map((r) => r.slice(column - 1, column - 1 + width)),
    setValues: (values: unknown[][]) => { rows[row - 1] = values[0] },
    createTextFinder: (text: string) => {
      const finder = {
        matchEntireCell: () => finder, useRegularExpression: () => finder,
        findNext: () => {
          const index = rows.findIndex((r, i) => i > 0 && r[0] === text)
          return index < 0 ? null : { getRow: () => index + 1 }
        },
      }
      return finder
    },
  })
  const sheet = {
    getLastRow: () => rows.length,
    appendRow: (row: unknown[]) => { rows.push(row) },
    setFrozenRows() {}, autoResizeColumns() {}, getRange: range,
  }
  const context = vm.createContext({
    console: { error() {} },
    SpreadsheetApp: {
      openById: (bookId: string) => {
        openedBooks.push(bookId)
        return { getSheetByName: (name: string) => { openedSheets.push(name); return sheet } }
      },
      flush: () => { assert.equal(locked, true) },
    },
    LockService: { getScriptLock: () => ({
      waitLock: () => { assert.equal(locked, false); locked = true },
      releaseLock: () => { locked = false },
    }) },
    Utilities: { formatDate: (date: Date) => date.toISOString() },
    PropertiesService: { getScriptProperties: () => ({ getProperty: () => 'https://game.example' }) },
    HtmlService: {
      XFrameOptionsMode: { ALLOWALL: 'ALLOWALL' },
      createHtmlOutput: (html: string) => ({ html, setXFrameOptionsMode() { return this } }),
    },
  })
  vm.runInContext(readFileSync(new URL('../../docs/google-sheets/Code.gs', import.meta.url), 'utf8'), context)
  return { rows, context, openedBooks, openedSheets }
}

const record: TesterLog = {
  session_id: id, tester_id: 'T01', tester_name: '蔡佳蓁',
  completed_at: Date.now() - 1000, child_id: 'ABC234', age_month: 50, round: 1, condition: 'R1',
}

for (const order of [['A', 'B'], ['B', 'A']] as const) {
  test(`Round 2 ${order.join(' → ')} logs both sessions to the original Sheet and deduplicates a lost acknowledgement`, async () => {
    const { rows, context, openedBooks, openedSheets } = scriptHarness()
    const storage = memoryStorage()
    const ids = ['aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb']
    let loseAcknowledgement = true
    const send = async (entry: TesterLog) => {
      const reply = context.doPost({ parameter: {
        origin: 'https://game.example', request_id: '01234567-89ab-cdef-0123-456789abcdef',
        payload: JSON.stringify(entry),
      } })
      assert.match(reply.html, /"ok":true/)
      if (loseAcknowledgement) {
        loseAcknowledgement = false
        throw new Error('reply lost after the Sheet write')
      }
    }
    const store = createTesterLogStore(false, storage, send)
    const first = { ...session, round: 2 as const, condition: order[0] }
    store.enqueue(ids[0], first, 'T01')
    await assert.rejects(store.upload(ids[0]), /reply lost/)
    assert.deepEqual(store.pendingIds(), [ids[0]])

    const reloaded = createTesterLogStore(false, storage, send)
    await reloaded.upload(ids[0])
    reloaded.enqueue(ids[1], { ...first, condition: order[1], ended_at: first.ended_at + 1000 }, 'T01')
    await reloaded.upload(ids[1])
    await reloaded.upload(ids[0])
    await reloaded.upload(ids[1])

    assert.deepEqual(reloaded.pendingIds(), [])
    assert.equal(rows.length, 3) // Header plus exactly one row for each session.
    assert.deepEqual(rows.slice(1).map((row) => row[0]), ids)
    assert.deepEqual(rows.slice(1).map((row) => row[6]), [2, 2])
    assert.deepEqual(rows.slice(1).map((row) => row[7]), [...order])
    for (const row of rows.slice(1)) {
      assert.equal(row[1], 'T01')
      assert.equal(row[2], '蔡佳蓁')
      assert.equal(row[4], session.child_id)
      assert.equal(row[5], session.age_month)
    }
    assert.ok(openedBooks.length > 0)
    assert.deepEqual([...new Set(openedBooks)], ['1sAVMryxUMg0o2_k11IwYlEjhiuEA_8n_FIvZIRYz5kA'])
    assert.deepEqual([...new Set(openedSheets)], ['施測紀錄'])
  })
}

test('receiver locks, deduplicates lost-ack retries, rejects conflicts and invalid records', () => {
  const { rows, context } = scriptHarness()
  context.appendRecord_(record)
  context.appendRecord_(record)
  assert.equal(rows.length, 2) // header and one record
  assert.throws(() => context.appendRecord_({ ...record, age_month: 51 }))
  assert.throws(() => context.appendRecord_({ ...record, child_id: '=1+1' }))
  assert.throws(() => context.appendRecord_({ ...record, tester_name: 'other' }))
  assert.throws(() => context.appendRecord_({ ...record, round: 2 }))
  assert.equal(rows.length, 2)
})

test('receiver only acknowledges permitted origins after a successful write', () => {
  const { rows, context } = scriptHarness()
  const parameter = {
    origin: 'https://game.example', request_id: '01234567-89ab-cdef-0123-456789abcdef',
    payload: JSON.stringify(record),
  }
  assert.equal(context.doPost({ parameter: { ...parameter, origin: 'https://other.example' } }).html, '來源未允許')
  assert.equal(rows.length, 0)
  const html = context.doPost({ parameter }).html
  assert.match(html, /"ok":true/)
  assert.match(html, /window.top.postMessage/)
  assert.match(html, /https:\/\/game.example/)
  assert.equal(rows.length, 2)
  assert.match(context.doPost({ parameter: { ...parameter, payload: JSON.stringify({ ...record, age_month: 99 }) } }).html, /"ok":false/)
})

test('transport ignores unrelated replies and retains failure on timeout', async () => {
  await assert.rejects(sendTesterLog('', record))
  await assert.rejects(sendTesterLog('https://other.example/exec', record))
  const originalWindow = Object.getOwnPropertyDescriptor(globalThis, 'window')
  const originalDocument = Object.getOwnPropertyDescriptor(globalThis, 'document')
  const originalLocation = Object.getOwnPropertyDescriptor(globalThis, 'location')
  let listener: (event: unknown) => void = () => {}
  const inputs: { name?: string; value?: string }[] = []
  let removes = 0
  const fakeNode = () => ({
    append(input: { name?: string; value?: string }) { inputs.push(input) },
    remove() { removes++ }, submit() {},
  })
  Object.defineProperty(globalThis, 'window', { configurable: true, value: {
    addEventListener: (_: string, fn: typeof listener) => { listener = fn }, removeEventListener() {},
  } })
  Object.defineProperty(globalThis, 'document', { configurable: true, value: {
    createElement: fakeNode, body: { append() {} },
  } })
  Object.defineProperty(globalThis, 'location', { configurable: true, value: { origin: 'https://game.example' } })
  try {
    const url = 'https://script.google.com/macros/s/deployment/exec'
    const work = sendTesterLog(url, record, 1000)
    const requestId = inputs.find((entry) => entry.name === 'request_id')!.value
    const data = { type: 'shape-hunt:tester-log', requestId, sessionId: id, ok: true }
    listener({ origin: 'https://attacker.example', data })
    listener({ origin: 'https://n-example-script.googleusercontent.com', data: { ...data, requestId: 'wrong' } })
    assert.equal(removes, 0)
    listener({ origin: 'https://n-example-script.googleusercontent.com', data })
    await work
    assert.equal(removes, 2)
    await assert.rejects(sendTesterLog(url, record, 5), /尚未確認/)
    assert.equal(removes, 4)
  } finally {
    for (const [key, descriptor] of [['window', originalWindow], ['document', originalDocument], ['location', originalLocation]] as const) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor)
      else Reflect.deleteProperty(globalThis, key)
    }
  }
})
