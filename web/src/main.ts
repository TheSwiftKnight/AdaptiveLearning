import './style.css'
import mockModel from '../../models/item_params_mock_v1.json'
import { version as appVersion } from '../package.json'
import { estimateAbility, probability, selectMostInformative, type Observation } from './adaptive/irt.ts'
import { questionAudio } from './game/audio.ts'
import { shape, speaker } from './game/graphics.ts'
import { createLocalStore, type ChildProgress } from './session/local.ts'
import { createTesterLogStore, sendTesterLog } from './session/tester-log.ts'
import { testers } from './setup/testers.ts'
import { adaptivePool, fixedPlan, nextCondition, round2Order } from './setup/plans.ts'
import { conditionLabels, homeView, setupView } from './setup/view.ts'
import { tutorialView } from './tutorial/view.ts'
import type { CompletedSession, Item, Response, SessionDraft, Setup } from './types/index.ts'

const app = document.querySelector<HTMLDivElement>('#app')!
const testOnly = import.meta.env.MODE === 'testing' || /^\/test(?:\/|$)/.test(location.pathname)
const base = import.meta.env.BASE_URL
const sessionLength = 10
const difficulty = mockModel.difficulty_by_level as Record<number, number>

interface ActiveSession {
  id: string
  testerId: string
  draft: SessionDraft
  progress: ChildProgress
  plan: Item[]
  history: Observation[]
}

let testing: boolean | undefined
let store: ReturnType<typeof createLocalStore>
let testerLog: ReturnType<typeof createTesterLogStore>
let selectedTester = ''
let bank: { bank_version: string; items: Item[] }
let active: ActiveSession | undefined
let audio: ReturnType<typeof questionAudio> | undefined
let feedbackAudio: HTMLAudioElement | undefined
let nextTimer: number | undefined
let lastSetup: Setup | undefined

function element<T extends HTMLElement = HTMLElement>(id: string): T {
  return document.getElementById(id) as T
}

function layout(content: string, inSession = false) {
  app.innerHTML = `
    <header class="topbar">
      <span class="wordmark"><span aria-hidden="true" class="brand-mark"><i></i><i></i><i></i><i></i></span> 圖形尋寶</span>
      ${testing === undefined ? '' : `<span class="mode ${testing ? 'test-mode' : ''}">${testing ? '測試版' : '正式版'}</span>`}
    </header>
    ${inSession ? '<div id="discard-zone" class="discard-zone" aria-hidden="true"></div>' : ''}
    ${content}
    ${inSession ? `<dialog id="discard-dialog">
      <form method="dialog">
        <h2>作廢這次施測？</h2>
        <p>本次作答將會丟棄。</p>
        <div class="dialog-actions">
          <button class="button secondary" value="continue" autofocus>繼續作答</button>
          <button class="button danger" value="discard">確認作廢</button>
        </div>
      </form>
    </dialog>` : ''}`
  if (inSession) attachDiscard()
}

function attachDiscard() {
  const zone = element('discard-zone')
  const dialog = element<HTMLDialogElement>('discard-dialog')
  let hold: number | undefined
  const cancel = () => { window.clearTimeout(hold) }
  zone.addEventListener('pointerdown', (event) => {
    if (!event.isPrimary || event.button !== 0) return
    cancel()
    hold = window.setTimeout(() => {
      if (dialog.isConnected && !dialog.open && !zone.hidden) {
        dialog.returnValue = 'continue'
        dialog.showModal()
      }
    }, 3000)
  })
  for (const name of ['pointerup', 'pointercancel', 'pointerleave']) zone.addEventListener(name, cancel)
  zone.addEventListener('contextmenu', (event) => event.preventDefault())
  dialog.addEventListener('close', () => {
    if (dialog.returnValue !== 'discard') return
    stopSession()
    showSetup('本次施測已作廢。')
  })
}

function stopSession() {
  window.clearTimeout(nextTimer)
  audio?.dispose()
  audio = undefined
  feedbackAudio?.pause()
  feedbackAudio = undefined
  active = undefined
  store.clearDraft()
}

