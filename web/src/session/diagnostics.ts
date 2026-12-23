import { uploadDiagnostics } from '../firebase/index.ts'
import type { SelectionDiagnostics } from '../adaptive/diagnostics.ts'

type StorageLike = Pick<Storage, 'length' | 'key' | 'getItem' | 'setItem' | 'removeItem'>

/** Separate queue: diagnostics failures must never resend responses or Sheet logs. */
export function createDiagnosticsStore(testing: boolean, storage: StorageLike,
  sessionUploaded: (id: string) => boolean,
  uploader: (id: string, payload: SelectionDiagnostics) => Promise<unknown> = (id, payload) => uploadDiagnostics(id, payload, false),
  timeoutMs = 15000) {
  const prefix = 'shape-hunt:diagnostics:v1:pending:'
  const inFlight = new Map<string, Promise<void>>()
  return {
    enqueue(id: string, payload: SelectionDiagnostics) {
      if (testing) return
      if (payload.session_id !== id || Object.keys(payload.decisions).length !== 10) throw new Error('Incomplete diagnostics')
      storage.setItem(prefix + id, JSON.stringify(payload))
    },
    pendingIds: () => testing ? [] : Array.from({ length: storage.length }, (_, i) => storage.key(i))
      .filter((key): key is string => key !== null && key.startsWith(prefix)).map((key) => key.slice(prefix.length)),
    async upload(id: string) {
      if (testing) return
      if (!sessionUploaded(id)) throw new Error('Responses must upload before diagnostics')
      let work = inFlight.get(id)
      if (!work) {
        const raw = storage.getItem(prefix + id)
        if (!raw) return
        work = Promise.resolve().then(async () => {
          await uploader(id, JSON.parse(raw) as SelectionDiagnostics)
          storage.removeItem(prefix + id)
        })
        inFlight.set(id, work)
        void work.then(() => inFlight.delete(id), () => inFlight.delete(id))
      }
      await new Promise<void>((resolve, reject) => {
        const timer = setTimeout(() => reject(new Error('診斷上傳逾時，已保留待補送')), timeoutMs)
        work!.then(() => { clearTimeout(timer); resolve() }, (error) => { clearTimeout(timer); reject(error) })
      })
    },
  }
}
