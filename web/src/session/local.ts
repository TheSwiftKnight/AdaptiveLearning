import { ensureChild, uploadSession } from '../firebase/index.ts'
import type { CompletedSession, Condition, SessionDraft } from '../types/index.ts'

type LocalStorage = Pick<Storage, 'length' | 'key' | 'getItem' | 'setItem' | 'removeItem'>

export interface ChildProgress {
  round: 1 | 2
  assignment: number
  firstCondition?: Exclude<Condition, 'R1'>
  seen: string[]
  completed: Condition[]
}

export function createLocalStore(testing: boolean, storage: LocalStorage, tabStorage: LocalStorage) {
  const prefix = `shape-hunt:v1:${testing ? 'test' : 'preview'}:`
  const key = (name: string) => prefix + name
  const keys = (name: string) => Array.from({ length: storage.length }, (_, index) => storage.key(index))
    .filter((entry): entry is string => entry !== null && entry.startsWith(key(name)))
  function read<T>(name: string): T | null {
    const value = storage.getItem(key(name))
    return value ? JSON.parse(value) as T : null
  }
  const write = (name: string, value: unknown) => storage.setItem(key(name), JSON.stringify(value))

  function clearDraft() {
    const draftKey = tabStorage.getItem(key('active-draft'))
    if (draftKey) storage.removeItem(draftKey)
    tabStorage.removeItem(key('active-draft'))
  }

  return {
    getChild: (child: string) => read<ChildProgress>(`child:${child}`),
    saveChild: (child: string, progress: ChildProgress) => write(`child:${child}`, progress),
    nextAssignment: (round: number) => keys('child:')
      .map((entry) => JSON.parse(storage.getItem(entry)!) as ChildProgress)
      .filter((progress) => progress.round === round)
      .reduce((next, progress) => Math.max(next, progress.assignment + 1), 0),
    clearDraft,
    saveDraft(id: string, draft: SessionDraft) {
      if (testing) return
      const draftKey = key(`draft:${id}`)
      tabStorage.setItem(key('active-draft'), draftKey)
      storage.setItem(draftKey, JSON.stringify(draft))
    },
    enqueue(id: string, session: CompletedSession) {
      if (testing) return
      if (Object.keys(session.responses).length !== 10) throw new Error('施測資料尚未完成')
      write(`pending:${id}`, session)
    },
    pendingIds: () => testing ? [] : keys('pending:').map((entry) => entry.slice(key('pending:').length)),
    async upload(id: string) {
      if (testing) return
      const pending = read<CompletedSession>(`pending:${id}`)
      if (!pending) return
      // 已有收據代表上傳過，直接清掉 pending 即可（冪等）
      if (read(`receipt:${id}`)) {
        storage.removeItem(key(`pending:${id}`))
        return
      }
      // 建立 /children 記錄（已存在時靜默忽略）
      await ensureChild(pending.child_id, testing)
      // 寫入 /sessions/{id}
      const result = await uploadSession(id, pending, testing)
      write(`receipt:${id}`, { ...pending, uploaded_at: result.uploadedAt })
      storage.removeItem(key(`pending:${id}`))
    },
  }
}
