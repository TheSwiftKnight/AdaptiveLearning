import { FEATURE_NAMES, MODEL_SHA256, MODEL_VERSION, SELECTION_POLICY, type Decision } from './lr.ts'

export function decisionEvidence(decision: Decision) {
  return {
    seq_num: decision.seq_num, history_count: decision.history_count, elapsed_ms: decision.elapsed_ms, target_probability: decision.target_probability,
    selected_question_id: decision.selected.item.item_id,
    candidates: decision.candidates.map((row) => ({
      question_id: row.item.item_id, level: row.item.level, p_correct: row.p_correct,
      distance: row.distance, values: row.values,
    })),
  }
}

export function inspectView(decision: Decision): string {
  const rows = [...decision.candidates].sort((a, b) => a.distance - b.distance)
  return `<details class="lr-inspect" id="lr-inspect" open>
    <summary>LR 整合檢查 · 第 ${decision.seq_num} 題</summary>
    <p>已核對交付 SHA-256 · 目標 ${(decision.target_probability * 100).toFixed(0)}% · 同場歷史 ${decision.history_count} 題 · 計算 ${decision.elapsed_ms.toFixed(3)} ms</p>
    <p>模型版本：<code id="lr-model-version">${MODEL_VERSION}</code></p>
    <p>SHA-256：<code>${MODEL_SHA256}</code></p>
    <p>政策：${SELECTION_POLICY}；選擇距離目標最近的題目，同分隨機。</p>
    <p>已選：<strong id="lr-selected">${decision.selected.item.item_id}</strong>，預測答對率 <strong id="lr-probability">${(decision.selected.p_correct * 100).toFixed(3)}%</strong></p>
    <div class="lr-table"><table><thead><tr><th>題號</th><th>關卡</th><th>預測答對率</th><th>距離 ${(decision.target_probability * 100).toFixed(0)}%</th><th>選中</th></tr></thead><tbody>
    ${rows.map((row) => `<tr ${row === decision.selected ? 'class="lr-chosen"' : ''}><td>${row.item.item_id}</td><td>${row.item.level}</td><td>${(row.p_correct * 100).toFixed(3)}%</td><td>${(row.distance * 100).toFixed(3)} 個百分點</td><td>${row === decision.selected ? '✓' : ''}</td></tr>`).join('')}
    </tbody></table></div>
    <details><summary>所選題目的 15 欄答前特徵</summary><pre>${JSON.stringify(Object.fromEntries(FEATURE_NAMES.map((name, i) => [name, decision.selected.values[i]])), null, 2)}</pre></details>
  </details>`
}
