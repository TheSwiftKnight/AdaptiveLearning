/**
 * Firebase 初始化與 Realtime Database 寫入封裝。
 *
 * 設計原則：
 * - 測試版（testing=true）呼叫任何函式都是 no-op，不觸碰 DB。
 * - 設定值全部從 VITE_FIREBASE_* 環境變數讀取，不寫死在原始碼。
 * - 本機開發設 VITE_USE_EMULATOR=true 後，自動連 localhost:9000。
 */

import { initializeApp, type FirebaseApp } from 'firebase/app'
import {
  getDatabase,
  ref,
  set,
  serverTimestamp,
  connectDatabaseEmulator,
  type Database,
} from 'firebase/database'
import type { CompletedSession } from '../types/index.ts'
import type { SelectionDiagnostics } from '../adaptive/diagnostics.ts'

// ── 型別定義 ──────────────────────────────────────────────────────────────────

export interface UploadResult {
  ok: true
  uploadedAt: number
}

// ── 初始化（lazy singleton）────────────────────────────────────────────────────

let app: FirebaseApp | undefined
let db: Database | undefined

function getDb(): Database {
  if (db) return db

  const config = {
    apiKey: import.meta.env.VITE_FIREBASE_API_KEY as string,
    authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN as string,
    databaseURL: import.meta.env.VITE_FIREBASE_DATABASE_URL as string,
    projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID as string,
    messagingSenderId: import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID as string,
    appId: import.meta.env.VITE_FIREBASE_APP_ID as string,
  }

  // 確認必要欄位存在（開發時快速排錯）
  if (!config.databaseURL) {
    throw new Error(
      '[firebase] VITE_FIREBASE_DATABASE_URL 未設定。\n' +
      '請複製 web/.env.example 為 web/.env.local（亦相容根目錄 .env.local），填入 Firebase Console 的設定值。',
    )
  }

  app = initializeApp(config)
  db = getDatabase(app)

  if (import.meta.env.DEV || import.meta.env.VITE_USE_EMULATOR === 'true') {
    connectDatabaseEmulator(db, '127.0.0.1', 9000)
  }

  return db
}

// ── 公開 API ──────────────────────────────────────────────────────────────────

/**
 * 把完成的 session 一次寫入 /sessions/{session_id}。
 *
 * @param sessionId  session 的唯一識別碼（由呼叫端產生）
 * @param session    完整的 CompletedSession 物件
 * @param testing    測試版時傳 true，直接 return，不寫 DB
 * @throws           網路或規則拒絕時拋出 Error，讓呼叫端處理重送
 */
export async function uploadSession(
  sessionId: string,
  session: CompletedSession,
  testing: boolean,
): Promise<UploadResult> {
  if (testing) {
    // 測試版：no-op，只回傳假時間戳
    return { ok: true, uploadedAt: Date.now() }
  }

  const database = getDb()
  const sessionRef = ref(database, `sessions/${sessionId}`)

  // uploaded_at 由 ServerValue.TIMESTAMP 填入，讓 DB 伺服器決定時間
  const payload = {
    ...session,
    uploaded_at: serverTimestamp(),
  }

  await set(sessionRef, payload)

  return { ok: true, uploadedAt: Date.now() }
}

/** Called only after the corresponding completed responses have uploaded. */
export async function uploadDiagnostics(id: string, payload: SelectionDiagnostics, testing: boolean) {
  if (testing) return
  await set(ref(getDb(), `selection_diagnostics/${id}`), { ...payload, uploaded_at: serverTimestamp() })
}

/**
 * 建立 /children/{child_id} 記錄（選用，僅正式版使用）。
 * 若該節點已存在（!data.exists() 規則），DB 會拒絕寫入，此函式捕捉後靜默忽略。
 */
export async function ensureChild(childId: string, testing: boolean): Promise<void> {
  if (testing) return

  const database = getDb()
  const childRef = ref(database, `children/${childId}`)

  try {
    await set(childRef, { created_at: serverTimestamp() })
  } catch {
    // 已存在時 DB rules 會拒絕，視為成功
  }
}
