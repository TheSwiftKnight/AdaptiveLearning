import { readFileSync, writeFileSync } from 'node:fs'
import type { Item } from '../src/types/index.ts'
const content = new URL('../../content/', import.meta.url)
const bank: { items: Item[] } = JSON.parse(readFileSync(new URL('question_bank.json', content), 'utf8'))
const prompts = new Map<string, Set<string>>()
for (const item of bank.items) {
  const paths = prompts.get(item.prompt_text) ?? new Set<string>()
  paths.add(`content/${item.audio_ref}`)
  prompts.set(item.prompt_text, paths)
}
const rows = ['prompt_text\taudio_paths', ...Array.from(prompts, ([prompt, paths]) =>
  [prompt, [...paths].join('; ')].join('\t'))]
writeFileSync(new URL('tts-scripts.tsv', content), '\uFEFF' + rows.join('\n') + '\n')
console.log(`已匯出 ${prompts.size} 種不重複指令；每列生成一次，依 audio_paths 放置或複製音檔`)
