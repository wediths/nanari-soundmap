import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { SONGS, HL, IDS, MOOD, MOOD_L } from './data.js'

/* ───────── 소리의 지형 ─────────
   DAY6의 곡 186개를 하나의 산맥으로 그린다.
   곡이 모인 곳은 봉우리가 되고, 봉우리의 색은 그 자리를 채운 분위기 무리의 색이다.
   지형은 1979년 펄서 기록처럼 촘촘한 능선(ridgeline)으로만 그리고, 앞 능선이 뒤 능선을 가린다.
   곡을 고르면 그 자리에서 음파처럼 물결이 퍼지고, 비슷한 곡까지 빛이 아치를 그리며 건너간다. */

/* 무리 이름 · 색은 지도 데이터(판)에서 받음: MOOD[글자] = [이름, 다크 색], MOOD_L[글자] = 라이트 색 (ID-24) */
const REDUCED = matchMedia('(prefers-reduced-motion: reduce)').matches
const N = SONGS.length
/* 화면 테마: 밤(다크) · 종이(라이트). 무리 색은 테마마다 대비가 맞는 쪽을 씀 */
/* 라이트 모드: 원티드 디자인 시스템 Atomic 팔레트에서 고른 무리 색 */
const THEME = {
  dark: { bg: '#0b0c11', valley: '#4a4957', glow: '#ffffff', song: 'D' },
  light: { bg: '#ffffff', valley: '#c2c4c8', glow: '#171719', song: 'L' },
}
/* 저장한 테마, 없으면 기기 설정 (BD-18) */
let theme = (() => { try { return localStorage.getItem('nanari-terrain-theme') } catch (e) { return null } })()
if (!THEME[theme]) theme = matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'
document.documentElement.dataset.theme = theme
const isLight = () => theme === 'light'
/* 넓은 배치(오른쪽 패널): 가로 900 이상, 또는 가로로 눕힌 휴대폰처럼 낮고 넓은 화면 */
const isWide = () => innerWidth >= 900 || (innerWidth >= 640 && innerHeight < 520)
const WHITE = new THREE.Color('#ffffff')
const moodColor = (k) => (isLight() ? MOOD_L[k] : MOOD[k][1])
const songHex = (i) => (isLight() ? MOOD_L[SONGS[i].cl] : SONGS[i][THEME[theme].song])
const BG = new THREE.Color(THEME[theme].bg)

/* ── 지형 계산 ── */
const XR = 11.5, ZR = 9.5 /* 지형 반폭 */
const ROWS = 120, COLS = 320
const H = 3.1
const SIG_C = 0.95, SIG_S = 0.2
const P = SONGS.map((s) => new THREE.Vector2(s.x, s.y))
const clKeys = Object.keys(MOOD)
const clCol = Object.fromEntries(clKeys.map((k) => [k, new THREE.Color(MOOD[k][1])]))
const clColL = Object.fromEntries(clKeys.map((k) => [k, new THREE.Color(MOOD_L[k])]))
function field(x, z) {
  let hc = 0, hs = 0
  const w = {}
  for (let i = 0; i < N; i++) {
    const dx = x - P[i].x, dz = z - P[i].y
    const d2 = dx * dx + dz * dz
    if (d2 > 16) continue
    const k = Math.exp(-d2 / (2 * SIG_C * SIG_C)) * (0.7 + 0.15 * SONGS[i].s)
    hc += k
    hs += Math.exp(-d2 / (2 * SIG_S * SIG_S)) * (0.5 + 0.12 * SONGS[i].s)
    w[SONGS[i].cl] = (w[SONGS[i].cl] || 0) + k
  }
  return [hc, hs, w]
}
let HMAX = 0
const grid = []
for (let r = 0; r < ROWS; r++) {
  const z = -ZR + (2 * ZR * r) / (ROWS - 1)
  const row = []
  for (let c = 0; c < COLS; c++) {
    const x = -XR + (2 * XR * c) / (COLS - 1)
    const f = field(x, z)
    HMAX = Math.max(HMAX, f[0])
    row.push(f)
  }
  grid.push(row)
}
const heightOf = (hc, hs) => {
  const t = Math.pow(hc / HMAX, 0.8)
  return t * H + Math.min(hs, 1.2) * 0.42
}
const songY = SONGS.map((s) => {
  const f = field(s.x, s.y)
  return heightOf(f[0], f[1])
})

/* ── 화면 ── */
const app = document.getElementById('app')
let renderer
try { renderer = new THREE.WebGLRenderer({ antialias: true }) } catch (e) {
  /* 3D 그래픽을 못 쓰는 환경: 오류 화면을 보이고 멈춤 */
  if (window.__smFail) window.__smFail('webgl')
  throw e
}
renderer.setPixelRatio(Math.min(devicePixelRatio, 2))
renderer.setClearColor(BG, 1)
app.prepend(renderer.domElement)
renderer.domElement.setAttribute('role', 'img')
renderer.domElement.setAttribute('aria-label', '소리의 지형. DAY6 곡 186개가 분위기에 따라 봉우리를 이룬 3D 지도. 곡 검색이나 무리 목록으로도 고를 수 있습니다.')
const scene = new THREE.Scene()
scene.fog = new THREE.Fog(BG, 26, 52)
const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 200)
const HOME = { pos: new THREE.Vector3(0, 15.5, 21), target: new THREE.Vector3(0, 0.6, 0.6) }
camera.position.copy(HOME.pos)
const controls = new OrbitControls(camera, renderer.domElement)
controls.target.copy(HOME.target)
controls.enableDamping = true
controls.dampingFactor = 0.07
controls.minDistance = 3
controls.maxDistance = 45
controls.maxPolarAngle = Math.PI * 0.47
controls.autoRotate = !REDUCED
controls.autoRotateSpeed = 0.35
controls.screenSpacePanning = false