function showHome() {
  lastSetup = undefined
  testing = undefined
  layout(homeView(testOnly))

  function enter(isTesting: boolean) {
    testing = isTesting
    store = createLocalStore(isTesting, localStorage, sessionStorage)
    testerLog = createTesterLogStore(isTesting, localStorage,
      (record) => sendTesterLog(import.meta.env.VITE_TESTER_LOG_URL ?? '', record))
    store.clearDraft()
    showSetup()
  }

  element('enter-test').addEventListener('click', () => enter(true))
  element('enter-preview')?.addEventListener('click', () => enter(false))
}

function showSetup(message = '') {
  layout(setupView(Boolean(testing)))
  const form = element<HTMLFormElement>('setup-form')
  const months = element<HTMLSelectElement>('months')
  const tester = element<HTMLSelectElement>('tester')
  tester.value = selectedTester
  tester.disabled = Boolean(lastSetup)
  const orderField = element<HTMLFieldSetElement>('round2-order')
  const condition = element('condition')
  const assignment = element('assignment')
  const error = element('setup-error')
  const round = (): 1 | 2 => testing
    ? lastSetup?.round ?? Number(new FormData(form).get('round')) as 1 | 2
    : 1
  const currentProgress = (): ChildProgress => {
    if (lastSetup) {
      const saved = store.getChild(lastSetup.child_id)
      if (saved) return saved
    }
    const selectedOrder = orderField.querySelector<HTMLInputElement>('input:checked')?.value
    return {
      round: round(),
      assignment: store.nextAssignment(round()),
      firstCondition: round() === 2 && (selectedOrder === 'A' || selectedOrder === 'B') ? selectedOrder : undefined,
      seen: [],
      completed: [],
    }
  }
  const showError = (text: string) => {
    error.textContent = text
    error.hidden = !text
  }

  if (lastSetup) {
    const years = Math.floor(lastSetup.age_month / 12)
    months.value = String(lastSetup.age_month % 12)
    form.querySelector<HTMLInputElement>(`[name=years][value="${years}"]`)!.checked = true
    form.querySelector<HTMLInputElement>(`[name=round][value="${lastSetup.round}"]`)!.checked = true
    form.querySelectorAll('fieldset').forEach((field) => { field.disabled = true })
    months.disabled = true
  }

  function updateConditions() {
    const progress = currentProgress()
    orderField.hidden = round() !== 2
    orderField.disabled = orderField.hidden || Boolean(lastSetup)
    if (round() === 2 && !lastSetup && !progress.firstCondition) {
      condition.textContent = '尚未選擇順序'
      assignment.textContent = '請選擇先做 A 或 B。'
      return
    }
    const next = nextCondition(progress)
    const order = round2Order(progress)
    if (!orderField.hidden && lastSetup) {
      orderField.querySelector<HTMLInputElement>(`[value="${order[0]}"]`)!.checked = true
    }
    condition.textContent = next ? conditionLabels[next] : '已完成'
    assignment.textContent = round() === 2
      ? `依 ${order.join(' → ')} 順序進行，目前第 ${progress.completed.length + 1} 場。`
      : '依預先排好的題組進行。'
  }

  form.addEventListener('change', (event) => {
    showError('')
    if (event.target instanceof HTMLInputElement && ['round', 'first-condition'].includes(event.target.name)) {
      updateConditions()
    }
  })
  element('setup-home').addEventListener('click', showHome)

  form.addEventListener('submit', (event) => {
    event.preventDefault()
    const progress = currentProgress()
    const selected = nextCondition(progress)
    if (!selected) {
      showHome()
      return
    }
    if (selected === 'R1' && progress.assignment >= 140) {
      showError('本機的 140 份 Round 1 題組均已分派。')
      return
    }
    if (selected === 'B' && adaptivePool(bank.items, progress).length < sessionLength) {
      showError('這次施測的未作答題目已不足 10 題。')
      return
    }

    const fields = new FormData(form)
    const testerId = lastSetup ? selectedTester : String(fields.get('tester') ?? '')
    if (!testers.some((entry) => entry.id === testerId)) {
      showError('請選擇施測者。')
      return
    }
    const age = lastSetup?.age_month ?? Number(fields.get('years')) * 12 + Number(fields.get('months'))
    const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, '0')).join('')
    const setup: Setup = {
      child_id: lastSetup?.child_id ?? Array.from(crypto.getRandomValues(new Uint8Array(6)), (byte) => 'ABCDEFGHIJKLMNOPQRSTUVWXYZ23456789'[byte % 32]).join(''),
      age_month: age,
      round: round(),
      condition: selected,
      order_in_round2: selected === 'R1' ? null : progress.completed.length === 0 ? 1 : 2,
    }
    const session: ActiveSession = {
      id,
      testerId,
      progress,
      plan: selected === 'B' ? [] : fixedPlan(bank.items, progress, selected),
      history: [],
      draft: {
        ...setup,
        started_at: Date.now(),
        bank_version: bank.bank_version,
        model_version: selected === 'B' ? mockModel.model_version : null,
        app_version: appVersion,
        device: navigator.userAgent,
        responses: {},
      },
    }
    try {
      store.saveChild(setup.child_id, progress)
      store.saveDraft(session.id, session.draft)
    } catch {
      store.clearDraft()
      showError('無法儲存施測設定，請檢查瀏覽器儲存空間。')
      return
    }
    active = session
    selectedTester = testerId
    lastSetup = setup
    layout(tutorialView, true)
    element('try-practice').addEventListener('click', () => showQuestion(bank.items.find((item) => item.level === 0)!))
    element('try-practice').focus()
  })

  updateConditions()
  if (message) showError(message)
  if (!testing) showDeliveryControls()
}

