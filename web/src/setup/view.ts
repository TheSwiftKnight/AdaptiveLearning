import { rabbit, shape, wateringCan } from '../game/graphics.ts'
import { testers } from './testers.ts'

const introView = `
  <section class="intro" aria-labelledby="intro-title">
    <div class="intro-art" aria-hidden="true">
      <span class="art-tile tile-circle">${shape({ color: 'blue', shape: 'circle', size: 'large' })}</span>
      <span class="art-tile tile-triangle">${shape({ color: 'yellow', shape: 'triangle', size: 'large' })}</span>
      <span class="art-tile tile-square">${shape({ color: 'green', shape: 'square', size: 'large' })}</span>
      <span class="art-tile tile-rabbit">${rabbit}</span>
      <span class="art-tile tile-can">${wateringCan}</span>
    </div>
    <div class="intro-copy">
      <h1 id="intro-title">圖形尋寶</h1>
      <p>聽聽看，再找一找。</p>
    </div>
  </section>
`

export function homeView(testOnly: boolean) {
  return `
<main class="setup-layout home-layout">
  ${introView}
  <section class="setup-panel" aria-labelledby="mode-title">
    <h2 id="mode-title">選擇版本</h2>
    <div class="mode-options">
      ${testOnly ? '' : `<div class="mode-option">
        <button type="button" id="enter-preview" class="button primary full">進入正式版 <span aria-hidden="true">→</span></button>
        <p>完成 10 題後上傳施測紀錄。</p>
      </div>`}
      <div class="mode-option">
        <button type="button" id="enter-test" class="button secondary full">進入測試版 <span aria-hidden="true">→</span></button>
        <p>供開發者測試，作答資料不會上傳。</p>
      </div>
    </div>
  </section>
</main>`
}

export function setupView(testing: boolean, localEmulator = false) {
  return `
<main class="setup-layout">
  ${introView}
  <section class="setup-panel" aria-labelledby="setup-title">
    <h2 id="setup-title">施測設定</h2>
    <form id="setup-form">
      <div class="field">
        <label for="tester">施測者</label>
        <select id="tester" name="tester" required>
          <option value="" disabled selected>選擇施測者</option>
          ${testers.map((tester) => `<option value="${tester.id}">${tester.name}</option>`).join('')}
        </select>
      </div>
      <fieldset class="field">
        <legend>年齡</legend>
        <div class="segmented">
          ${[3, 4, 5].map((years) => `<label><input type="radio" name="years" value="${years}" required><span>${years} 歲</span></label>`).join('')}
        </div>
      </fieldset>
      <div class="field">
        <label for="months">月份</label>
        <select id="months" name="months" required>
          <option value="" disabled selected>選擇幾個月</option>
          ${Array.from({ length: 12 }, (_, month) => `<option value="${month}">${month} 個月</option>`).join('')}
        </select>
      </div>
      <fieldset class="field">
        <legend>施測輪次</legend>
        <div class="segmented">
          <label><input type="radio" name="round" value="1" checked><span>Round 1</span></label>
          <label><input type="radio" name="round" value="2" ${testing || localEmulator ? '' : 'disabled'}><span>Round 2</span></label>
        </div>
        ${testing ? '' : localEmulator ? '<small>本機 Emulator 驗收，可測 Round 2。</small>' : '<small>目前僅開放 Round 1。</small>'}
      </fieldset>
      <fieldset class="field" id="round2-order" hidden disabled>
        <legend>Round 2 施測順序</legend>
        <div class="segmented">
          <label><input type="radio" name="first-condition" value="A" required><span>A → B</span></label>
          <label><input type="radio" name="first-condition" value="B" required><span>B → A</span></label>
        </div>
        <small>A 為固定選題，B 為適性選題。</small>
      </fieldset>
      <div class="field">
        <div class="condition-label" id="condition-label">目前施測條件</div>
        <div class="condition-summary" aria-labelledby="condition-label" role="status">
          <strong id="condition"></strong>
          <small id="assignment"></small>
        </div>
      </div>
      <p class="form-error" id="setup-error" role="alert" hidden></p>
      <button class="button primary full" type="submit">開始操作教學 <span aria-hidden="true">→</span></button>
    </form>
    <div id="delivery-controls"></div>
    <button class="home-link" id="setup-home" type="button">← 回首頁</button>
  </section>
</main>`
}

export const conditionLabels = { R1: 'R1 · 資料蒐集', A: 'A · 固定選題', B: 'B · 適性選題' }
