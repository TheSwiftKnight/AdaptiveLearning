import type { Features } from '../types/index.ts'

const fills: Record<Features['color'], string> = {
  red: '#e55457', blue: '#367cdc', yellow: '#ffc83c', green: '#299d72',
}
const illustrations = {
  rabbit: `<ellipse cx="37" cy="31" rx="10" ry="22" transform="rotate(-12 37 31)"/>
    <ellipse cx="63" cy="31" rx="10" ry="22" transform="rotate(12 63 31)"/>
    <ellipse cx="50" cy="62" rx="32" ry="25"/>
    <path d="M45 65h10l-5 5Z" fill="#392e32" stroke="none"/>
    <circle cx="38" cy="59" r="3" fill="#392e32" stroke="none"/>
    <circle cx="62" cy="59" r="3" fill="#392e32" stroke="none"/>`,
  watering_can: `<path d="M66 48h9a11 11 0 0 1 0 22h-9" fill="none" stroke-width="6"/>
    <path d="m38 61-20-18-8 7 28 26"/>
    <path d="M30 43h41v27a10 10 0 0 1-10 10H40a10 10 0 0 1-10-10Z"/>
    <path d="M41 43v-6a9 9 0 0 1 18 0v6" fill="none" stroke-width="6"/>`,
  fish: `<path d="M13 50c12-15 29-23 45-17 6 2 11 6 15 10l13-10v34L73 57c-4 4-9 8-15 10-16 6-33-2-45-17Z" stroke-linejoin="round" stroke-width="3"/>
    <circle cx="30" cy="48" r="3" fill="#392e32" stroke="none"/>`,
  umbrella: `<path d="M13 51a37 37 0 0 1 74 0H13Z" stroke-linejoin="round" stroke-width="3"/>
    <path d="M50 52v20a8 8 0 0 0 16 0" fill="none" stroke-width="6" stroke-linecap="round"/>
    <path d="M50 15v-3" stroke-width="4" stroke-linecap="round"/>`,
}

const paths: Record<Features['shape'], string> = {
  ...illustrations,
  dog: '<path d="M24 46h46v24H24Z M24 66v20h8V66 M40 66v20h8V66 M54 66v20h8V66 M68 66v20h8V66 M24 49 10 35v22l14 8 M65 30h24v29H65Z M66 32l-6-15 18 13 M88 32l6-15v24"/><circle cx="82" cy="39" r="2.5" fill="#29252b"/><path d="M84 50h8" stroke="#29252b" stroke-width="3"/>',
  cat: '<path d="M25 48h43v22H25Z M25 66v20h7V66 M38 66v20h7V66 M53 66v20h7V66 M66 66v20h7V66 M25 54C5 54 8 20 20 30"/><path d="m60 34 1-20 14 13 16-13v28Q76 62 60 42Z"/><circle cx="70" cy="36" r="2" fill="#29252b"/><circle cx="83" cy="36" r="2" fill="#29252b"/><path d="m74 43 4 4 4-4" fill="#29252b"/>',
  horse: '<path d="M20 43h44l8-26h16l6 25H77l-8 28H20Z M20 65v25h7V65 M33 65v25h7V65 M55 65v25h7V65 M67 65v25h7V65 M20 45 9 71V43Z M73 19V8l9 10"/><circle cx="84" cy="28" r="2.5" fill="#29252b"/>',
  duck: '<ellipse cx="44" cy="58" rx="30" ry="22"/><circle cx="70" cy="30" r="16"/><path d="m83 27 14 7-14 6 M32 76v14h12 M53 76v14h12 M16 51 5 38l4 24"/><path d="M23 53q20-14 34 2-12 23-31 8Z" fill="none" stroke="#29252b" stroke-width="2"/><circle cx="74" cy="27" r="2.5" fill="#29252b"/>',
  chicken: '<ellipse cx="48" cy="57" rx="28" ry="24"/><circle cx="70" cy="30" r="15"/><path d="m82 28 13 6-13 5 M36 78v12h11 M58 78v12h11 M23 49 7 28l-1 28 17 8 M61 18l1-11 8 7 8-8 4 14"/><path d="M29 51q18-9 30 6-10 18-24 8Z" fill="none" stroke="#29252b" stroke-width="2"/><circle cx="74" cy="28" r="2.5" fill="#29252b"/>',
  butterfly: '<path d="M47 45C0-15 0 60 34 56 2 94 43 99 48 62 M53 45C100-15 100 60 66 56 98 94 57 99 52 62Z"/><path d="M50 30v44 M48 43 36 36 M48 52 34 52 M48 61 36 69 M52 43 64 36 M52 52 66 52 M52 61 64 69 M49 31 39 15 M51 31 61 15" fill="none" stroke="#29252b" stroke-width="3"/><circle cx="50" cy="29" r="5" fill="#29252b"/>',
  circle: '<circle cx="50" cy="50" r="35"/>',
  square: '<rect x="17" y="17" width="66" height="66" rx="4"/>',
  triangle: '<path d="M50 12 90 84H10Z" stroke-linejoin="round" stroke-width="4"/>',
  star: '<path d="m50 8 12 27 30 3-23 20 7 30-26-16-26 16 7-30L8 38l30-3Z"/>',
  heart: '<path d="M50 87 14 51C-8 24 24 4 50 29 76 4 108 24 86 51Z"/>',
}
const sizes: Record<Features['size'], number> = { small: Math.sqrt(0.45), medium: Math.sqrt(0.7), large: 1 }

export function shape({ color, shape, size }: Features): string {
  const scale = sizes[size]
  return `<svg viewBox="0 0 100 100" aria-hidden="true"><g fill="${fills[color]}" stroke="${fills[color]}" transform="translate(50 50) scale(${scale}) translate(-50 -50)">${paths[shape]}</g></svg>`
}

export const speaker = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 9v6h4l5 4V5L7 9H3Z"/><path d="M16 9a4 4 0 0 1 0 6m2.8-8a7 7 0 0 1 0 10"/></svg>'

export const rabbit = `<svg viewBox="0 0 100 100" aria-hidden="true" fill="#aa83d3">${illustrations.rabbit}</svg>`
export const wateringCan = `<svg viewBox="0 0 100 100" aria-hidden="true" fill="#49a3ab" stroke="#327f8a">${illustrations.watering_can}</svg>`