function showDeliveryControls(message = '') {
  const root = element('delivery-controls')
  const pending = store.pendingIds()
  const logPending = testerLog.pendingIds()
  root.innerHTML = `
    <details class="delivery-details" ${pending.length || logPending.length || message ? 'open' : ''}>
      <summary>待上傳紀錄</summary>
      ${pending.length ? `<p>有 ${pending.length} 筆紀錄尚未上傳至資料庫。</p><button id="retry" class="button secondary" type="button">重新上傳</button>` : '<p>目前沒有待上傳的紀錄。</p>'}
      ${logPending.length ? `<p>有 ${logPending.length} 筆 Google Sheet 施測紀錄待登記。</p><button id="retry-log" class="button secondary" type="button">補送施測登記</button>` : ''}
      ${!import.meta.env.VITE_TESTER_LOG_URL ? '<p>Google Sheet 登記尚未啟用，完成後的登記資料會先保留在本機。</p>' : ''}
      <p id="retry-status" class="delivery-status" role="status"></p>
    </details>`
  element('retry-status').textContent = message
  element<HTMLButtonElement>('retry')?.addEventListener('click', async (event) => {
    (event.currentTarget as HTMLButtonElement).disabled = true
    const results = await Promise.allSettled(pending.map((id) => store.upload(id)))
    const failed = results.filter((result) => result.status === 'rejected').length
    await retryTesterLogs()
    if (!root.isConnected) return
    showDeliveryControls(failed ? `有 ${failed} 筆紀錄上傳失敗，請確認網路後再試。` : '所有紀錄已上傳成功。')
  })
  element<HTMLButtonElement>('retry-log')?.addEventListener('click', async (event) => {
    (event.currentTarget as HTMLButtonElement).disabled = true
    await retryTesterLogs()
    if (root.isConnected) showDeliveryControls(testerLog.pendingIds().length
      ? '仍有施測登記待補送，請確認網路、登記網址，及對應的資料庫紀錄已上傳。'
      : 'Google Sheet 施測登記已全部完成。')
  })
}

async function retryTesterLogs() {
  // A Sheet retry must never resend a completed Firebase write.
  for (const id of testerLog.pendingIds()) {
    if (store.isUploaded(id)) {
      try { await testerLog.upload(id) } catch { /* Retain for manual retry. */ }
    }
  }
}

function parameters(item: Item) {
  return { difficulty: difficulty[item.level], optionCount: item.n_options }
}

function showNextQuestion() {
  if (!active) return
  const { draft, history, progress, plan } = active
  const count = Object.keys(draft.responses).length
  const item = draft.condition === 'B'
    ? selectMostInformative(estimateAbility(history).theta,
        adaptivePool(bank.items, progress).map((candidate) => ({ ...parameters(candidate), candidate })), Math.random)?.candidate
    : plan[count]
  if (item) showQuestion(item)
}