const U = {
  uTime: { value: 0 },
  uRip: { value: new THREE.Vector3(0, 0, -100) } /* x, z, 시작 시각 */,
  uRipAmp: { value: 0 },
  uIdle: { value: REDUCED ? 0 : 1 },
  uFogColor: { value: BG },
  uGlowCol: { value: new THREE.Color(THEME[theme].glow) },
  uFogNear: { value: 26 },
  uFogFar: { value: 52 },
}
const waveGLSL = /* glsl */ `
uniform float uTime; uniform vec3 uRip; uniform float uRipAmp; uniform float uIdle;
attribute float aH;
float rip(vec2 p) {
  float t = uTime - uRip.z;
  if (t < 0.0 || t > 7.0) return 0.0;
  float d = distance(p, uRip.xy);
  float front = t * 4.2;
  float k = exp(-pow((d - front) / 0.9, 2.0));
  return k * sin((d - front) * 3.2) * exp(-t * 0.55) * uRipAmp * (0.35 + aH);
}
float idle(vec2 p) {
  return uIdle * 0.06 * aH * sin(p.x * 1.1 + uTime * 0.9 + p.y * 0.35) ;
}
`
/* 능선 선 */
const lineMat = new THREE.ShaderMaterial({
  uniforms: U,
  vertexShader: waveGLSL + /* glsl */ `
attribute vec3 color;
varying vec3 vCol; varying float vFog; varying float vGlow;
uniform float uFogNear; uniform float uFogFar;
void main() {
  vec3 p = position;
  float r = rip(p.xz);
  p.y += r + idle(p.xz);
  vGlow = clamp(abs(r) * 1.6, 0.0, 1.0);
  vCol = color;
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  vFog = smoothstep(uFogNear, uFogFar, -mv.z);
  gl_Position = projectionMatrix * mv;
}`,
  fragmentShader: /* glsl */ `
uniform vec3 uFogColor; uniform vec3 uGlowCol;
varying vec3 vCol; varying float vFog; varying float vGlow;
void main() {
  vec3 c = mix(vCol, uGlowCol, vGlow * 0.5);
  gl_FragColor = vec4(mix(c, uFogColor, vFog), 1.0);
}`,
})
/* 능선 아래 막: 배경색으로 칠해 뒤쪽 능선을 가림 */
const curtainMat = new THREE.ShaderMaterial({
  uniforms: U,
  vertexShader: waveGLSL + /* glsl */ `
attribute float aTop;
void main() {
  vec3 p = position;
  p.y += (rip(p.xz) + idle(p.xz)) * aTop;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
}`,
  fragmentShader: /* glsl */ `
uniform vec3 uFogColor;
void main() { gl_FragColor = vec4(uFogColor, 1.0); }`,
  polygonOffset: true,
  polygonOffsetFactor: 1,
  polygonOffsetUnits: 2,
})

const base = new THREE.Color(THEME.dark.valley)
const baseL = new THREE.Color(THEME.light.valley)
const BG_D = new THREE.Color(THEME.dark.bg), BG_L = new THREE.Color(THEME.light.bg)
const lineGeos = []
const tmpL = new THREE.Color()
const tmpC = new THREE.Color()
const terrain = new THREE.Group()
scene.add(terrain)
for (let r = 0; r < ROWS; r++) {
  const z = -ZR + (2 * ZR * r) / (ROWS - 1)
  const pos = new Float32Array(COLS * 3)
  const col = new Float32Array(COLS * 3)
  const colL = new Float32Array(COLS * 3)
  const ah = new Float32Array(COLS)
  const cpos = new Float32Array(COLS * 2 * 3)
  const ctop = new Float32Array(COLS * 2)
  const cah = new Float32Array(COLS * 2)
  for (let c = 0; c < COLS; c++) {
    const x = -XR + (2 * XR * c) / (COLS - 1)
    const [hc, hs, w] = grid[r][c]
    /* 가장자리로 갈수록 평평하게 */
    const edge = Math.min(1, (1 - Math.abs(x) / XR) * 6) * Math.min(1, (1 - Math.abs(z) / ZR) * 6)
    const y = heightOf(hc, hs) * edge
    const tn = Math.min(1, y / (H * 0.9))
    pos.set([x, y, z], c * 3)
    ah[c] = tn
    let sw = 0
    tmpC.setRGB(0, 0, 0)
    tmpL.setRGB(0, 0, 0)
    for (const k in w) {
      tmpC.r += clCol[k].r * w[k]; tmpC.g += clCol[k].g * w[k]; tmpC.b += clCol[k].b * w[k]
      tmpL.r += clColL[k].r * w[k]; tmpL.g += clColL[k].g * w[k]; tmpL.b += clColL[k].b * w[k]
      sw += w[k]
    }
    if (sw > 0) { tmpC.multiplyScalar(1 / sw); tmpL.multiplyScalar(1 / sw) }
    const m = Math.pow(tn, 0.75)
    const cc = base.clone().lerp(sw > 0 ? tmpC : base, Math.min(1, m * 1.15))
    cc.multiplyScalar(0.55 + 0.6 * m)
    /* 가장자리 능선은 바탕색으로 사라지게(네모난 판이 보이지 않도록) */
    const rr = Math.hypot(x / XR, z / ZR)
    const ef = 1 - THREE.MathUtils.smoothstep(rr, 0.6, 0.98)
    cc.lerp(BG_D, 1 - ef)
    col.set([cc.r, cc.g, cc.b], c * 3)
    /* 종이 위: 골짜기는 옅은 회색, 높을수록 무리 색이 진해짐 */
    const cl = baseL.clone().lerp(sw > 0 ? tmpL : baseL, Math.min(1, m * 1.3))
    cl.lerp(BG_L, 1 - Math.max(ef, Math.min(1, m * 2)))
    colL.set([cl.r, cl.g, cl.b], c * 3)
    cpos.set([x, y, z, x, -0.02, z], c * 6)
    ctop.set([1, 0], c * 2)
    cah.set([tn, tn], c * 2)
  }
  const lg = new THREE.BufferGeometry()
  lg.setAttribute('position', new THREE.BufferAttribute(pos, 3))
  lg.setAttribute('color', new THREE.BufferAttribute(new Float32Array(isLight() ? colL : col), 3))
  lineGeos.push({ g: lg, dark: col, light: colL })
  lg.setAttribute('aH', new THREE.BufferAttribute(ah, 1))
  const line = new THREE.Line(lg, lineMat)
  line.frustumCulled = false
  terrain.add(line)
  const cg = new THREE.BufferGeometry()
  cg.setAttribute('position', new THREE.BufferAttribute(cpos, 3))
  cg.setAttribute('aTop', new THREE.BufferAttribute(ctop, 1))
  cg.setAttribute('aH', new THREE.BufferAttribute(cah, 1))
  const idx = []
  for (let c = 0; c < COLS - 1; c++) {
    const a = c * 2, b = c * 2 + 1, d = c * 2 + 2, e = c * 2 + 3
    idx.push(a, b, d, b, e, d)
  }
  cg.setIndex(idx)
  const curtain = new THREE.Mesh(cg, curtainMat)
  curtain.frustumCulled = false
  terrain.add(curtain)
}

