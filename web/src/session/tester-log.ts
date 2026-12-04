import { testers } from '../setup/testers.ts'
import type { CompletedSession } from '../types/index.ts'

// Separate from CompletedSession: tester metadata must never enter Firebase.
export interface TesterLog {
  session_id: string
  tester_id: string
  tester_name: string
  completed_at: number
  child_id: string
  age_month: number
  round: 1 | 2
  condition: CompletedSession['condition']
}

export function createTesterLogStore(
  testing: boolean,
  storage: Pick<Storage, 'length' | 'key' | 'getItem' | 'setItem' | 'removeItem'>,
  send: (record: TesterLog) => Promise<void>,
) {
  const prefix = 'shape-hunt:tester-log:v1:'
  const inFlight = new Map<string, Promise<void>>()
  return {
    enqueue(id: string, session: CompletedSession, testerId: string) {
      if (testing) return
      const tester = testers.find((entry) => entry.id === testerId)
      if (!tester || Object.keys(session.responses).length !== 10) throw new Error('施測登記資料不完整')
      const key = prefix + id
      if (storage.getItem(key)) return
      const record: TesterLog = {
        session_id: id, tester_id: tester.id, tester_name: tester.name,
        completed_at: session.ended_at, child_id: session.child_id,
        age_month: session.age_month, round: session.round, condition: session.condition,
      }
      storage.setItem(key, JSON.stringify(record))
    },
    pendingIds() {
      if (testing) return []
      return Array.from({ length: storage.length }, (_, i) => storage.key(i))
        .filter((key): key is string => key !== null && key.startsWith(prefix))
        .map((key) => key.slice(prefix.length))
    },
    async upload(id: string) {
      if (testing) return
      const existing = inFlight.get(id)
      if (existing) return existing
      const value = storage.getItem(prefix + id)
      if (!value) return
      const work = (async () => {
        await send(JSON.parse(value) as TesterLog)
        storage.removeItem(prefix + id)
      })()
      inFlight.set(id, work)
      try { await work } finally { inFlight.delete(id) }
    },
  }
}

/** Form POST avoids CORS preflight; only a nonce-bound Google reply confirms success. */
export function sendTesterLog(url: string, record: TesterLog, timeoutMs = 15000): Promise<void> {
  if (!url) return Promise.reject(new Error('尚未設定 Google Sheet 登記網址'))
  if (!/^https:\/\/script\.google\.com\/macros\/s\/[A-Za-z0-9_-]+\/exec$/.test(url)) {
    return Promise.reject(new Error('Google Sheet 登記網址格式不正確'))
  }
  return new Promise((resolve, reject) => {
    const requestId = crypto.randomUUID()
    const frame = document.createElement('iframe')
    frame.name = `tester-log-${requestId}`
    frame.hidden = true
    frame.title = '施測紀錄登記'
    const form = document.createElement('form')
    form.hidden = true
    form.method = 'POST'
    form.action = url
    form.target = frame.name
    for (const [name, value] of Object.entries({
      payload: JSON.stringify(record), request_id: requestId, origin: location.origin,
    })) {
      const input = document.createElement('input')
      input.type = 'hidden'
      input.name = name
      input.value = value
      form.append(input)
    }
    const cleanup = () => {
      clearTimeout(timer)
      window.removeEventListener('message', onMessage)
      form.remove()
      frame.remove()
    }
    const onMessage = (event: MessageEvent) => {
      if (!/^https:\/\/(?:script\.google\.com|[a-z0-9-]+-script\.googleusercontent\.com|script\.googleusercontent\.com)$/.test(event.origin)) return
      const reply = event.data
      if (!reply || reply.type !== 'shape-hunt:tester-log' || reply.requestId !== requestId || reply.sessionId !== record.session_id) return
      cleanup()
      if (reply.ok === true) resolve()
      else reject(new Error('Google Sheet 登記失敗，請稍後補送'))
    }
    const timer = setTimeout(() => {
      cleanup()
      reject(new Error('Google Sheet 尚未確認寫入，已保留待補送'))
    }, timeoutMs)
    window.addEventListener('message', onMessage)
    document.body.append(frame, form)
    try { form.submit() } catch (error) { cleanup(); reject(error) }
  })
}
