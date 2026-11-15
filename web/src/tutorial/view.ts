import { shape, speaker } from '../game/graphics.ts'

export const tutorialView = `
<main class="center-screen">
  <section class="tutorial-card">
    <h1>來練習一下</h1>
    <div class="demo" aria-hidden="true">
      <div class="demo-sound">${speaker}</div>
      <span class="demo-arrow">→</span>
      <div class="demo-choice">
        ${shape({ color: 'blue', shape: 'circle', size: 'large' })}
        <span class="demo-pointer"><svg viewBox="0 0 24 24" fill="none"><path d="M8 12V5a1.5 1.5 0 0 1 3 0v5l1.3-.7c1-.5 2.2.2 2.2 1.2 1.1-.7 2.5.1 2.5 1.4 1.1-.5 2.3.2 2.3 1.5v2c0 3.6-2.5 6.1-5.9 6.1h-1.1c-2 0-3.7-1-4.7-2.5l-3-4.5a1.6 1.6 0 0 1 2.4-2.1l1 1Z" fill="white" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/></svg></span>
      </div>
    </div>
    <p>聽完聲音，再點一下圖片。</p>
    <button class="button primary" id="try-practice">開始練習 <span aria-hidden="true">→</span></button>
  </section>
</main>`