/* ── 곡 표시: 봉우리 위에 선 핀(가는 기둥 + 빛나는 점) ── */
const LIFT = 0.42
const songPos = SONGS.map((s, i) => new THREE.Vector3(s.x, songY[i] + LIFT, s.y))
const songCol = SONGS.map((s, i) => new THREE.Color(songHex(i)))
const dotGeo = new THREE.SphereGeometry(1, 16, 12)
const dotMat = new THREE.MeshBasicMaterial({ toneMapped: false })
const dots = new THREE.InstancedMesh(dotGeo, dotMat, N)
dots.frustumCulled = false
scene.add(dots)
const haloTex = (() => {
  const c = document.createElement('canvas')
  c.width = c.height = 128
  const g = c.getContext('2d')
  const h = g.createRadialGradient(64, 64, 0, 64, 64, 64)
  h.addColorStop(0, 'rgba(255,255,255,0.9)')
  h.addColorStop(0.25, 'rgba(255,255,255,0.35)')
  h.addColorStop(1, 'rgba(255,255,255,0)')
  g.fillStyle = h
  g.fillRect(0, 0, 128, 128)
  return new THREE.CanvasTexture(c)
})()
const haloGeo = new THREE.BufferGeometry()
haloGeo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(N * 3), 3))
haloGeo.setAttribute('color', new THREE.BufferAttribute(new Float32Array(N * 3), 3))
haloGeo.setAttribute('size', new THREE.BufferAttribute(new Float32Array(N), 1))
const haloMat = new THREE.ShaderMaterial({
  uniforms: { map: { value: haloTex }, uScale: { value: 1 }, uLight: { value: 0 } },
  vertexShader: /* glsl */ `
attribute float size; attribute vec3 color; varying vec3 vCol; uniform float uScale;
void main() { vCol = color; vec4 mv = modelViewMatrix * vec4(position, 1.0); gl_PointSize = size * uScale / -mv.z; gl_Position = projectionMatrix * mv; }`,
  fragmentShader: /* glsl */ `
uniform sampler2D map; uniform float uLight; varying vec3 vCol;
void main() {
  float a = texture2D(map, gl_PointCoord).a;
  gl_FragColor = uLight > 0.5 ? vec4(vCol, a * 0.5) : vec4(vCol * a, 1.0);
}`,
  transparent: true,
  depthWrite: false,
  blending: THREE.AdditiveBlending,
})
const halos = new THREE.Points(haloGeo, haloMat)
halos.frustumCulled = false
scene.add(halos)
const stemPos = new Float32Array(N * 6)
const stemCol = new Float32Array(N * 6)
SONGS.forEach((s, i) => {
  stemPos.set([s.x, songY[i] - 0.02, s.y, s.x, songY[i] + LIFT, s.y], i * 6)
})
const stemGeo = new THREE.BufferGeometry()
stemGeo.setAttribute('position', new THREE.BufferAttribute(stemPos, 3))
stemGeo.setAttribute('color', new THREE.BufferAttribute(stemCol, 3))
const stems = new THREE.LineSegments(stemGeo, new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.9, toneMapped: false }))
stems.frustumCulled = false
scene.add(stems)

