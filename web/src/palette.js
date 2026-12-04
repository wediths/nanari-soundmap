/* 무드 색 16칸 (A~P, 2026-12-04). [밝은 화면 색, 어두운 화면 색]
   A~J는 지금까지 쓰던 색 그대로. K~P는 기존 색과 가장 잘 구분되는 순서로 더함(K, L이 먼저 쓰임).
   관리자 화면에서 무드 색을 정하지 않았거나(서버 기본 회색) 어두운 화면 색이 비어 있으면 이 표를 씀 */
export const PALETTE = {
  A: ['#6541f2', '#98a2f1'], B: ['#ff4242', '#f3705e'], C: ['#ff9200', '#fcbe54'], D: ['#008dcf', '#92adc4'],
  E: ['#00bf40', '#66d2b2'], F: ['#e846cd', '#fda1b2'], G: ['#9c5800', '#c7ab94'], H: ['#ff9b61', '#fbc49e'],
  I: ['#48ad00', '#acde9b'], J: ['#878a93', '#c0c0c7'], K: ['#6c3a7e', '#e6c1f5'], L: ['#04707c', '#90e0ec'],
  M: ['#827f00', '#b2b04f'], N: ['#e26b1b', '#e89265'], O: ['#786107', '#e4d094'], P: ['#7885f8', '#c5cefc'],
}
/* 서버가 새 무드에 넣는 기본 회색: 이 값이면 아직 색을 정하지 않은 것으로 봄 */
export const UNSET = '#9a9a9a'
const s2l = (c) => (c /= 255) <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
const l2s = (v) => Math.round(255 * Math.min(1, Math.max(0, v <= 0.0031308 ? v * 12.92 : 1.055 * v ** (1 / 2.4) - 0.055)))
/* 표에 없는 밝은 화면 색만 있을 때: 같은 색상(hue)으로 어두운 화면용 밝은 색을 만듦 (OKLCH 밝기 0.8, 채도 0.11 이하) */
export function darkFrom(hex) {
  const [r, g, b] = [1, 3, 5].map((k) => s2l(parseInt(hex.slice(k, k + 2), 16)))
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b), m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b), s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
  const A = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s, B = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
  const h = Math.atan2(B, A)
  for (let C = Math.min(0.11, Math.hypot(A, B)); C >= 0; C -= 0.005) {
    const a = C * Math.cos(h), bb = C * Math.sin(h), L = 0.8
    const l3 = (L + 0.3963377774 * a + 0.2158037573 * bb) ** 3, m3 = (L - 0.1055613458 * a - 0.0638541728 * bb) ** 3, s3 = (L - 0.0894841775 * a - 1.2914855480 * bb) ** 3
    const o = [4.0767416621 * l3 - 3.3077115913 * m3 + 0.2309699292 * s3, -1.2684380046 * l3 + 2.6097574011 * m3 - 0.3413193965 * s3, -0.0041960863 * l3 - 0.7034186147 * m3 + 1.7076127010 * s3]
    if (o.every((v) => v >= -0.001 && v <= 1.001)) return '#' + o.map((v) => l2s(v).toString(16).padStart(2, '0')).join('')
  }
  return '#c0c0c7'
}
/* 무드 하나의 [밝은 색, 어두운 색] */
export function moodColors(id, color, colorDark) {
  const p = PALETTE[id] || ['#878a93', '#c0c0c7']
  const light = !color || color.toLowerCase() === UNSET ? p[0] : color
  if (colorDark) return [light, colorDark]
  const same = Object.values(PALETTE).find((q) => q[0] === light.toLowerCase())
  return [light, same ? same[1] : darkFrom(light)]
}
