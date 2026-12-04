/* 첫 방문 사용법 안내 (2026-12-04)
   팝업 · 모달 대신 지도 위 '주석'으로 안내함: 짚을 곳 둘레에 등고선 고리를 두르고, 고리에서 안내 글까지 지시선을 이음.
   나머지 화면은 옅게 가라앉히되 막지는 않음(지도 · 버튼을 그대로 만질 수 있음).
   처음 왔는지는 이 브라우저의 localStorage 'sm-guide-seen' 으로만 판단(서버로 보내지 않음).
   다른 기기 · 시크릿 창 · 사이트 데이터를 지우면 다시 보임. 메뉴의 '사용법 다시 보기'로 언제든 다시 열 수 있음 */
const KEY = 'sm-guide-seen'
/* 시안 확인용 빌드(--define:__GUIDE_PREVIEW__=true)에서는 들어올 때마다 안내를 보여 줌 */
const PREVIEW = typeof __GUIDE_PREVIEW__ !== 'undefined' && __GUIDE_PREVIEW__
export function guideSeen() { if (PREVIEW) return false; try { return !!localStorage.getItem(KEY) } catch (e) { return true } }
function markSeen() { try { localStorage.setItem(KEY, '1') } catch (e) {} }

const NS = 'http://www.w3.org/2000/svg'
const svgEl = (tag, attrs = {}) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); return e }
const clamp = (v, a, b) => Math.min(Math.max(v, a), Math.max(a, b))
const ease = (t) => 1 - Math.pow(1 - t, 3)

/* api: songPt(i) → [x, y, z] 화면 좌표, pickPeak() · pickSong() → 곡 번호, getSel(), open(i), home(),
        setListen(bool), hold(bool) 자동 회전 멈춤 · 되돌림, rotate(도) 지도 돌리기, hideHint(), reduced */
