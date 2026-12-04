/* 이용 기록 (2026-12-04): 곡 고르기 · 재생 · 다른 앱에서 듣기 같은 동작을 모아 API 서버(/api/events)로 보낸다.
   개인을 알아볼 수 있는 값은 보내지 않는다(IP는 서버가 저장하지 않고, 쿠키 · 브라우저 정보도 쓰지 않음).
   sid 는 탭마다 새로 만드는 임의 값이라 방문 한 번을 묶을 뿐 다음 방문과 이어지지 않는다.
   보내기에 실패해도 화면에는 아무 영향이 없다. */

const API = typeof __MAP_API__ !== 'undefined' ? __MAP_API__ : 'https://soundmap-api.nanari.today/api/map'
const URL_EV = API.replace(/\/api\/map$/, '/api/events')
const FLUSH_MS = 8000

/* 운영자 기기는 기록에서 빼기 (2026-12-04): 주소 끝에 ?nt=1 을 붙여 한 번 열면 그 브라우저는 이후 기록을 보내지 않는다.
   ?nt=0 으로 열면 다시 보낸다. 주소창에서 nt 는 바로 지운다. */
const NO_TRACK = (() => {
  try {
    const u = new URL(location.href), q = u.searchParams.get('nt')
    if (q === '1') localStorage.setItem('sm-no-track', '1')
    else if (q === '0') localStorage.removeItem('sm-no-track')
    if (q !== null) { u.searchParams.delete('nt'); history.replaceState(history.state, '', u.pathname + u.search + u.hash) }
    return localStorage.getItem('sm-no-track') === '1'
  } catch (e) { return false }
})()
const MAX_BATCH = 30

const sid = (() => {
  try {
    let v = sessionStorage.getItem('sm-sid')
    if (!v) { v = Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(36).padStart(2, '0')).join('').slice(0, 20); sessionStorage.setItem('sm-sid', v) }
    return v
  } catch (e) { return Math.random().toString(36).slice(2, 14) + Date.now().toString(36) }
})()
const dev = () => (innerWidth >= 900 || (innerWidth >= 640 && innerHeight < 520) ? 'd' : 'm')

let queue = [], timer = 0

function flush() {
  clearTimeout(timer); timer = 0
  while (queue.length) {
    const body = JSON.stringify({ sid, dev: dev(), ev: queue.splice(0, MAX_BATCH) })
    const blob = new Blob([body], { type: 'text/plain' })
    let ok = false
    try { ok = navigator.sendBeacon && navigator.sendBeacon(URL_EV, blob) } catch (e) {}
    if (!ok) { try { fetch(URL_EV, { method: 'POST', body, mode: 'no-cors', keepalive: true, credentials: 'omit' }).catch(() => {}) } catch (e) {} }
  }
}

/* k: 종류(visit · select · play · listen_open · listen), s: 곡 번호, v: 고른 경로, svc: 음원 서비스 */
export function track(k, extra) {
  if (NO_TRACK) return
  queue.push(Object.assign({ k }, extra || {}))
  if (queue.length >= MAX_BATCH) flush()
  else if (!timer) timer = setTimeout(flush, FLUSH_MS)
}

addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') flush() })
addEventListener('pagehide', flush)