/* ── 고른 곡에서 비슷한 곡으로 건너가는 빛의 아치 ── */
const arcMat = new THREE.ShaderMaterial({
  uniforms: { uTime: U.uTime, uLight: { value: 0 } },
  vertexShader: /* glsl */ `
attribute float aU; attribute vec3 color; attribute float aW;
varying float vU; varying vec3 vCol; varying float vW;
void main() { vU = aU; vCol = color; vW = aW; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
  fragmentShader: /* glsl */ `
uniform float uTime; uniform float uLight; varying float vU; varying vec3 vCol; varying float vW;
void main() {
  float head = fract(uTime * 0.45);
  float pulse = exp(-pow((vU - head) / 0.06, 2.0));
  float a = (0.42 + pulse * 1.2) * vW;
  gl_FragColor = uLight > 0.5 ? vec4(vCol * (1.0 - pulse * 0.25), min(1.0, a * 0.95)) : vec4(vCol * a, 1.0);
}`,
  transparent: true,
  depthWrite: false,
  blending: THREE.AdditiveBlending,
})
let arcs = null
function buildArcs(sel, nb) {
  if (arcs) { scene.remove(arcs); arcs.geometry.dispose(); arcs = null }
  if (sel < 0) return
  const SEG = 64
  const pos = [], uu = [], col = [], ww = []
  const a = songPos[sel]
  nb.forEach((j, k) => {
    const b = songPos[j]
    const mid = a.clone().add(b).multiplyScalar(0.5)
    mid.y = Math.max(a.y, b.y) + 0.7 + a.distanceTo(b) * 0.32
    const curve = new THREE.QuadraticBezierCurve3(a, mid, b)
    const pts = curve.getPoints(SEG)
    const w = k < 5 ? 1 : 0.45
    for (let m = 0; m < SEG; m++) {
      for (const q of [m, m + 1]) {
        pos.push(pts[q].x, pts[q].y, pts[q].z)
        const u = q / SEG
        uu.push(u)
        const c = songCol[sel].clone().lerp(songCol[j], u)
        col.push(c.r, c.g, c.b)
        ww.push(w)
      }
    }
  })
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3))
  g.setAttribute('aU', new THREE.Float32BufferAttribute(uu, 1))
  g.setAttribute('color', new THREE.Float32BufferAttribute(col, 3))
  g.setAttribute('aW', new THREE.Float32BufferAttribute(ww, 1))
  arcs = new THREE.LineSegments(g, arcMat)
  arcs.frustumCulled = false
  scene.add(arcs)
}

/* ── 상태 ── */
let sel = -1
let hover = -1
let nb = []
/* 보기 설정: 비슷한 곡 개수, 솔로곡 표시 */
const opt = { nbN: 10, solo: true }
const vis = (i) => opt.solo || !SONGS[i].solo
const scl = SONGS.map(() => 1)
const bright = SONGS.map(() => 1)
const rankOf = (i) => (sel < 0 ? -2 : i === sel ? -1 : nb.indexOf(i) < 0 ? 99 : nb.indexOf(i))

/* ── DOM ── */
const $ = (s) => document.querySelector(s)
const labelsEl = $('#labels')
const moodLabels = clKeys.map((k) => {
  const ids = SONGS.map((s, i) => i).filter((i) => SONGS[i].cl === k)
  /* 무리 이름표 자리: 무리 곡들의 무게중심, 높이는 그 근처 가장 높은 곡 */
  const c = new THREE.Vector3()
  ids.forEach((i) => c.add(songPos[i]))
  c.divideScalar(ids.length)
  let top = 0
  ids.forEach((i) => (top = Math.max(top, songPos[i].y)))
  c.y = top + 0.9
  const el = document.createElement('div')
  el.className = 'mood'
  el.innerHTML = '<i style="background:' + moodColor(k) + '"></i><b></b><span></span>'
  el.querySelector('b').textContent = MOOD[k][0]
  el.querySelector('span').textContent = ids.length + '곡'
  el.setAttribute('aria-hidden', 'true')
  labelsEl.appendChild(el)
  return { k, el, p: c, n: ids.length }
}).sort((a, b) => b.n - a.n)
const songLabels = []
function rebuildSongLabels() {
  songLabels.forEach((l) => l.el.remove())
  songLabels.length = 0
  if (sel < 0) return
  ;[sel].concat(nb.slice(0, 5)).forEach((j, k) => {
    const el = document.createElement('button')
    el.type = 'button'
    el.tabIndex = -1
    el.setAttribute('aria-hidden', 'true')
    el.className = 'slab' + (k === 0 ? ' on' : '')
    el.textContent = SONGS[j].t
    el.addEventListener('click', () => choose(j))
    labelsEl.appendChild(el)
    songLabels.push({ el, j })
  })
}
const tip = $('#tip')
const status = $('#status')

/* ── 크기 ── */
function resize() {
  const w = app.clientWidth, h = app.clientHeight
  renderer.setSize(w, h)
  camera.aspect = w / h
  /* 좁은 화면: 조금 더 물러나서 보기 */
  camera.fov = w < 700 ? 50 : 38
  camera.updateProjectionMatrix()
  haloMat.uniforms.uScale.value = h * renderer.getPixelRatio() * 0.9
}
addEventListener('resize', resize)
resize()

/* ── 카메라 이동 ── */
let tween = null
function flyTo(pos, target, dur = 1.6) {
  tween = { p0: camera.position.clone(), t0: controls.target.clone(), p1: pos, t1: target, s: performance.now(), d: REDUCED ? 1 : dur * 1000 }
}
function viewFor(i) {
  const p = songPos[i]
  /* 지금 보는 방향을 유지하되 가까이, 약간 내려다보는 각도로 */
  const dir = camera.position.clone().sub(controls.target).setY(0).normalize()
  if (!isFinite(dir.x)) dir.set(0, 0, 1)
  const wide = isWide()
  const d = wide ? 7.2 : 9
  const pos = p.clone().addScaledVector(dir, d * 0.82).add(new THREE.Vector3(0, d * 0.55, 0))
  const target = p.clone().add(new THREE.Vector3(0, 0.2, 0))
  if (wide) {
    /* 오른쪽 패널만큼 왼쪽으로 비켜 보기 */
    const right = new THREE.Vector3().crossVectors(new THREE.Vector3(0, 1, 0), dir).normalize()
    target.addScaledVector(right, -1.3)
    pos.addScaledVector(right, -1.3)
  }
  /* 모바일: 시선은 곡에 그대로 두고, 화면만 위로 밀어 아래 패널 위쪽 빈자리에 곡이 오게 함
     (시선을 땅속으로 내리면 앞 능선에 곡이 가려짐) */
  return [pos, target]
}

/* ── 고르기 ── */
const vis10 = (i) => SONGS[i].nb.filter(vis).slice(0, opt.nbN)
function choose(i, focusPanel = false) {
  if (i === sel) return
  sel = i
  hideHint()
  nb = i >= 0 ? vis10(i) : []
  controls.autoRotate = false
  if (i >= 0) {
    U.uRip.value.set(SONGS[i].x, SONGS[i].y, U.uTime.value)
    U.uRipAmp.value = REDUCED ? 0 : 0.55
    const [p, t] = viewFor(i)
    flyTo(p, t)
  }
  buildArcs(i, nb)
  rebuildSongLabels()
  renderPanel(focusPanel)
  if (i < 0) setPlaying(false)
  else if (playing) { t0 = performance.now(); mountVideo() }
  syncUrl(i)
  status.textContent = i >= 0 ? SONGS[i].t + ' 선택됨. ' + MOOD[SONGS[i].cl][0] + ' 무리. 비슷한 곡 ' + nb.length + '곡.' : '선택 해제'
}
function goHome() {
  choose(-1)
  flyTo(HOME.pos.clone(), HOME.target.clone(), 1.8)
  setTimeout(() => (controls.autoRotate = !REDUCED), 1900)
}

/* ── 패널 ── */
const panel = $('#panel')
function renderPanel(focus) {
  if (sel < 0) { panel.hidden = true; document.body.classList.remove('has-sel'); return }
  const s = SONGS[sel]
  panel.hidden = false
  document.body.classList.add('has-sel')
  panel.querySelector('.p-dot').style.background = moodColor(s.cl)
  panel.querySelector('.p-mood-t').textContent = MOOD[s.cl][0]
  panel.querySelector('.p-title').textContent = s.t
  panel.querySelector('.p-meta').textContent = s.al + ' · ' + s.yr
  const tags = panel.querySelector('.p-tags')
  tags.innerHTML = ''
  s.tags.forEach((t) => { const e = document.createElement('span'); e.textContent = t; tags.appendChild(e) })
  const ol = panel.querySelector('.p-list')
  ol.innerHTML = ''
  nb.forEach((j, k) => {
    const li = document.createElement('li')
    const b = document.createElement('button')
    b.type = 'button'
    b.className = k >= 5 ? 'far' : ''
    b.innerHTML = '<span class="rk"></span><i></i><span class="tt"><b></b><small></small></span>'
    b.querySelector('.rk').textContent = String(k + 1).padStart(2, '0')
    b.querySelector('i').style.background = songHex(j)
    b.querySelector('b').textContent = SONGS[j].t
    b.querySelector('small').textContent = MOOD[SONGS[j].cl][0] + ' · ' + SONGS[j].al
    b.addEventListener('click', () => choose(j, true))
    b.addEventListener('mouseenter', () => (hover = j))
    b.addEventListener('mouseleave', () => (hover = -1))
    li.appendChild(b)
    ol.appendChild(li)
  })
  if (focus) requestAnimationFrame(() => panel.querySelector('.p-title').focus({ preventScroll: true }))
}
$('#p-close').addEventListener('click', () => goHome())

/* ── 검색 ── */
const q = $('#q'), res = $('#res')
function search() {
  const k = q.value.toLowerCase().replace(/\s/g, '')
  res.innerHTML = ''
  if (!k) { res.hidden = true; return }
  const hits = SONGS.map((s, i) => [s, i]).filter(([s, i]) => vis(i) && s.t.toLowerCase().replace(/\s/g, '').includes(k)).slice(0, 7)
  res.hidden = false
  if (!hits.length) { const p = document.createElement('p'); p.textContent = '결과 없음'; res.appendChild(p); return }
  hits.forEach(([s, i]) => {
    const b = document.createElement('button')
    b.type = 'button'
    b.innerHTML = '<i></i><b></b><span></span>'
    b.querySelector('i').style.background = songHex(i)
    b.querySelector('b').textContent = s.t
    b.querySelector('span').textContent = s.al
    b.addEventListener('click', () => { q.value = ''; res.hidden = true; choose(i, true) })
    res.appendChild(b)
  })
}
q.addEventListener('input', search)
res.addEventListener('keydown', (e) => {
  const bs = [...res.querySelectorAll('button')]
  const k = bs.indexOf(document.activeElement)
  if (k < 0) return
  /* 결과는 아래에서 위로 쌓이므로 위 화살표가 다음 결과 */
  if (e.key === 'ArrowUp') { e.preventDefault(); (bs[k + 1] || bs[k]).focus() }
  if (e.key === 'ArrowDown') { e.preventDefault(); k === 0 ? q.focus() : bs[k - 1].focus() }
  if (e.key === 'Escape') { e.preventDefault(); q.focus() }
})
q.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') { const b = res.querySelector('button'); if (b) b.click() }
  if (e.key === 'ArrowUp' || e.key === 'ArrowDown') { const b = res.querySelector('button'); if (b) { e.preventDefault(); b.focus() } }
  if (e.key === 'Escape') { if (q.value) { q.value = ''; search() } else q.blur() }
})
addEventListener('keydown', (e) => {
  if (e.key !== 'Escape' || document.activeElement === q) return
  if (!about.hidden || !menu.hidden || !listDlg.hidden) return
  if (playing) { setPlaying(false); return }
  if (sel >= 0) goHome()
})
$('#home').addEventListener('click', goHome)

/* ── 확대 · 축소 · 지도 전체 보기 ── */
function zoomBy(f) {
  const off = camera.position.clone().sub(controls.target)
  const d = THREE.MathUtils.clamp(off.length() * f, controls.minDistance, controls.maxDistance)
  controls.autoRotate = false
  flyTo(controls.target.clone().add(off.setLength(d)), controls.target.clone(), 0.5)
}
function fitView() {
  /* 고른 곡은 그대로 두고, 지금 보는 방향에서 산맥 전체가 들어오게 물러남 */
  const az = controls.getAzimuthalAngle()
  const o = HOME.pos.clone().sub(HOME.target)
  const hz = Math.hypot(o.x, o.z)
  const off = new THREE.Vector3(Math.sin(az) * hz, o.y, Math.cos(az) * hz)
  const tg = HOME.target.clone()
  if (sel >= 0 && isWide()) {
    const right = new THREE.Vector3(Math.cos(az), 0, -Math.sin(az))
    tg.addScaledVector(right, 2.2)
  }
  controls.autoRotate = false
  flyTo(tg.clone().add(off), tg, 1.2)
}
$('#zin').addEventListener('click', () => zoomBy(0.72))
$('#zout').addEventListener('click', () => zoomBy(1.38))
$('#fit').addEventListener('click', fitView)

/* ── 메뉴: 보기 설정 · 정보 ── */
const menuBtn = $('#menu-btn'), menu = $('#menu')
function setMenu(open) {
  menu.hidden = !open
  menuBtn.setAttribute('aria-expanded', String(open))
  if (open) menu.querySelector('button').focus()
}
menuBtn.addEventListener('click', () => setMenu(menu.hidden))
menu.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); setMenu(false); menuBtn.focus() } })
document.addEventListener('pointerdown', (e) => { if (!menu.hidden && !menu.contains(e.target) && e.target !== menuBtn && !menuBtn.contains(e.target)) setMenu(false) })
function syncOpts() {
  $('#opt-solo').setAttribute('aria-pressed', String(opt.solo))
  $('#opt-nb').setAttribute('aria-pressed', String(opt.nbN === 10))
  moodLabels.forEach((m) => {
    const n = SONGS.filter((s, i) => s.cl === m.k && vis(i)).length
    m.el.querySelector('span').textContent = n + '곡'
    m.w = 0
  })
}
function applyOpts() {
  syncOpts()
  if (sel >= 0 && !vis(sel)) { goHome(); return }
  if (sel >= 0) {
    nb = vis10(sel)
    buildArcs(sel, nb)
    rebuildSongLabels()
    renderPanel(false)
  }
}
$('#opt-solo').addEventListener('click', () => { opt.solo = !opt.solo; applyOpts() })
$('#opt-nb').addEventListener('click', () => { opt.nbN = opt.nbN === 10 ? 5 : 10; applyOpts() })
syncOpts()

/* ── 서비스 소개 ── */
const about = $('#about'), aboutBox = $('#about-box')
const abDots = [...document.querySelectorAll('#about-dots button')]
function setAbout(open) {
  about.hidden = !open
  document.body.classList.toggle('about-open', open)
  if (open) { setMenu(false); aboutBox.scrollTop = 0; $('#about-back').focus() } else menuBtn.focus()
}
$('#open-about').addEventListener('click', () => setAbout(true))

/* 대화상자 안에서만 Tab이 돌게 함 */
function trapTab(box, e) {
  if (e.key !== 'Tab') return
  const f = [...box.querySelectorAll('button,a[href],input')].filter((el) => el.getClientRects().length)
  if (!f.length) return
  const a = f[0], z = f[f.length - 1]
  if (e.shiftKey && document.activeElement === a) { e.preventDefault(); z.focus() }
  else if (!e.shiftKey && document.activeElement === z) { e.preventDefault(); a.focus() }
}
about.addEventListener('keydown', (e) => trapTab(about, e))

/* ── 곡 목록 보기: 지도를 보지 않고도 무리별로 곡을 고를 수 있는 길 ── */
const listDlg = $('#list'), listBody = $('#list-body')
function renderList() {
  listBody.innerHTML = ''
  clKeys.forEach((k) => {
    const ids = SONGS.map((s, i) => i).filter((i) => SONGS[i].cl === k && vis(i))
    if (!ids.length) return
    const sec = document.createElement('section')
    sec.className = 'l-sec'
    sec.style.setProperty('--mc', moodColor(k))
    sec.setAttribute('aria-labelledby', 'lh-' + k)
    const h = document.createElement('h3')
    h.id = 'lh-' + k
    h.innerHTML = '<i aria-hidden="true"></i><b></b><span></span>'
    h.querySelector('b').textContent = MOOD[k][0]
    h.querySelector('span').textContent = ids.length + '곡'
    const ul = document.createElement('ul')
    ids.forEach((i) => {
      const li = document.createElement('li')
      const b = document.createElement('button')
      b.type = 'button'
      b.innerHTML = '<b></b><small></small>'
      b.querySelector('b').textContent = SONGS[i].t
      b.querySelector('small').textContent = SONGS[i].al + ' · ' + SONGS[i].yr
      if (i === sel) b.setAttribute('aria-current', 'true')
      b.addEventListener('click', () => { setList(false, false); choose(i, true) })
      li.appendChild(b)
      ul.appendChild(li)
    })
    sec.append(h, ul)
    listBody.appendChild(sec)
  })
}
function setList(open, back = true) {
  listDlg.hidden = !open
  if (open) { setMenu(false); renderList(); $('#list-close').focus() } else if (back) menuBtn.focus()
}
$('#open-list').addEventListener('click', () => setList(true))
$('#list-close').addEventListener('click', () => setList(false))
listDlg.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); setList(false) } else trapTab(listDlg, e) })
listDlg.addEventListener('pointerdown', (e) => { if (e.target === listDlg) setList(false) })
$('#about-back').addEventListener('click', () => setAbout(false))
about.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); setAbout(false) } })
aboutBox.addEventListener('scroll', () => {
  const k = Math.round(aboutBox.scrollTop / aboutBox.clientHeight)
  abDots.forEach((d, j) => d.classList.toggle('on', j === k))
})
abDots.forEach((d, j) => d.addEventListener('click', () => aboutBox.scrollTo({ top: j * aboutBox.clientHeight, behavior: REDUCED ? 'auto' : 'smooth' })))

/* ── 영상 재생: 곡마다 고른 YouTube 공식 영상의 하이라이트 구간(HL)을 재생 ──
   화면 크기에 따라 떠 있는 창(.vid.float) 또는 패널 안 창(.vid.in-panel) 중 보이는 쪽에 플레이어를 둔다.
   YouTube IFrame API를 못 불러오면 일반 embed(시작·끝 지정)로 재생하고 진행 막대는 시계로 계산한다. */
let playing = false, t0 = 0
const vids = [...document.querySelectorAll('.vid')]
const playBtn = $('#play')
const KIND = { L: '라이브 영상', A: '음원' }
let yt = null, ytBox = null, ytSong = -1, ytApi = null
/* claude.ai 미리보기(아티팩트) 화면은 다른 사이트의 iframe을 막는다. 그때는 YouTube 링크로 대신한다. */
const NO_EMBED = /(^|\.)claudeusercontent\.com$/.test(location.hostname)
const ytUrl = (h) => 'https://www.youtube.com/watch?v=' + h[0] + '&t=' + h[1] + 's'
const PH = vids.map((v) => [v.querySelector('.v-k').textContent, v.querySelector('.v-n').textContent])
function resetPh(box) {
  const k = vids.indexOf(box)
  if (k < 0) return
  box.querySelector('.v-k').textContent = PH[k][0]
  box.querySelector('.v-n').textContent = PH[k][1]
}
/* 영상이 삭제 · 비공개되었거나 다른 사이트 재생을 막았을 때: 안내와 YouTube 링크 */
function showVidError(box, i) {
  if (!box || ytSong !== i) return
  box.classList.add('v-err')
  showLink(box, i)
  box.querySelector('.v-k').textContent = '영상을 재생할 수 없습니다'
}
function showLink(box, i) {
  const h = HL[i]
  box.querySelector('.v-k').textContent = '미리보기 화면에서는 영상이 재생되지 않습니다'
  box.querySelector('.v-t').textContent = SONGS[i].t
  const n = box.querySelector('.v-n')
  n.textContent = ''
  const a = document.createElement('a')
  a.href = ytUrl(h); a.target = '_blank'; a.rel = 'noopener noreferrer'
  a.className = 'v-link'
  a.textContent = 'YouTube에서 하이라이트 보기 (' + mmss(h[1]) + '부터)'
  n.appendChild(a)
}
function loadYT() {
  if (ytApi) return ytApi
  ytApi = new Promise((res) => {
    if (window.YT && window.YT.Player) return res(true)
    const prev = window.onYouTubeIframeAPIReady
    window.onYouTubeIframeAPIReady = () => { if (prev) prev(); res(true) }
    const sc = document.createElement('script')
    sc.src = 'https://www.youtube.com/iframe_api'
    sc.onerror = () => res(false)
    document.head.appendChild(sc)
    setTimeout(() => res(!!(window.YT && window.YT.Player)), 6000)
  })
  return ytApi
}
const shownVid = () => vids.find((v) => !v.hidden && v.getClientRects().length > 0) || null
function unmountVideo() {
  if (yt && yt.destroy) { try { yt.destroy() } catch (e) {} }
  yt = null; ytSong = -1
  if (ytBox) { ytBox.classList.remove('has-yt', 'v-err'); const f = ytBox.querySelector('.v-yt'); if (f) f.remove(); resetPh(ytBox) }
  ytBox = null
}
async function mountVideo(at) {
  if (!playing || sel < 0) return
  const box = shownVid(), h = HL[sel], i = sel
  if (!box || !h) return
  if (NO_EMBED) { vids.forEach((v) => showLink(v, i)); return }
  if (yt && ytBox === box && yt.loadVideoById && at == null) {
    ytSong = i; t0 = performance.now()
    if (box.classList.contains('v-err')) { box.classList.remove('v-err'); resetPh(box) }
    yt.loadVideoById({ videoId: h[0], startSeconds: h[1], endSeconds: h[2] })
    return
  }
  unmountVideo()
  ytBox = box; ytSong = i; t0 = performance.now()
  box.classList.add('has-yt')
  const wrap = document.createElement('div')
  wrap.className = 'v-yt'
  const host = document.createElement('div')
  wrap.appendChild(host)
  box.querySelector('.v-ph').appendChild(wrap)
  const start = at != null ? Math.floor(at) : h[1]
  const ok = await loadYT()
  if (ytBox !== box || ytSong !== i || !playing) return
  if (ok) {
    yt = new window.YT.Player(host, {
      width: '100%', height: '100%', videoId: h[0],
      playerVars: { start, end: h[2], autoplay: 1, playsinline: 1, rel: 0, modestbranding: 1 },
      events: {
        onReady: (e) => { try { e.target.playVideo() } catch (er) {} },
        onError: () => showVidError(box, i),
      },
    })
  } else {
    const f = document.createElement('iframe')
    f.title = SONGS[i].t + ' 하이라이트 영상'
    f.allow = 'autoplay; encrypted-media; picture-in-picture'
    f.allowFullscreen = true
    f.src = 'https://www.youtube.com/embed/' + h[0] + '?start=' + start + '&end=' + h[2] + '&autoplay=1&playsinline=1&rel=0'
    host.replaceWith(f)
  }
}
function setPlaying(on) {
  playing = on
  if (on) t0 = performance.now()
  document.body.classList.toggle('playing', on)
  playBtn.querySelector('span').textContent = on ? '정지' : '재생'
  playBtn.setAttribute('aria-pressed', String(on))
  vids.forEach((v) => (v.hidden = !on))
  if (on && sel >= 0) vids.forEach((v) => (v.querySelector('.v-t').textContent = SONGS[sel].t))
  if (on) mountVideo(); else unmountVideo()
}
playBtn.addEventListener('click', () => setPlaying(!playing))
document.querySelectorAll('.v-x').forEach((b) => b.addEventListener('click', () => { setPlaying(false); playBtn.focus() }))
addEventListener('resize', () => {
  if (!playing || !ytBox) return
  const box = shownVid()
  if (box && box !== ytBox) {
    let at = null
    if (yt && yt.getCurrentTime) { try { at = yt.getCurrentTime() } catch (e) {} }
    mountVideo(at == null ? HL[sel][1] : at)
  }
})
const mmss = (x) => Math.floor(x / 60) + ':' + String(Math.floor(x % 60)).padStart(2, '0')
function tickVideo() {
  if (!playing || sel < 0) return
  const h = HL[sel]
  if (!h) return
  const len = h[2] - h[1]
  if (NO_EMBED || (ytBox && ytBox.classList.contains('v-err'))) {
    vids.forEach((v) => {
      v.querySelector('.v-fill').style.width = '0%'
      v.querySelector('.v-time').textContent = KIND[h[3]] + ' · 하이라이트 ' + mmss(len)
    })
    return
  }
  let el = (performance.now() - t0) / 1000
  if (yt && yt.getCurrentTime) { try { const c = yt.getCurrentTime(); if (c > 0) el = c - h[1] } catch (e) {} }
  el = Math.min(Math.max(el, 0), len)
  vids.forEach((v) => {
    v.querySelector('.v-fill').style.width = ((el / len) * 100).toFixed(1) + '%'
    v.querySelector('.v-time').textContent = KIND[h[3]] + ' · 하이라이트 ' + mmss(el) + ' / ' + mmss(len)
    v.querySelector('.v-t').textContent = SONGS[sel].t
  })
}

/* ── 첫 방문 안내 ── */
const hint = $('#hint')
function hideHint() { hint.classList.add('gone') }

/* ── 포인터 ── */
const ndc = new THREE.Vector3()
const scrPt = (p) => {
  ndc.copy(p).project(camera)
  return [((ndc.x + 1) / 2) * app.clientWidth, ((1 - ndc.y) / 2) * app.clientHeight, ndc.z]
}
function pickAt(x, y) {
  let best = -1, bd = 16
  for (let i = 0; i < N; i++) {
    if (!vis(i)) continue
    const [sx, sy, sz] = scrPt(songPos[i])
    if (sz > 1) continue
    const d = Math.hypot(sx - x, sy - y)
    if (d < bd) { bd = d; best = i }
  }
  return best
}
let down = null
const cv = renderer.domElement
cv.addEventListener('pointerdown', (e) => {
  down = [e.clientX, e.clientY]
  controls.autoRotate = false
  tween = null
  tip.classList.remove('on')
})
cv.addEventListener('pointerup', (e) => {
  if (!down) return
  const moved = Math.hypot(e.clientX - down[0], e.clientY - down[1])
  down = null
  if (moved > 6) return
  const r = cv.getBoundingClientRect()
  const i = pickAt(e.clientX - r.left, e.clientY - r.top)
  if (i >= 0) choose(i)
})
cv.addEventListener('pointermove', (e) => {
  if (e.pointerType !== 'mouse' || e.buttons) return
  const r = cv.getBoundingClientRect()
  const i = pickAt(e.clientX - r.left, e.clientY - r.top)
  hover = i
  cv.style.cursor = i >= 0 ? 'pointer' : 'grab'
  if (i < 0) { tip.classList.remove('on'); return }
  tip.querySelector('b').textContent = SONGS[i].t
  tip.querySelector('span').textContent = MOOD[SONGS[i].cl][0] + ' · ' + SONGS[i].al
  const w = tip.offsetWidth, h = tip.offsetHeight
  const x = Math.min(e.clientX + 14, innerWidth - w - 8), y = e.clientY - h - 14 < 8 ? e.clientY + 18 : e.clientY - h - 14
  tip.style.transform = 'translate(' + x + 'px,' + y + 'px)'
  tip.classList.add('on')
})
cv.addEventListener('pointerleave', () => { hover = -1; tip.classList.remove('on') })

/* ── 그리기 ── */
const tmpO = new THREE.Object3D()
const clock = new THREE.Clock()
const hp = haloGeo.attributes.position.array, hc = haloGeo.attributes.color.array, hs = haloGeo.attributes.size.array
const beat = (t) => { const p = (t * 64 / 60) % 1; return Math.exp(-(((p - 0.06) / 0.05) ** 2)) + 0.55 * Math.exp(-(((p - 0.26) / 0.06) ** 2)) }
/* 화면 밀기: 세로 휴대폰은 아래 패널 위로, 가로로 눕힌 휴대폰은 오른쪽 패널 왼쪽으로 곡이 오게 함 */
const shift = { x: 0, y: 0 }
let firstFrame = true
function frame() {
  const dt = Math.min(clock.getDelta(), 0.05)
  const land = innerHeight < 520 && innerWidth >= 640
  const wx = sel >= 0 && land ? 0.2 : 0, wy = sel >= 0 && !isWide() ? 0.2 : 0
  if (Math.abs(wx - shift.x) > 1e-4 || Math.abs(wy - shift.y) > 1e-4) {
    const k = REDUCED ? 1 : Math.min(1, dt * 4)
    shift.x += (wx - shift.x) * k
    shift.y += (wy - shift.y) * k
    const w = app.clientWidth, h = app.clientHeight
    if (Math.abs(shift.x) < 1e-3 && Math.abs(shift.y) < 1e-3 && !wx && !wy) { shift.x = shift.y = 0; camera.clearViewOffset() } else camera.setViewOffset(w, h, shift.x * w, shift.y * h, w, h)
  }
  const t = (U.uTime.value += dt)
  if (tween) {
    const k = Math.min(1, (performance.now() - tween.s) / tween.d)
    const e = k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2
    camera.position.lerpVectors(tween.p0, tween.p1, e)
    controls.target.lerpVectors(tween.t0, tween.t1, e)
    if (k >= 1) tween = null
  }
  controls.update()
  const kk = 1 - Math.exp(-dt * 8)
  const bb = REDUCED ? 0 : beat(t)
  const light = isLight()
  for (let i = 0; i < N; i++) {
    const r = rankOf(i)
    const wantS = r === -1 ? 1.45 + bb * 0.2 : r >= 0 && r < 5 ? 1.12 : r >= 5 && r < 99 ? 1 : r === 99 ? 0.7 : 1
    const wantB = r === 99 ? 0.22 : r >= 5 && r < 99 ? 0.7 : 1
    scl[i] += ((vis(i) ? (hover === i ? wantS * 1.5 : wantS) : 0.0001) - scl[i]) * kk
    bright[i] += (wantB - bright[i]) * kk
    const rad = (0.045 + 0.012 * SONGS[i].s) * scl[i]
    tmpO.position.copy(songPos[i])
    tmpO.scale.setScalar(rad)
    tmpO.updateMatrix()
    dots.setMatrixAt(i, tmpO.matrix)
    if (light) {
      tmpC.copy(songCol[i]).lerp(BG, (1 - bright[i]) * 0.8)
      if (r === -1) tmpC.copy(songCol[i]).multiplyScalar(0.92 + bb * 0.08)
    } else {
      tmpC.copy(songCol[i]).multiplyScalar(0.35 + 0.65 * bright[i]).lerp(BG, r === 99 ? 0.35 : 0)
      if (r === -1) tmpC.copy(songCol[i]).lerp(WHITE, 0.25 + bb * 0.2)
    }
    dots.setColorAt(i, tmpC)
    hp[i * 3] = songPos[i].x; hp[i * 3 + 1] = songPos[i].y; hp[i * 3 + 2] = songPos[i].z
    const hb = r === -1 ? 1 + bb * 1.2 : bright[i]
    const hm = light ? Math.min(1, hb) : hb * 0.8
    hc[i * 3] = songCol[i].r * hm; hc[i * 3 + 1] = songCol[i].g * hm; hc[i * 3 + 2] = songCol[i].b * hm
    hs[i] = (r === -1 ? 2.6 + bb * 1.8 : 1.1 + 0.18 * SONGS[i].s) * scl[i] * 0.55
    const sc = (0.18 + 0.5 * bright[i]) * Math.min(1, scl[i] * 4)
    if (light) {
      tmpC.copy(BG).lerp(songCol[i], sc * 0.7); stemCol.set([tmpC.r, tmpC.g, tmpC.b], i * 6)
      tmpC.copy(BG).lerp(songCol[i], Math.min(1, sc * 1.3)); stemCol.set([tmpC.r, tmpC.g, tmpC.b], i * 6 + 3)
    } else stemCol.set([songCol[i].r * sc * 0.4, songCol[i].g * sc * 0.4, songCol[i].b * sc * 0.4, songCol[i].r * sc, songCol[i].g * sc, songCol[i].b * sc], i * 6)
  }
  dots.instanceMatrix.needsUpdate = true
  dots.instanceColor.needsUpdate = true
  haloGeo.attributes.position.needsUpdate = true
  haloGeo.attributes.color.needsUpdate = true
  haloGeo.attributes.size.needsUpdate = true
  stemGeo.attributes.color.needsUpdate = true
  renderer.render(scene, camera)
  if (firstFrame) { firstFrame = false; if (window.__smReady) window.__smReady() }
  placeLabels()
  tickVideo()
  requestAnimationFrame(frame)
}

/* ── 이름표 ── */
const W = () => app.clientWidth, Hh = () => app.clientHeight
function placeLabels() {
  const dist = camera.position.distanceTo(controls.target)
  /* 무리 이름표: 큰 무리부터 자리를 잡고, 겹치면 위로 비켜 섬 */
  const taken = []
  moodLabels.forEach((m) => {
    const [x, y0, z] = scrPt(m.p)
    const w = m.w || (m.w = m.el.offsetWidth), h = 18
    let y = y0
    for (let k = 0; k < 8 && taken.some((q) => x - w / 2 < q[0] + q[2] && x + w / 2 > q[0] && y - h < q[1] + q[3] && y > q[1]); k++) y -= h + 2
    taken.push([x - w / 2, y - h, w, h])
    /* 위쪽 제목 · 버튼 줄과 아래 검색창 자리에는 무리 이름을 띄우지 않음 */
    const topBand = isWide() ? 96 : 140
    const show = z < 1 && x > -40 && x < W() + 40 && y > topBand && y < Hh() - 110
    m.el.style.transform = 'translate(-50%,-100%) translate(' + x.toFixed(1) + 'px,' + y.toFixed(1) + 'px)'
    /* 곡을 고르면 그 곡의 무리 이름만 남기고 나머지는 숨김(흐린 글자를 남기지 않음) */
    const o = sel >= 0 ? (m.k === SONGS[sel].cl ? 0.9 : 0) : dist > 14 ? 1 : 0.85
    m.el.style.opacity = show ? o : 0
  })
  const placed = []
  songLabels.forEach(({ el, j }, k) => {
    const [x, y, z] = scrPt(songPos[j])
    const w = el.offsetWidth, h = el.offsetHeight
    let px = x - w / 2, py = y - h - 14
    for (let m = 0; m < 6 && placed.some((q) => px < q[0] + q[2] && px + w > q[0] && py < q[1] + q[3] && py + h > q[1]); m++) py -= h + 4
    placed.push([px, py, w, h])
    el.style.transform = 'translate(' + px.toFixed(1) + 'px,' + py.toFixed(1) + 'px)'
    el.style.opacity = z < 1 ? 1 : 0
  })
}

/* ── 라이트 · 다크 전환 ── */
function applyTheme() {
  const T = THEME[theme]
  document.documentElement.dataset.theme = theme
  BG.set(T.bg)
  renderer.setClearColor(BG, 1)
  scene.fog.color.copy(BG)
  U.uGlowCol.value.set(T.glow)
  lineGeos.forEach(({ g, dark, light }) => { g.attributes.color.array.set(isLight() ? light : dark); g.attributes.color.needsUpdate = true })
  SONGS.forEach((s, i) => songCol[i].set(songHex(i)))
  const L = isLight()
  haloMat.uniforms.uLight.value = L ? 1 : 0
  haloMat.blending = L ? THREE.NormalBlending : THREE.AdditiveBlending
  haloMat.needsUpdate = true
  arcMat.uniforms.uLight.value = L ? 1 : 0
  arcMat.blending = L ? THREE.NormalBlending : THREE.AdditiveBlending
  arcMat.needsUpdate = true
  moodLabels.forEach((m) => (m.el.querySelector('i').style.background = moodColor(m.k)))
  if (sel >= 0) { buildArcs(sel, nb); renderPanel(false) }
  const tb = $('#theme-btn')
  tb.setAttribute('aria-label', L ? '다크 모드로 바꾸기' : '라이트 모드로 바꾸기')
  tb.setAttribute('title', L ? '다크 모드' : '라이트 모드')
  const meta = document.querySelector('meta[name="theme-color"]')
  if (meta) meta.content = T.bg
}
$('#theme-btn').addEventListener('click', () => {
  theme = isLight() ? 'dark' : 'light'
  try { localStorage.setItem('nanari-terrain-theme', theme) } catch (e) {}
  applyTheme()
})
applyTheme()

/* ── 곡별 주소 (BD-36): 곡을 고르면 주소가 #song-<곡 번호>로 바뀌고, 그 주소로 들어오면 그 곡이 고른 상태로 열림 ── */
function songFromHash() {
  const m = /^#song-(\d+)$/.exec(location.hash)
  return m ? IDS.indexOf(Number(m[1])) : -1
}
function syncUrl(i) {
  const h = i >= 0 ? '#song-' + IDS[i] : ''
  if (location.hash === h) return
  try { history.replaceState(null, '', h || location.pathname + location.search) } catch (e) {}
}
function openFromHash() {
  const i = songFromHash()
  if (i < 0) return false
  if (!vis(i)) { opt.solo = true; applyOpts() }
  choose(i)
  return true
}
addEventListener('hashchange', () => {
  if (songFromHash() === sel) return
  if (!openFromHash() && /^#song-/.test(location.hash) && window.__smNotice) window.__smNotice('주소의 곡을 찾을 수 없습니다.')
})

/* 시작: 위에서 천천히 내려앉으며 지형이 드러남. 곡 주소로 들어오면 그 곡으로 */
camera.position.set(0, 30, 14)
if (!openFromHash()) {
  if (/^#song-/.test(location.hash) && window.__smNotice) window.__smNotice('주소의 곡을 찾을 수 없어 지도 전체를 표시합니다.')
  if (location.hash) syncUrl(-1)
  flyTo(HOME.pos.clone(), HOME.target.clone(), 2.6)
}
requestAnimationFrame(frame)
