/* 지도 데이터: 서버 API(/api/map)에서 받고, 실패하면 함께 올린 정적 사본(./map.json)을 씀 (ID-06, ID-26).
   main.js 가 읽는 모양(SONGS · HL · IDS · LINKS · MOOD · MOOD_L)으로 바꿔 채운 뒤 main.js 를 연다(entry.js). */

import { moodColors } from './palette.js'

/* 빌드 때 정함: esbuild --define:__MAP_API__='"https://…/api/map"' */
const API = typeof __MAP_API__ !== 'undefined' ? __MAP_API__ : 'https://soundmap-api.nanari.today/api/map'
const API_WAIT = 6000

export const SONGS = []
export const HL = []
export const IDS = []
export const LINKS = []   // 곡마다 음원 서비스 주소 7칸 (main.js 의 SVC 순서), 없으면 0
export const MOOD = {}    // 무리 글자 → [이름, 다크 색]
export const MOOD_L = {}  // 무리 글자 → 라이트 색
export const MAP = { source: '', version: null }

async function get(url, ms) {
  const ac = new AbortController()
  const t = setTimeout(() => ac.abort(), ms)
  try {
    // no-cache: 브라우저에 저장해 둔 지도가 있어도 매번 서버에 바뀌었는지 묻는다(안 바뀌었으면 304로 짧게 끝남).
    // 이게 없으면 서버의 stale-while-revalidate 때문에 새 판을 공개해도 최대 10분 남짓 옛 판이 보일 수 있다.
    const r = await fetch(url, { signal: ac.signal, credentials: 'omit', cache: 'no-cache' })
    if (!r.ok) throw new Error(url + ' ' + r.status)
    return await r.json()
  } finally { clearTimeout(t) }
}

const hex = (h) => [1, 3, 5].map((k) => parseInt(h.slice(k, k + 2), 16))
const toHex = (c) => '#' + c.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')
/* 경계 곡은 섞는 비율만큼 옆 무리 색 쪽으로 (ID-25) */
const blend = (a, b, r) => { const x = hex(a), y = hex(b); return toHex(x.map((v, k) => v + (y[k] - v) * r)) }

const SVC_KEYS = ['melon', 'genie', 'bugs', 'flo', 'ytmusic', 'spotify', 'apple']
const HL_KIND = { mv: 'L', audio: 'A' }
const HL_LEN = 30  // 끝이 없으면 시작 + 30초 (BD-71)

function fill(d) {
  if (!d || !Array.isArray(d.songs) || !Array.isArray(d.clusters) || !d.songs.length) throw new Error('지도 데이터 형식이 맞지 않음')
  for (const c of d.clusters) {
    /* 무드 최대 16개(A~P) 대비: 색을 아직 정하지 않았거나 어두운 화면 색이 없으면 palette.js의 표로 채움 */
    const [light, dark] = moodColors(c.id, c.color, c.color_dark)
    MOOD[c.id] = [c.name, dark]
    MOOD_L[c.id] = light
  }
  const idx = new Map(d.songs.map((s, i) => [s.id, i]))
  for (const s of d.songs) {
    const own = MOOD[s.cluster][1], m = s.mix
    const D = m && MOOD[m.with] ? blend(own, MOOD[m.with][1], m.ratio) : own
    const L = m && MOOD_L[m.with] ? blend(MOOD_L[s.cluster], MOOD_L[m.with], m.ratio) : MOOD_L[s.cluster]
    SONGS.push({
      t: s.title, al: s.album, yr: s.year, x: s.p2[0], y: s.p2[1], s: s.size, cl: s.cluster,
      L, D, solo: s.kind === 'solo' ? 1 : 0, tags: s.tags || [],
      desc: typeof s.lyric_desc === 'string' ? s.lyric_desc.trim() : '',  // 가사 해설(곡마다 하나, 2026-12-05). 없으면 태그를 누를 수 없음
      nb: (s.near || []).map((id) => idx.get(id)).filter((j) => j !== undefined),
      links: s.links || {},
    })
    const h = s.highlight
    HL.push(h && h.video ? [h.video, h.start, h.end == null ? h.start + HL_LEN : h.end, HL_KIND[h.type] || 'A'] : null)
    IDS.push(s.id)
    LINKS.push(SVC_KEYS.map((k) => { const u = (s.links || {})[k]; return typeof u === 'string' && u.startsWith('https://') ? u : 0 }))
  }
  MAP.version = d.version || null
}

export async function loadMap() {
  try {
    fill(await get(API, API_WAIT)); MAP.source = 'api'
  } catch (e) {
    fill(await get('./map.json', 15000)); MAP.source = 'static'
  }
}