export function createGuide(api) {
  const coarse = matchMedia('(pointer:coarse)').matches
  const STEPS = [
    { id: 'intro', t: '비슷한 노래끼리 모여 봉우리를 이룹니다',
      b: 'DAY6의 노래를 소리와 가사로 견주어 하나의 지형으로 펼쳤습니다. 곡이 많이 모인 곳일수록 높게 솟습니다.' },
    { id: 'move', t: '지도 움직이기',
      b: '화면 오른쪽 버튼으로도 확대하고 돌려 볼 수 있습니다.' },
    { id: 'search', t: '곡 제목으로 찾기',
      b: '제목의 일부만 입력해도 찾을 수 있습니다. 결과를 고르면 그 곡이 있는 자리로 지도가 이동합니다.' },
    { id: 'dot', t: '빛나는 점 하나가 곡 하나입니다',
      b: '점을 누르면 그 곡의 정보와 비슷한 곡 목록이 열립니다.' },
    { id: 'play', t: '하이라이트 재생',
      b: '곡의 대표 구간을 공식 영상으로 들려 줍니다. 끝나면 비슷한 곡으로 이어서 재생합니다.' },
    { id: 'listen', t: '다른 앱에서 듣기',
      b: '평소 쓰는 음악 앱에서 이 곡을 바로 열 수 있습니다.' },
  ]
  const N = STEPS.length

  /* 지도 움직이기 단계의 동작 그림 3개: 터치 기기는 손가락, 마우스 기기는 마우스 버튼 · 휠을 그림 */
  const g = (inner) => '<svg width="56" height="56" viewBox="0 0 56 56" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + inner + '</svg>'
  const mouse = (part) => '<rect x="19" y="12" width="18" height="28" rx="9"/><path d="M28 12v9"/>' +
    (part === 'L' ? '<path class="gd-hot" d="M28 12a9 9 0 0 0-9 9h9z"/>' : part === 'R' ? '<path class="gd-hot" d="M28 12a9 9 0 0 1 9 9h-9z"/>' : '<rect class="gd-hot gd-wheel" x="26.6" y="15" width="2.8" height="5" rx="1.4"/>')
  const DEMO = coarse ? [
    ['이동', '한 손가락으로 끌기', g('<path class="gd-track" d="M12 34h32"/><g class="gd-pan"><circle class="gd-hot" cx="28" cy="34" r="4.5"/><circle class="gd-halo" cx="28" cy="34" r="8"/></g>')],
    ['확대', '두 손가락 벌리기', g('<path class="gd-track" d="M17 39 39 17"/><circle class="gd-hot gd-pin1" cx="24" cy="32" r="4"/><circle class="gd-hot gd-pin2" cx="32" cy="24" r="4"/>')],
    ['회전', '두 손가락 돌리기', g('<circle class="gd-track" cx="28" cy="28" r="12"/><g class="gd-rot"><circle class="gd-hot" cx="16" cy="28" r="4"/><circle class="gd-hot" cx="40" cy="28" r="4"/></g>')],
  ] : [
    ['이동', '왼쪽 버튼으로 끌기', g('<g class="gd-pan">' + mouse('L') + '</g><path class="gd-track" d="M10 47h36"/>')],
    ['회전', '오른쪽 버튼으로 끌기', g(mouse('R') + '<path class="gd-arc" d="M12 44a20 9 0 0 0 32 0"/><path class="gd-arc" d="M40.5 47.5 44 44l-4.5-1"/>')],
    ['확대', '휠 굴리기', g(mouse('W') + '<path class="gd-arc gd-up" d="M43 20v-6m-3 3 3-3 3 3"/><path class="gd-arc gd-dn" d="M43 30v6m-3-3 3 3 3-3"/>')],
  ]

  /* ── DOM ── */
  const root = document.createElement('div')
  root.id = 'guide'
  root.hidden = true
  root.setAttribute('role', 'region')
  root.setAttribute('aria-label', '사용법 안내')
  const draw = svgEl('svg', { class: 'g-draw', 'aria-hidden': 'true' })
  const defs = svgEl('defs')
  const feather = svgEl('filter', { id: 'g-feather', x: '-50%', y: '-50%', width: '200%', height: '200%' })
  feather.appendChild(svgEl('feGaussianBlur', { stdDeviation: '14' }))
  const mask = svgEl('mask', { id: 'g-mask', maskUnits: 'userSpaceOnUse' })
  const maskAll = svgEl('rect', { x: '-50', y: '-50', fill: '#fff' })
  const holeR = svgEl('rect', { fill: '#000', filter: 'url(#g-feather)' })
  const holeE = svgEl('ellipse', { fill: '#000', filter: 'url(#g-feather)' })
  const holeS = svgEl('rect', { fill: '#000', filter: 'url(#g-feather)' })
  mask.append(maskAll, holeR, holeE, holeS)
  defs.append(feather, mask)
  const veil = svgEl('rect', { class: 'g-veil', x: '-50', y: '-50', mask: 'url(#g-mask)' })
  const rings = svgEl('g', { class: 'g-rings' })
  /* 고리 3겹(안쪽부터 진하게) + 바깥으로 번지는 물결 1겹. 버튼 · 검색창은 둥근 사각형, 지도 위 지점은 땅에 눕힌 타원(등고선) */
  const R = [0, 1, 2].map((k) => svgEl('rect', { class: 'g-ring r' + (k + 1) }))
  const E = [0, 1, 2].map((k) => svgEl('ellipse', { class: 'g-ring r' + (k + 1) }))
  const ripR = svgEl('rect', { class: 'g-rip' }), ripE = svgEl('ellipse', { class: 'g-rip' })
  /* 보조 고리: 듣기 단계에서 펼쳐진 앱 목록을 크게 두르고, 그 목록을 여는 헤드폰 버튼에는 얇은 고리 하나 */
  const subR = svgEl('rect', { class: 'g-ring r1 g-sub' })
  rings.append(...R, ...E, ripR, ripE, subR)
  const lead = svgEl('line', { class: 'g-lead' })
  const endA = svgEl('circle', { class: 'g-end', r: '2.5' }), endB = svgEl('circle', { class: 'g-end g-end-b', r: '3.5' })
  draw.append(defs, veil, rings, lead, endA, endB)

  const note = document.createElement('div')
  note.className = 'g-note'
  note.innerHTML =
    '<span class="g-zone" aria-hidden="true"></span><div class="g-head"><span class="g-k">GUIDE</span><svg class="g-route" width="' + (10 + (N - 1) * 18.5) + '" height="10" viewBox="0 0 ' + (10 + (N - 1) * 18.5) + ' 10" aria-hidden="true"></svg><span class="g-n"></span></div>' +
    '<div class="g-copy" aria-live="polite"><h2 class="g-t" id="g-t"></h2><ul class="g-demo" hidden></ul><p class="g-b"></p></div>' +
    '<div class="g-acts"><button type="button" class="g-skip">건너뛰기</button>' +
    '<button type="button" class="g-prev" aria-label="이전 안내"><svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 5 7 10l5 5"/></svg></button>' +
    '<button type="button" class="g-next"><span>다음</span><svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4.5 10h11M11 5.5l4.5 4.5-4.5 4.5"/></svg></button></div>'
  note.setAttribute('aria-labelledby', 'g-t')
  root.append(draw, note)
  document.body.appendChild(root)
  const $n = (s) => note.querySelector(s)
  const demo = $n('.g-demo')
  demo.innerHTML = DEMO.map(([a, b, svg]) => '<li>' + svg + '<b>' + a + '</b><span>' + b + '</span></li>').join('')
  const route = $n('.g-route'), cnt = $n('.g-n'), tEl = $n('.g-t'), bEl = $n('.g-b'), copy = $n('.g-copy')
  const skipBtn = $n('.g-skip'), prevBtn = $n('.g-prev'), nextBtn = $n('.g-next')

  /* ── 상태 ── */
  let on = false, at = -1, peak = -1, song = -1, autoOpened = false, selAtStep = -1
  let drawT0 = 0, placed = false, timers = [], lostAt = 0
  const later = (fn, ms) => timers.push(setTimeout(fn, ms))
  const clearTimers = () => { timers.forEach(clearTimeout); timers = [] }

  function renderRoute() {
    /* 지나온 단계는 채운 점, 지금 단계는 고리, 남은 단계는 빈 점. 점 사이 선도 지나온 만큼 진하게 */
    route.innerHTML = ''
    for (let k = 0; k < N; k++) {
      const x = 5 + k * 18.5
      if (k < N - 1) route.appendChild(svgEl('line', { x1: x + 4, y1: 5, x2: x + 14.5, y2: 5, class: k < at ? 'rl done' : 'rl' }))
      route.appendChild(svgEl('circle', { cx: x, cy: 5, r: k === at ? 3.6 : 2.2, class: k < at ? 'rn done' : k === at ? 'rn now' : 'rn' }))
    }
  }

  /* 지금 단계가 짚는 곳: {el: [l, t, r, b], rad} 또는 {pt: [x, y], rx} */
  function target() {
    const s = STEPS[at]
    if (!s) return null
    const box = (els, pad = 0) => {
      const rs = els.filter((e) => e && !e.hidden).map((e) => e.getBoundingClientRect()).filter((r) => r.width)
      if (!rs.length) return null
      return [Math.min(...rs.map((r) => r.left)) - pad, Math.min(...rs.map((r) => r.top)) - pad, Math.max(...rs.map((r) => r.right)) + pad, Math.max(...rs.map((r) => r.bottom)) + pad]
    }
    const rad = (e, h) => Math.min(h / 2, parseFloat(getComputedStyle(e).borderTopLeftRadius) || 12)
    if (s.id === 'intro' || s.id === 'dot') {
      const i = s.id === 'intro' ? peak : song
      if (i < 0) return null
      const [x, y, z] = api.songPt(i)
      if (z > 1) return null
      return { pt: [x, y], rx: s.id === 'intro' ? (innerWidth < 640 ? 30 : 40) : 15 }
    }
    if (s.id === 'move') { const es = ['rotl', 'rotr'].map((x) => document.getElementById(x)); const b = box(es); return b && { el: b, rad: rad(es[0], (b[3] - b[1]) / 2) } }
    if (s.id === 'search') { const e = document.querySelector('.find label'); const b = box([e]); return b && { el: b, rad: rad(e, b[3] - b[1]) } }
    if (s.id === 'play') { const e = document.getElementById('play'); const b = box([e]); return b && { el: b, rad: rad(e, b[3] - b[1]) } }
    if (s.id === 'listen') {
      const btn = document.getElementById('listen'), pop = document.getElementById('listen-pop')
      const bb = box([btn])
      if (pop.hidden) return bb && { el: bb, rad: rad(btn, bb[3] - bb[1]) }
      const pb = box([pop]); return pb && { el: pb, rad: rad(pop, pb[3] - pb[1]), sub: bb && { el: bb, rad: rad(btn, bb[3] - bb[1]) } }
    }
    return null
  }
  const GAP = [6, 13, 21]
  /* 바깥 고리까지 포함한 영역 */
  function outer(tg) {
    if (tg.pt) { const rx = tg.rx * 2.6, ry = rx * 0.5; return [tg.pt[0] - rx, tg.pt[1] - ry, tg.pt[0] + rx, tg.pt[1] + ry] }
    const g = GAP[2]; return [tg.el[0] - g, tg.el[1] - g, tg.el[2] + g, tg.el[3] + g]
  }

  /* 안내 글 자리: 짚는 곳의 위 · 아래 · 오른쪽 · 왼쪽 중 화면 밖으로 나가지 않고 다른 요소를 가장 덜 가리는 곳 */
  const OBS = [['header', 0.5], ['.tools', 1], ['.ctrls', 1], ['#panel', 1], ['.find label', 1], ['#listen-pop', 1], ['.legend', 0.3], ['#hint', 0]]
  function place(instant = false) {
    const tg = target()
    if (!tg) {
      /* 짚을 곳이 화면 밖이면 검색창 위 가운데에 둠 */
      const w = note.offsetWidth, h = note.offsetHeight, f = document.querySelector('.find label')
      const fb = f ? f.getBoundingClientRect().top : innerHeight - 80
      note.style.transform = `translate(${Math.round((innerWidth - w) / 2)}px,${Math.round(fb - h - 48)}px)`
      placed = true
      return
    }
    let o = outer(tg)
    /* 지도 움직이기: 돌리기 버튼이 든 오른쪽 버튼 줄 전체를 피해서 글을 둠 */
    if (STEPS[at] && STEPS[at].id === 'move') {
      const c = document.querySelector('.ctrls'), cr = c && c.getBoundingClientRect()
      if (cr && cr.width) o = [Math.min(o[0], cr.left), Math.min(o[1], cr.top), Math.max(o[2], cr.right), Math.max(o[3], cr.bottom)]
    }
    /* 곡 패널 안의 버튼을 짚을 때는 패널 전체를 피해서 패널 바깥에 글을 둠 */
    const pn = document.getElementById('panel')
    if (tg.el && pn && !pn.hidden) {
      const r = pn.getBoundingClientRect()
      if (tg.el[0] >= r.left - 1 && tg.el[2] <= r.right + 1 && tg.el[1] >= r.top - 1 && tg.el[3] <= r.bottom + 1) {
        o = [Math.min(o[0], r.left), Math.min(o[1], r.top), Math.max(o[2], r.right), Math.max(o[3], r.bottom)]
        /* 넓은 화면: 패널 바로 옆에 붙은 확대 · 축소 버튼 줄까지 함께 피함 */
        const c = document.querySelector('.ctrls'), cr = c && c.getBoundingClientRect()
        if (cr && cr.width && cr.right <= r.left + 1 && r.left - cr.right < 80 && cr.bottom > r.top && cr.top < r.bottom) o[0] = Math.min(o[0], cr.left)
      }
    }
    const vw = innerWidth, vh = innerHeight, m = vw < 640 ? 14 : 24
    const w = note.offsetWidth, h = note.offsetHeight, gap = vw < 640 ? 30 : 48
    const cx = (o[0] + o[2]) / 2, cy = (o[1] + o[3]) / 2
    /* 위 · 아래는 가운데 · 왼쪽 맞춤 · 오른쪽 맞춤, 좌우는 가운데 · 위 맞춤 · 아래 맞춤. 뒤의 숫자는 덜 선호하는 정도 */
    const tc = tg.pt ? tg.pt[1] : (tg.el[1] + tg.el[3]) / 2
    const cands = []
    const X = [[cx - w / 2, 0], [o[0], 0.04], [o[2] - w, 0.04]], Y = [[tc - h / 2, 0], [tc - 24, 0.03], [tc - h + 24, 0.03]]
    X.forEach(([x, p]) => { cands.push([clamp(x, m, vw - w - m), o[3] + gap, p]); cands.push([clamp(x, m, vw - w - m), o[1] - gap - h, p + 0.05]) })
    Y.forEach(([y, p]) => { cands.push([o[2] + gap, clamp(y, m, vh - h - m), p + 0.1]); cands.push([o[0] - gap - w, clamp(y, m, vh - h - m), p + 0.1]) })
    const obs = OBS.map(([q, wt]) => { const e = document.querySelector(q); if (!e || e.hidden || !wt) return null; const r = e.getBoundingClientRect(); return r.width ? [r, wt] : null }).filter(Boolean)
    const ov = (x, y, a, b, c, d) => Math.max(0, Math.min(x + w, c) - Math.max(x, a)) * Math.max(0, Math.min(y + h, d) - Math.max(y, b))
    let best = null, bs = Infinity
    cands.forEach(([x, y, pref]) => {
      let s = pref * w * h
      const out = Math.max(0, m - x) + Math.max(0, x + w - (vw - m)) + Math.max(0, m - y) + Math.max(0, y + h - (vh - m))
      s += out * 4000
      s += ov(x, y, o[0], o[1], o[2], o[3]) * 3
      obs.forEach(([r, wt]) => (s += ov(x, y, r.left, r.top, r.right, r.bottom) * wt))
      if (s < bs) { bs = s; best = [x, y] }
    })
    const [x, y] = best.map((v) => Math.round(v))
    if (instant || !placed) { note.style.transition = 'none'; note.style.transform = `translate(${x}px,${y}px)`; void note.offsetWidth; note.style.transition = '' }
    else note.style.transform = `translate(${x}px,${y}px)`
    placed = true
  }

  /* ── 매 프레임: 고리 · 가림막 구멍 · 지시선을 짚는 곳에 맞춤 ── */
  function tick() {
    if (!on) return
    /* 점 단계에서 직접 점을 눌러 곡을 열면 그 곡으로 재생 단계로 넘어감 */
    const sel = api.getSel()
    if (STEPS[at] && STEPS[at].id === 'dot' && sel >= 0 && sel !== selAtStep) { song = sel; autoOpened = false; go(at + 1); return }
    const vw = innerWidth, vh = innerHeight
    maskAll.setAttribute('width', vw + 100); maskAll.setAttribute('height', vh + 100)
    veil.setAttribute('width', vw + 100); veil.setAttribute('height', vh + 100)
    const tg = target()
    const show = (els, v) => els.forEach((e) => (e.style.display = v ? '' : 'none'))
    if (!tg) { show([...R, ...E, ripR, ripE, subR, holeR, holeE, holeS, lead, endA, endB], false); lostAt = lostAt || performance.now(); return }
    if (lostAt) { lostAt = 0; place() }
    show([subR, holeS], !!tg.sub)
    if (tg.sub) {
      const [l, t, r, b] = tg.sub.el, g = 5
      ;[[subR, g], [holeS, 8]].forEach(([e, gg]) => { e.setAttribute('x', l - gg); e.setAttribute('y', t - gg); e.setAttribute('width', r - l + 2 * gg); e.setAttribute('height', b - t + 2 * gg); e.setAttribute('rx', tg.sub.rad + gg) })
    }
    const isPt = !!tg.pt
    /* 물결: 바깥 고리에서 2.8초마다 한 번 밖으로 번지며 옅어짐(크기 비율이 아니라 간격으로 넓혀, 긴 검색창에서도 고르게) */
    const ph = ((performance.now() / 2800) % 1)
    const rip = isPt ? ripE : ripR
    rip.style.opacity = api.reduced ? 0 : (ph < 0.12 ? ph / 0.12 : 1 - (ph - 0.12) / 0.88) * 0.6
    show([...R, ripR, holeR], !isPt); show([...E, ripE, holeE], isPt)
    if (isPt) {
      const [x, y] = tg.pt
      ;[1, 1.75, 2.6].forEach((k, j) => { const rx = tg.rx * k; E[j].setAttribute('cx', x); E[j].setAttribute('cy', y); E[j].setAttribute('rx', rx); E[j].setAttribute('ry', rx * 0.5) })
      ripE.setAttribute('cx', x); ripE.setAttribute('cy', y); ripE.setAttribute('rx', tg.rx * (2.6 + ph * 0.9)); ripE.setAttribute('ry', tg.rx * (2.6 + ph * 0.9) * 0.5)
      holeE.setAttribute('cx', x); holeE.setAttribute('cy', y); holeE.setAttribute('rx', tg.rx * 2.9); holeE.setAttribute('ry', tg.rx * 1.6)
    } else {
      const [l, t, r, b] = tg.el
      const setR = (e, g) => { e.setAttribute('x', l - g); e.setAttribute('y', t - g); e.setAttribute('width', r - l + 2 * g); e.setAttribute('height', b - t + 2 * g); e.setAttribute('rx', tg.rad + g) }
      GAP.forEach((g, j) => setR(R[j], g)); setR(ripR, GAP[2] + ph * 16); setR(holeR, 12)
    }
    /* 지시선: 안내 글 가장자리에서 바깥 고리 가장자리까지. 단계가 바뀌면 글 쪽에서 고리 쪽으로 그어짐 */
    const nr = note.getBoundingClientRect()
    /* 듣기 단계는 앱 목록을 여는 헤드폰 버튼 쪽으로 선을 이음 */
    const lt = tg.sub ? { el: tg.sub.el.map((v, j) => v + (j < 2 ? -5 : 5)) } : tg
    const o = lt.el ? (lt === tg ? outer(tg) : lt.el.map((v, j) => v + (j < 2 ? 4 : -4))) : outer(tg)
    const tc = isPt ? tg.pt : [(o[0] + o[2]) / 2, (o[1] + o[3]) / 2]
    const nc = [nr.left + nr.width / 2, nr.top + nr.height / 2]
    let dx = tc[0] - nc[0], dy = tc[1] - nc[1]
    const L = Math.hypot(dx, dy) || 1
    dx /= L; dy /= L
    const pad = 10
    const tn = Math.min((nr.width / 2 + pad) / Math.abs(dx || 1e-6), (nr.height / 2 + pad) / Math.abs(dy || 1e-6))
    let tt
    if (isPt) { const rx = tg.rx * 2.6 + 4, ry = tg.rx * 1.3 + 4; tt = 1 / Math.sqrt((dx / rx) ** 2 + (dy / ry) ** 2) } else { const hw = (o[2] - o[0]) / 2 + 4, hh = (o[3] - o[1]) / 2 + 4; tt = Math.min(hw / Math.abs(dx || 1e-6), hh / Math.abs(dy || 1e-6)) }
    const ax = nc[0] + dx * tn, ay = nc[1] + dy * tn, bx = tc[0] - dx * tt, by = tc[1] - dy * tt
    const room = (bx - ax) * dx + (by - ay) * dy
    if (room < 14) { show([lead, endA, endB], false); return }
    const p = api.reduced ? 1 : ease(clamp((performance.now() - drawT0) / 650, 0, 1))
    const ex = ax + (bx - ax) * p, ey = ay + (by - ay) * p
    show([lead, endA], true)
    lead.setAttribute('x1', ax); lead.setAttribute('y1', ay); lead.setAttribute('x2', ex); lead.setAttribute('y2', ey)
    endA.setAttribute('cx', ax); endA.setAttribute('cy', ay)
    show([endB], p >= 1)
    endB.setAttribute('cx', bx); endB.setAttribute('cy', by)
  }

  /* ── 단계 이동 ── */
  function go(k) {
    if (k < 0 || k >= N) return
    clearTimers()
    const prev = STEPS[at] ? STEPS[at].id : ''
    at = k
    const s = STEPS[k]
    if (prev === 'listen' && s.id !== 'listen') api.setListen(false)
    /* 재생 · 듣기 단계에서 곡이 열려 있지 않으면 곡 하나를 열어 짚음. 거꾸로 돌아가면 안내가 연 곡은 닫음 */
    if ((s.id === 'play' || s.id === 'listen') && api.getSel() < 0) {
      if (song < 0) song = api.pickSong()
      if (song >= 0) { api.open(song); autoOpened = true }
    }
    if ((s.id === 'intro' || s.id === 'move' || s.id === 'search' || s.id === 'dot') && autoOpened && api.getSel() === song) { api.home(); autoOpened = false; api.hold(true) }
    if (s.id === 'dot') { if (api.getSel() >= 0) song = api.getSel(); else if (song < 0) song = api.pickSong() }
    /* 지도 움직이기: 지도를 살짝 돌렸다가 되돌려 실제로 움직이는 모습을 보여 줌 */
    if (s.id === 'move' && !api.reduced) { later(() => at === k && api.rotate(24), 500); later(() => at === k && api.rotate(-24), 2100) }
    if (s.id === 'listen') later(() => { if (at === k) { api.setListen(true); place() } }, 60)
    selAtStep = api.getSel()
    renderRoute()
    cnt.textContent = String(k + 1).padStart(2, '0') + ' / ' + String(N).padStart(2, '0')
    prevBtn.hidden = k === 0
    nextBtn.querySelector('span').textContent = k === N - 1 ? '지도 둘러보기' : '다음'
    root.dataset.step = s.id
    /* 글 바꾸기: 살짝 내려가며 사라졌다가 새 글이 떠오름 */
    copy.classList.remove('in')
    void copy.offsetWidth
    tEl.textContent = s.t
    bEl.textContent = s.b
    demo.hidden = s.id !== 'move'
    copy.classList.add('in')
    rings.classList.remove('in')
    requestAnimationFrame(() => rings.classList.add('in'))
    drawT0 = performance.now() + 120
    place()
    /* 곡을 열면 패널이 그려지고 지도가 날아가므로 자리를 한 번 더 잡음 */
    later(() => place(), 420)
    later(() => place(), 1700)
  }

  function start(again = false) {
    if (on) return
    if (!again && guideSeen()) return
    /* 서비스 소개 · 곡 목록이 열려 있으면 닫힐 때까지 기다림 */
    if (document.querySelector('#about:not([hidden]),#list:not([hidden])')) { setTimeout(() => start(again), 1000); return }
    /* 처음 화면으로 날아가는 중이거나 봉우리를 아직 못 찾으면 잠시 뒤 다시(느린 기기 대비, 최대 약 8초) */
    const tries = start.tries = (start.tries || 0) + 1
    const pk = api.settled() ? api.pickPeak() : -1
    if (pk < 0 && tries < 16) { setTimeout(() => start(again), 500); return }
    start.tries = 0
    on = true
    peak = pk
    song = -1; autoOpened = false; placed = false; at = -1
    api.hold(true)
    api.hideHint()
    root.hidden = false
    document.body.classList.add('guiding')
    go(0)
    requestAnimationFrame(() => root.classList.add('on'))
    nextBtn.focus({ preventScroll: true })
  }

  function finish() {
    if (!on) return
    markSeen()
    clearTimers()
    if (STEPS[at] && STEPS[at].id === 'listen') api.setListen(false)
    on = false
    root.classList.remove('on')
    document.body.classList.remove('guiding')
    if (autoOpened && api.getSel() === song) api.home()
    else api.hold(false)
    autoOpened = false
    setTimeout(() => { if (!on) root.hidden = true }, api.reduced ? 0 : 450)
  }

  nextBtn.addEventListener('click', () => (at === N - 1 ? finish() : go(at + 1)))
  prevBtn.addEventListener('click', () => go(at - 1))
  skipBtn.addEventListener('click', finish)
  document.addEventListener('keydown', (e) => {
    if (!on) return
    if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); finish() }
  }, true)
  addEventListener('resize', () => on && place(true))

  return { start, finish, tick, active: () => on }
}
