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
  circle: '<circle cx="50" cy="50" r="35"/>',
  square: '<rect x="17" y="17" width="66" height="66" rx="4"/>',
  triangle: '<path d="M50 12 90 84H10Z" stroke-linejoin="round" stroke-width="4"/>',
  star: '<path d="m50 8 12 27 30 3-23 20 7 30-26-16-26 16 7-30L8 38l30-3Z"/>',
  heart: '<path d="M50 87 14 51C-8 24 24 4 50 29 76 4 108 24 86 51Z"/>',
}
const sizes: Record<Features['size'], number> = { small: Math.sqrt(0.35), medium: Math.sqrt(0.65), large: 1 }

export function shape({ color, shape, size }: Features): string {
  const scale = sizes[size]
  return `<svg viewBox="0 0 100 100" aria-hidden="true"><g fill="${fills[color]}" stroke="${fills[color]}" transform="translate(50 50) scale(${scale}) translate(-50 -50)">${paths[shape]}</g></svg>`
}

export const speaker = '<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 9v6h4l5 4V5L7 9H3Z"/><path d="M16 9a4 4 0 0 1 0 6m2.8-8a7 7 0 0 1 0 10"/></svg>'

export const rabbit = `<svg viewBox="0 0 100 100" aria-hidden="true" fill="#aa83d3">${illustrations.rabbit}</svg>`
export const wateringCan = `<svg viewBox="0 0 100 100" aria-hidden="true" fill="#49a3ab" stroke="#327f8a">${illustrations.watering_can}</svg>`