function showQuestion(item: Item) {
  const session = active!
  const { draft, progress, history } = session
  const practice = item.level === 0
  const seq = Object.keys(draft.responses).length + 1
  if (!practice && seq === 1) draft.started_at = Date.now()
  let outcome: 'correct' | 'incorrect' | undefined

  audio?.dispose()
  layout(`
    <main class="game-screen grid-${item.n_options}">
      <div class="game-heading">
        <div class="game-step">
          <h1>${practice ? '練習時間' : `第 ${seq} 題<span> / ${sessionLength}</span>`}</h1>
          ${practice ? '' : `<progress aria-label="已完成題數" value="${seq - 1}" max="${sessionLength}"></progress>`}
        </div>
        <div class="audio-area">
          <button id="play-audio" class="button listen" type="button">${speaker}<span id="audio-label"></span></button>
          <p id="audio-status" role="status"></p>
        </div>
      </div>
      <div class="choices" id="choices" aria-label="圖形選項">
        ${item.options.map((option, index) =>
          `<button class="choice" type="button" aria-label="圖片 ${index + 1}" disabled>${shape(option.features)}</button>`).join('')}
      </div>
    </main>`, true)
  const presentedAt = Date.now()
  const choices = Array.from(element('choices').querySelectorAll('button'))
  const play = element<HTMLButtonElement>('play-audio')
  const sync = () => {
    play.disabled = player.playing || outcome !== undefined
    element('audio-label').textContent = player.playing ? '播放中' : player.ready ? '再聽一次' : '聽題目'
    element('audio-status').textContent = outcome ? (outcome === 'correct' ? '答對了' : '答錯了') : player.failed ? '題目語音缺少或無法播放，請施測者確認音檔。'
      : player.playing ? '先聽聲音' : player.ready ? '點一下圖片' : '按一下喇叭'
    for (const choice of choices) choice.disabled = !player.ready || outcome !== undefined
  }
  const player = questionAudio(base + item.audio_ref, sync)
  audio = player
  if (!practice && !progress.seen.includes(item.item_id)) {
    progress.seen.push(item.item_id)
    try {
      store.saveChild(draft.child_id, progress)
    } catch {
      stopSession()
      showSetup('無法儲存出題紀錄，本次施測已結束。')
      return
    }
  }

  play.addEventListener('click', () => { void player.play() })
  for (const [index, choice] of choices.entries()) {
    choice.addEventListener('click', () => {
      if (outcome || !player.ready || active !== session) return
      const responseTime = player.responseTime()!
      const selected = item.options[index]
      const correct = selected.option_id === item.correct_option_id
      outcome = correct ? 'correct' : 'incorrect'
      if (!practice && item.question_type !== 'practice') {
        const response: Response = {
          seq_num: seq,
          question_id: item.item_id,
          question_difficulty: item.level,
          question_type: item.question_type,
          n_options: item.n_options,
          selected_option: index,
          selected_option_id: selected.option_id,
          is_correct: correct,
          response_time: responseTime,
          audio_replays: player.replays,
          presented_at: presentedAt,
        }
        if (draft.condition === 'B') {
          const before = estimateAbility(history)
          const params = parameters(item)
          history.push({ ...params, correct: response.is_correct })
          const after = estimateAbility(history)
          Object.assign(response, {
            theta_before: before.theta, se_before: before.se,
            p_predicted: probability(before.theta, params),
            theta_after: after.theta, se_after: after.se,
          })
        }
        draft.responses[String(seq)] = response
        try {
          if (seq < sessionLength) store.saveDraft(session.id, draft)
        } catch {
          stopSession()
          showSetup('無法暫存作答，本次施測已結束。')
          return
        }
      }
      sync()
      choice.dataset.outcome = outcome
      const mark = document.createElement('span')
      mark.className = 'feedback-mark'
      mark.setAttribute('aria-hidden', 'true')
      mark.textContent = correct ? '✓' : '×'
      choice.append(mark)
      feedbackAudio = new Audio(base + `sounds/${outcome}.wav`)
      void feedbackAudio.play().catch(() => {})
      if (correct) celebrate()
      if (!practice && seq === sessionLength) {
        element('discard-zone').hidden = true
        void finish(session, correct ? 1800 : 700)
      } else {
        nextTimer = window.setTimeout(() => {
          feedbackAudio?.pause()
          feedbackAudio = undefined
          showNextQuestion()
        }, correct ? 1800 : 700)
      }
    })
  }
  sync()
  void player.play()
}

function celebrate() {
  const celebration = document.createElement('div')
  celebration.className = 'celebration'
  celebration.setAttribute('role', 'status')
  celebration.innerHTML = `<strong>答對了，你太棒了！</strong><div class="fireworks" aria-hidden="true">${Array.from({ length: 24 }, (_, i) => `<i style="--angle:${i * 137.5}deg;--distance:${90 + i % 5 * 26}px;--spark:${['#f4b740', '#e55457', '#367cdc', '#299d72'][i % 4]}">★</i>`).join('')}</div>`
  app.append(celebration)
}

async function finish(session: ActiveSession, feedbackMs: number) {
  const completed: CompletedSession = { ...session.draft, ended_at: Date.now() }
  const showEnd = (message: string, saved: boolean, canRetry = false) => {
    const hasNext = saved && nextCondition(session.progress) !== undefined
    layout(`
      <main class="center-screen">
        <section class="finish-card">
          <div class="finish-icon" aria-hidden="true">✓</div>
          <h1>尋寶完成！</h1>
          <p id="finish-status" role="status"></p>
          ${testing ? '<details class="result"><summary>查看本次測試紀錄</summary><pre id="result"></pre></details>' : ''}
          <div class="finish-actions">
            ${canRetry ? '<button class="button secondary" id="retry-save">再試一次</button>' : ''}
            ${hasNext ? '<button class="button primary" id="next-session">繼續第二場 <span aria-hidden="true">→</span></button>' : ''}
            <button class="button ${hasNext || canRetry ? 'secondary' : 'primary'}" id="finish-home">回首頁</button>
          </div>
        </section>
      </main>`)
    element('finish-status').textContent = message
    if (testing) element('result').textContent = JSON.stringify(completed, null, 2)
    element('finish-home').addEventListener('click', showHome)
    element('next-session')?.addEventListener('click', () => showSetup())
    element('retry-save')?.addEventListener('click', async (event) => {
      const button = event.currentTarget as HTMLButtonElement
      button.disabled = true
      const result = await saveAndSend()
      if (button.isConnected) showEnd(result.message, result.saved, !result.saved)
    })
  }

  async function saveAndSend() {
    let message = '已完成 10 題。'
    let saved = false
    try {
      testerLog.enqueue(session.id, completed, session.testerId)
      store.enqueue(session.id, completed)
      if (!session.progress.completed.includes(completed.condition)) session.progress.completed.push(completed.condition)
      store.saveChild(completed.child_id, session.progress)
      saved = true
    } catch {
      message = '本機儲存失敗。請釋放瀏覽器空間後再試一次。'
    }
    if (saved && !testing) {
      try {
        await store.upload(session.id)
        message = '資料已成功上傳至資料庫。'
        try {
          await testerLog.upload(session.id)
          message += 'Google Sheet 施測登記成功。'
        } catch {
          message += '施測登記尚未完成，可從設定畫面補送。'
        }
      } catch {
        message = '上傳失敗，可從正式版的施測設定重送。'
      }
    }
    return { message, saved }
  }

  const feedbackStarted = performance.now()
  const result = await saveAndSend()
  nextTimer = window.setTimeout(() => {
    if (active !== session) return
    stopSession()
    showEnd(result.message, result.saved, !result.saved)
  }, Math.max(0, feedbackMs - (performance.now() - feedbackStarted)))
}

window.addEventListener('pagehide', () => { if (active) stopSession() })
window.addEventListener('pageshow', (event) => { if (event.persisted && bank) showHome() })

async function init() {
  layout('<main class="center-screen"><p role="status">載入題庫中…</p></main>')
  try {
    if (!testOnly) createLocalStore(false, localStorage, sessionStorage).clearDraft()
    const response = await fetch(base + 'question_bank.json')
    if (!response.ok) throw new Error('Question bank unavailable')
    bank = await response.json()
    if (bank.bank_version !== mockModel.bank_version) throw new Error('Question bank version mismatch')
    showHome()
  } catch {
    layout('<main class="center-screen"><section class="finish-card"><h1>無法啟動遊戲</h1><p>請確認瀏覽器允許本機儲存，再重新載入。</p><button class="button primary" id="reload">重新載入</button></section></main>')
    element('reload').addEventListener('click', () => location.reload())
  }
}

void init()
