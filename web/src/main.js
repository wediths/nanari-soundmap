import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { SONGS, HL, IDS, LINKS, MOOD, MOOD_L } from './data.js'
import { track } from './track.js'
import { createGuide, guideSeen } from './guide.js'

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
if (!THEME[theme]) theme = 'dark'
document.documentElement.dataset.theme = theme
const isLight = () => theme === 'light'
/* 넓은 배치(오른쪽 패널): 가로 900 이상, 또는 가로로 눕힌 휴대폰처럼 낮고 넓은 화면 */
const isWide = () => innerWidth >= 900 || (innerWidth >= 640 && innerHeight < 520)
const WHITE = new THREE.Color('#ffffff')
const moodColor = (k) => (isLight() ? MOOD_L[k] : MOOD[k][1])
const songHex = (i) => (isLight() ? MOOD_L[SONGS[i].cl] : SONGS[i][THEME[theme].song])
/* 시즌 스킨: 12월 1~31일(한국 시간)에는 '눈 내리는 밤'(밤 테마에서만). 메뉴에서 끌 수 있고 끈 것은 그 해만 기억.
   12월 17~25일에는 꼬마전구 줄 · 봉우리 별을 더함(눈 내리는 밤을 끄면 함께 꺼짐).
   시험: 주소에 ?skin=winter(기간 밖에서도 켬) · ?skin=christmas(크리스마스 장식까지) · ?skin=off(기간 안에서도 없음) */
const KST = new Date(Date.now() + 9 * 3600e3)
const SKIN = (() => {
  const q = new URLSearchParams(location.search).get('skin')
  if (q === 'winter' || q === 'christmas') return 'winter'
  if (q === 'off') return ''
  return KST.getUTCMonth() === 11 ? 'winter' : ''
})()
const XMAS = new URLSearchParams(location.search).get('skin') === 'christmas' || (SKIN === 'winter' && KST.getUTCMonth() === 11 && KST.getUTCDate() >= 17 && KST.getUTCDate() <= 25)
const WINTER = { bg: '#0a1124' }
const SKIN_KEY = 'sm-skin-off-' + KST.getUTCFullYear()
let skinOff = (() => { try { return localStorage.getItem(SKIN_KEY) === '1' } catch (e) { return false } })()
const winterOn = () => SKIN === 'winter' && !skinOff && !isLight()
const bgHex = () => (winterOn() ? WINTER.bg : THEME[theme].bg)
const BG = new THREE.Color(bgHex())
/* 셰이더는 색을 그대로 내보내므로 배경과 같은 색이 되도록 화면 색 공간 값으로 맞춘 사본 */
const FOG = BG.clone().convertLinearToSRGB()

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
/* 세로 휴대폰: 더 높은 곳에서 내려다봐 산맥이 화면 아래까지 차게 함 (모바일 점검 2026-12-04) */
if (innerHeight > innerWidth * 1.3) { HOME.pos.set(0, 24, 10.5); HOME.target.set(0, 0, -0.6) }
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
/* 터치: 한 손가락은 지도 이동, 두 손가락은 확대 · 회전 (2026-12-04 요청) */
controls.touches = { ONE: THREE.TOUCH.PAN, TWO: THREE.TOUCH.DOLLY_ROTATE }
/* 마우스: 왼쪽 끌기는 지도 이동, 오른쪽 끌기는 회전, 휠은 확대 · 축소 (2026-12-04 요청) */
controls.mouseButtons = { LEFT: THREE.MOUSE.PAN, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.ROTATE }

const U = {
  uTime: { value: 0 },
  uRip: { value: new THREE.Vector3(0, 0, -100) } /* x, z, 시작 시각 */,
  uRipAmp: { value: 0 },
  uIdle: { value: REDUCED ? 0 : 1 },
  uFogColor: { value: FOG },
  uSkin: { value: 0 } /* 겨울 스킨 1 */,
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
varying vec3 vCol; varying float vFog; varying float vGlow; varying float vH;
uniform float uFogNear; uniform float uFogFar;
void main() {
  vec3 p = position;
  float r = rip(p.xz);
  p.y += r + idle(p.xz);
  vGlow = clamp(abs(r) * 1.6, 0.0, 1.0);
  vCol = color; vH = aH;
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  vFog = smoothstep(uFogNear, uFogFar, -mv.z);
  gl_Position = projectionMatrix * mv;
}`,
  fragmentShader: /* glsl */ `
uniform vec3 uFogColor; uniform vec3 uGlowCol; uniform float uSkin;
varying vec3 vCol; varying float vFog; varying float vGlow; varying float vH;
void main() {
  vec3 c = mix(vCol, uGlowCol, vGlow * 0.5);
  /* 겨울 스킨: 높은 능선 끝은 눈이 쌓인 듯 희게, 골짜기의 보이는 선은 따뜻한 빛 */
  c = mix(c, vec3(0.92, 0.96, 1.0), smoothstep(0.6, 1.0, vH) * 0.5 * uSkin);
  c *= mix(vec3(1.0), vec3(1.5, 1.12, 0.72), (1.0 - smoothstep(0.02, 0.3, vH)) * smoothstep(0.16, 0.32, max(vCol.r, max(vCol.g, vCol.b))) * uSkin);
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
const BG_D = new THREE.Color(THEME.dark.bg).convertLinearToSRGB(), BG_W = new THREE.Color(WINTER.bg).convertLinearToSRGB(), BG_L = new THREE.Color(THEME.light.bg)
const lineGeos = []
const tmpL = new THREE.Color()
const tmpC = new THREE.Color()
const tmpW = new THREE.Color()
const terrain = new THREE.Group()
scene.add(terrain)
for (let r = 0; r < ROWS; r++) {
  const z = -ZR + (2 * ZR * r) / (ROWS - 1)
  const pos = new Float32Array(COLS * 3)
  const col = new Float32Array(COLS * 3)
  const colL = new Float32Array(COLS * 3)
  const colW = new Float32Array(COLS * 3)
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
    tmpW.copy(cc).lerp(BG_W, 1 - ef)
    colW.set([tmpW.r, tmpW.g, tmpW.b], c * 3)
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
  lineGeos.push({ g: lg, dark: col, light: colL, winter: colW })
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

/* ── 겨울 스킨: 천천히 내리는 눈. 지형과 같은 3D 공간에 두고, 카메라 쪽에 더 많이 ── */
const snow = (() => {
  const NS = 1100, sp = new Float32Array(NS * 3), sd = new Float32Array(NS * 2)
  for (let i = 0; i < NS; i++) {
    sp.set([(Math.random() * 2 - 1) * 16, Math.random() * 13, -6 + Math.pow(Math.random(), 0.6) * 26], i * 3)
    sd.set([Math.random(), 0.5 + Math.random()], i * 2)
  }
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.BufferAttribute(sp, 3))
  g.setAttribute('aSeed', new THREE.BufferAttribute(sd, 2))
  const m = new THREE.ShaderMaterial({
    uniforms: { uTime: U.uTime, uPx: { value: Math.min(devicePixelRatio, 2) } },
    vertexShader: /* glsl */ `
uniform float uTime; uniform float uPx; attribute vec2 aSeed; varying float vA;
void main() {
  vec3 p = position;
  p.y = mod(p.y - uTime * (0.32 + 0.28 * aSeed.y), 13.0) - 0.5;
  p.x += sin(uTime * 0.35 + aSeed.x * 40.0) * 0.45;
  p.z += cos(uTime * 0.27 + aSeed.x * 23.0) * 0.3;
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  gl_PointSize = (3.0 + 6.0 * aSeed.y * aSeed.y) * 22.0 / -mv.z * uPx;
  vA = (0.18 + 0.4 * aSeed.x) * (1.0 - smoothstep(24.0, 48.0, -mv.z)) * smoothstep(-0.5, 0.6, p.y);
  gl_Position = projectionMatrix * mv;
}`,
    fragmentShader: /* glsl */ `
varying float vA;
void main() {
  float d = length(gl_PointCoord - 0.5);
  float a = (smoothstep(0.5, 0.0, d) * 0.8 + smoothstep(0.22, 0.05, d) * 0.4) * vA;
  gl_FragColor = vec4(vec3(0.86, 0.92, 1.0) * a, 1.0);
}`,
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
  })
  const pts = new THREE.Points(g, m)
  pts.frustumCulled = false
  pts.visible = false
  scene.add(pts)
  return pts
})()

/* ── 크리스마스(12월 17~25일, 눈 내리는 밤 위에): 능선 몇 줄을 따라 꼬마전구 + 가장 높은 봉우리 위 별 ── */
const xmas = (() => {
  const grp = new THREE.Group()
  const bp = [], bs = []
  let top = { y: -1, x: 0, z: 0 }
  for (let r = 0; r < ROWS; r++) {
    const z = -ZR + (2 * ZR * r) / (ROWS - 1)
    for (let c = 0; c < COLS; c++) {
      const x = -XR + (2 * XR * c) / (COLS - 1)
      const edge = Math.min(1, (1 - Math.abs(x) / XR) * 6) * Math.min(1, (1 - Math.abs(z) / ZR) * 6)
      const y = heightOf(grid[r][c][0], grid[r][c][1]) * edge
      if (y > top.y) top = { y, x, z }
      if (r % 11 !== 5 || c % 2 !== 0 || z < -ZR * 0.82 || z > ZR * 0.6) continue  /* 앞쪽 평평한 곳은 뺌 */
      const tn = Math.min(1, y / (H * 0.9))
      if (tn < 0.06) continue
      bp.push(x, y + 0.035, z); bs.push(Math.random(), tn)
    }
  }
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(bp), 3))
  g.setAttribute('aSeed', new THREE.BufferAttribute(new Float32Array(bs), 2))
  const m = new THREE.ShaderMaterial({
    uniforms: { uTime: U.uTime, uIdle: U.uIdle, uPx: { value: Math.min(devicePixelRatio, 2) } },
    vertexShader: /* glsl */ `uniform float uTime; uniform float uIdle; uniform float uPx; attribute vec2 aSeed; varying float vB; varying vec3 vC;
void main() {
  vec3 p = position;
  p.y += uIdle * 0.06 * aSeed.y * sin(p.x * 1.1 + uTime * 0.9 + p.z * 0.35);
  float flow = pow(0.5 + 0.5 * sin(p.x * 0.9 + p.z * 0.4 - uTime * 1.3 * uIdle), 3.0);
  vB = (0.55 + 0.9 * flow) * smoothstep(0.06, 0.22, aSeed.y);
  vC = mix(vec3(1.0, 0.78, 0.42), vec3(1.0, 0.93, 0.8), step(0.5, aSeed.x));
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  gl_PointSize = (6.0 + 6.0 * flow) * 16.0 / -mv.z * uPx;
  gl_Position = projectionMatrix * mv;
}`,
    fragmentShader: /* glsl */ `varying float vB; varying vec3 vC;
void main() { float d = length(gl_PointCoord - 0.5); float a = (smoothstep(0.5, 0.0, d) * 0.55 + smoothstep(0.16, 0.04, d)) * vB; gl_FragColor = vec4(vC * a, 1.0); }`,
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
  })
  const bulbs = new THREE.Points(g, m); bulbs.frustumCulled = false; grp.add(bulbs)
  /* 별: 캔버스에 그린 다섯 꼭짓점 별 + 빛 번짐 */
  const cv = document.createElement('canvas'); cv.width = cv.height = 256
  const x2 = cv.getContext('2d')
  const gl = x2.createRadialGradient(128, 128, 0, 128, 128, 128)
  gl.addColorStop(0, 'rgba(255,220,150,0.55)'); gl.addColorStop(0.3, 'rgba(255,200,120,0.18)'); gl.addColorStop(1, 'rgba(255,200,120,0)')
  x2.fillStyle = gl; x2.fillRect(0, 0, 256, 256)
  x2.beginPath()
  for (let i = 0; i < 10; i++) { const a = -Math.PI / 2 + (i * Math.PI) / 5, rr = i % 2 ? 19 : 46; x2.lineTo(128 + Math.cos(a) * rr, 128 + Math.sin(a) * rr) }
  x2.closePath(); x2.fillStyle = '#ffe3a6'; x2.shadowColor = 'rgba(255,214,140,1)'; x2.shadowBlur = 18; x2.fill()
  const tex = new THREE.CanvasTexture(cv); tex.colorSpace = THREE.SRGBColorSpace
  const star = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, toneMapped: false, sizeAttenuation: false }))
  star.position.set(top.x, top.y + 1.35, top.z); star.scale.setScalar(0.11)
  grp.add(star)
  const beam = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(top.x, top.y + 0.1, top.z), new THREE.Vector3(top.x, top.y + 1.05, top.z)]),
    new THREE.LineBasicMaterial({ color: 0xffd79a, transparent: true, opacity: 0.35, toneMapped: false }))
  grp.add(beam)
  grp.userData.star = star
  grp.visible = false
  scene.add(grp)
  return grp
})()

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
  uniforms: { map: { value: haloTex }, uScale: { value: 1 }, uLight: { value: 0 }, uTime: U.uTime, uSkin: U.uSkin },
  vertexShader: /* glsl */ `
attribute float size; attribute vec3 color; varying vec3 vCol; varying float vTw; uniform float uScale; uniform float uTime;
void main() {
  /* 겨울 스킨: 점마다 다른 때 · 빠르기로 가끔 밝아짐(전구) */
  float h = fract(sin(dot(position.xz, vec2(12.9898, 78.233))) * 43758.5453);
  vTw = pow(0.5 + 0.5 * sin(uTime * (0.6 + 1.1 * h) + h * 6.2832), 8.0);
  vCol = color; vec4 mv = modelViewMatrix * vec4(position, 1.0); gl_PointSize = size * uScale / -mv.z; gl_Position = projectionMatrix * mv; }`,
  fragmentShader: /* glsl */ `
uniform sampler2D map; uniform float uLight; uniform float uSkin; varying vec3 vCol; varying float vTw;
void main() {
  float a = texture2D(map, gl_PointCoord).a;
  vec3 bulb = mix(vCol, vec3(1.0, 0.94, 0.82), vTw * 0.45 * uSkin) * (1.0 + uSkin * (1.1 * vTw - 0.2));
  gl_FragColor = uLight > 0.5 ? vec4(vCol, a * 0.5) : vec4(bulb * a, 1.0);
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
  /* 무리 이름을 누르면 그 무리의 곡 하나를 무작위로 고름 (2026-12-04 요청). 키보드로는 곡 목록 보기에서 고를 수 있음 */
  el.addEventListener('click', () => { via = 'mood'; pickFromMood(k) })
  labelsEl.appendChild(el)
  return { k, el, p: c, n: ids.length }
}).sort((a, b) => b.n - a.n)
function pickFromMood(k) {
  const ids = SONGS.map((s, i) => i).filter((i) => SONGS[i].cl === k && vis(i) && i !== sel)
  if (ids.length) choose(ids[Math.floor(Math.random() * ids.length)], false)
}
const songLabels = []
function rebuildSongLabels() {
  songLabels.forEach((l) => l.el.remove())
  songLabels.length = 0
  if (sel < 0) return
  const lab = [sel]
  if (arcBase() !== sel) lab.push(arcBase())
  lab.concat(nb.slice(0, 5)).filter((j, k, a) => a.indexOf(j) === k).forEach((j, k) => {
    const el = document.createElement('button')
    el.type = 'button'
    el.tabIndex = -1
    el.setAttribute('aria-hidden', 'true')
    el.className = 'slab' + (k === 0 ? ' on' : '')
    el.textContent = SONGS[j].t
    el.addEventListener('click', () => { via = 'label'; choose(j) })
    labelsEl.appendChild(el)
    songLabels.push({ el, j })
  })
}
const tip = $('#tip')
const status = $('#status')

/* ── 크기 ── */
/* 화면 크기가 바뀌면 다시 잼. 아이폰 크롬은 주소창이 접히거나 화면을 돌리거나 탭을 오갈 때
   resize 이벤트가 빠지기도 해서(2026-12-04 확인: 점이 위아래로 눌려 보임) 매 프레임 크기도 함께 확인함 */
let sizeW = 0, sizeH = 0
function resize() {
  const w = app.clientWidth, h = app.clientHeight
  if (!w || !h) return
  sizeW = w; sizeH = h
  renderer.setSize(w, h)
  camera.aspect = w / h
  /* 좁은 화면: 조금 더 물러나서 보기 */
  camera.fov = w < 700 ? 50 : 38
  camera.updateProjectionMatrix()
  haloMat.uniforms.uScale.value = h * renderer.getPixelRatio() * 0.9
}
addEventListener('resize', resize)
if (window.visualViewport) visualViewport.addEventListener('resize', resize)
addEventListener('orientationchange', () => setTimeout(resize, 300))
addEventListener('pageshow', resize)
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
  if (wide && innerHeight >= 520) {
    /* 오른쪽 패널만큼 왼쪽으로 비켜 보기 (눕힌 휴대폰은 frame()의 화면 밀기로 맞춤) */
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
let via = ''  /* 이용 기록: 이번 곡을 어디서 골랐는지 (choose 가 읽고 비움) */
function choose(i, focusPanel = false) {
  if (i === sel) { via = ''; return }
  sel = i
  if (i >= 0) track('select', { s: IDS[i], v: autoAdv ? 'chain' : via || 'other' })
  via = ''
  hideHint()
  setListen(false)
  /* 직접 고르면 그 곡이 이어 재생의 기준 곡이 됨. 이어 재생으로 넘어갈 때는 기준 곡의 목록을 그대로 둠 */
  if (!autoAdv) chain = i >= 0 ? startChain(i) : null
  nb = i < 0 ? [] : arcBase() !== i ? chain.list : vis10(i)
  controls.autoRotate = false
  if (i >= 0) {
    U.uRip.value.set(SONGS[i].x, SONGS[i].y, U.uTime.value)
    U.uRipAmp.value = REDUCED ? 0 : 0.55
    const [p, t] = viewFor(i)
    flyTo(p, t)
  }
  buildArcs(arcBase(), nb)
  rebuildSongLabels()
  renderPanel(focusPanel)
  if (i < 0) setPlaying(false)
  else if (playing) { t0 = performance.now(); mountVideo() }
  syncUrl(i)
  if (!playing && i >= 0) setTimeout(preload, 0)
  status.textContent = i >= 0 ? SONGS[i].t + ' 선택됨. ' + MOOD[SONGS[i].cl][0] + ' 무리. 비슷한 곡 ' + nb.length + '곡.' : '선택 해제'
}
function goHome() {
  choose(-1)
  flyTo(HOME.pos.clone(), HOME.target.clone(), 1.8)
  setTimeout(() => (controls.autoRotate = !REDUCED), 1900)
}

/* ── 패널 ── */
const panel = $('#panel')
/* 가사 해설 (2026-12-05): 해설이 있는 곡은 태그를 누르면 비슷한 곡 자리에 해설을 보여 줌. 곡마다 해설 하나, 누른 태그는 제목으로 */
const lyrBox = $('#p-lyr'), tagsBox = panel.querySelector('.p-tags')
let lyrPick = -1, lyrSong = -1
function setLyr(k) {
  const s = sel >= 0 ? SONGS[sel] : null
  if (!s || !s.desc || !(k >= 0 && k < s.tags.length)) k = -1
  const on = k >= 0
  /* PC에서는 패널 높이를 그대로 두어 목록과 해설을 오가도 판이 줄었다 늘었다 하지 않게 함 */
  if (on && !panel.classList.contains('lyr') && isWide()) panel.style.minHeight = panel.getBoundingClientRect().height + 'px'
  if (!on) panel.style.minHeight = ''
  lyrPick = k; lyrSong = on ? sel : -1
  panel.classList.toggle('lyr', on); lyrBox.hidden = !on
  tagsBox.classList.toggle('pick', on)
  tagsBox.querySelectorAll('span').forEach((e, i) => { e.classList.toggle('on', i === k); if (e.hasAttribute('role')) e.setAttribute('aria-expanded', String(i === k)) })
  if (on) {
    lyrBox.style.setProperty('--tg', moodColor(s.cl))
    lyrBox.querySelector('.p-lyr-t').textContent = s.tags[k]
    lyrBox.querySelector('.p-lyr-b').textContent = s.desc
    $('#p-lyr-x span').textContent = playing && chain ? '재생 순서' : '비슷한 곡'  // 돌아갈 목록 이름(재생 중에는 이어 재생 순서)
  }
}
function pickTag(e) {
  const sp = e.target.closest('.p-tags span[role]'); if (!sp) return
  const k = [...tagsBox.children].indexOf(sp)
  setLyr(k === lyrPick ? -1 : k)
}
tagsBox.addEventListener('click', pickTag)
tagsBox.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pickTag(e) } })
$('#p-lyr-x').addEventListener('click', () => { const k = lyrPick; setLyr(-1); const t = tagsBox.children[k]; if (t) t.focus() })
/* 잘린 태그(…)는 마우스를 올리면 전체 문장을 보여 줌. 잘렸을 때만 title을 붙임 */
panel.querySelector('.p-tags').addEventListener('mouseover', (e) => {
  const sp = e.target.closest('.p-tags span'); if (!sp) return
  if (sp.scrollWidth > sp.clientWidth + 1) sp.title = sp.textContent; else sp.removeAttribute('title')
})
function renderPanel(focus) {
  if (sel < 0) { panel.hidden = true; document.body.classList.remove('has-sel'); setListen(false); return }
  const s = SONGS[sel]
  panel.hidden = false
  document.body.classList.add('has-sel')
  panel.querySelector('.p-dot').style.background = moodColor(s.cl)
  panel.querySelector('.p-tags').style.setProperty('--tg', moodColor(s.cl))
  panel.querySelector('.p-mood-t').textContent = MOOD[s.cl][0]
  panel.querySelector('.p-title').textContent = s.t
  panel.querySelector('.p-meta').textContent = s.al + ' · ' + s.yr
  listenBtn.hidden = !listenLinks(sel).length
  const tags = panel.querySelector('.p-tags')
  tags.innerHTML = ''
  s.tags.forEach((t) => {
    const e = document.createElement('span'); e.textContent = t
    if (s.desc) { e.setAttribute('role', 'button'); e.tabIndex = 0; e.setAttribute('aria-controls', 'p-lyr'); e.setAttribute('aria-expanded', 'false') }
    tags.appendChild(e)
  })
  /* 같은 곡을 다시 그릴 때(이어 재생 표시 등)는 열어 둔 가사 해설 유지, 곡이 바뀌거나 재생이 시작되면 닫음 */
  setLyr(lyrSong === sel && !playing ? lyrPick : -1)
  const ol = panel.querySelector('.p-list')
  ol.innerHTML = ''
  /* 재생 중에는 목록이 곧 이어 재생 순서: 기준 곡 + 기준 곡의 비슷한 곡. 지금 곡 표시, 들은 곡은 흐리게 */
  const queue = playing && chain && sel >= 0
  panel.querySelector('.p-sub-t').textContent = queue ? '이어 재생 순서' : '비슷한 곡'
  loopBtn.hidden = !queue
  loopBtn.style.setProperty('--lp', moodColor(s.cl))
  const items = queue ? [chain.base].concat(nb) : nb
  let nowBtn = null
  items.forEach((j, n) => {
    const k = queue ? n - 1 : n
    const li = document.createElement('li')
    const b = document.createElement('button')
    b.type = 'button'
    const cls = []
    if (k >= 5) cls.push('far')
    if (queue && j === sel) { cls.push('now'); b.setAttribute('aria-current', 'true'); nowBtn = b }
    else if (queue && chain.played.has(j)) cls.push('done')
    b.className = cls.join(' ')
    b.innerHTML = '<span class="rk"></span><i></i><span class="tt"><b></b><small></small></span>'
    b.querySelector('.rk').textContent = k < 0 ? '' : String(k + 1).padStart(2, '0')
    b.querySelector('i').style.background = songHex(j)
    b.querySelector('b').textContent = SONGS[j].t
    b.querySelector('small').textContent = MOOD[SONGS[j].cl][0] + ' · ' + SONGS[j].al
    b.addEventListener('click', () => { via = 'near'; choose(j, true) })
    b.addEventListener('mouseenter', () => (hover = j))
    b.addEventListener('mouseleave', () => (hover = -1))
    li.appendChild(b)
    ol.appendChild(li)
  })
  /* 가로로 넘기는 칩 줄(휴대폰)에서는 지금 곡을 가운데로 */
  if (nowBtn && ol.scrollWidth > ol.clientWidth + 1) {
    const r = nowBtn.getBoundingClientRect(), o = ol.getBoundingClientRect()
    ol.scrollLeft += r.left - o.left - (o.width - r.width) / 2
  }
  if (focus) requestAnimationFrame(() => panel.querySelector('.p-title').focus({ preventScroll: true }))
}
$('#p-close').addEventListener('click', () => goHome())

/* ── 다른 앱에서 듣기: 스트리밍 사이트 7곳의 곡 페이지로 연결 (2026-12-04) ──
   LINKS 열 순서와 같음. 값이 숫자 · 짧은 문자열이면 곡 번호, 'http'로 시작하면 주소 그대로 */
/* 로고: 각 회사 공식 파일(국내 4곳 · YouTube Music은 App Store 공식 앱 아이콘, Spotify는 개발자 가이드라인 아이콘,
   Apple Music은 music.apple.com 아이콘)을 모양 · 색 그대로 크기만 줄여 public/logos/에 둠. 출처는 시안 폴더 로고_원본/출처.md */
const SVC = [
  ['멜론', (v) => 'https://www.melon.com/song/detail.htm?songId=' + v, 'melon'],
  ['지니', (v) => 'https://www.genie.co.kr/detail/songInfo?xgnm=' + v, 'genie'],
  ['벅스', (v) => 'https://music.bugs.co.kr/track/' + v, 'bugs'],
  ['FLO', (v) => 'https://www.music-flo.com/detail/track/' + v + '/details', 'flo'],
  ['YouTube Music', (v) => 'https://music.youtube.com/watch?v=' + v, 'ytmusic'],
  ['Spotify', (v) => 'https://open.spotify.com/track/' + v, 'spotify'],
  ['Apple Music', (v) => 'https://music.apple.com/kr/song/' + v, 'apple'],
]
const listenBtn = $('#listen'), listenPop = $('#listen-pop'), listenList = listenPop.querySelector('ul')
function listenLinks(i) {
  return (LINKS[i] || []).map((v, k) => (v ? [SVC[k][0], typeof v === 'string' && v.startsWith('http') ? v : SVC[k][1](v), SVC[k][2]] : null)).filter(Boolean)
}
function placeListen() {
  if (listenPop.hidden) return
  const b = listenBtn.getBoundingClientRect(), w = listenPop.offsetWidth, h = listenPop.offsetHeight
  /* 곡 패널 가운데에 맞춰 아래로 펼치고, 아래 자리가 모자라면(휴대폰의 아래쪽 패널) 위로 펼침 */
  const p = panel.getBoundingClientRect()
  const left = Math.min(Math.max(8, p.left + (p.width - w) / 2), innerWidth - w - 8)
  let top = b.bottom + 8
  if (top + h > innerHeight - 8) top = Math.max(8, b.top - h - 8)
  listenPop.style.left = left + 'px'
  listenPop.style.top = top + 'px'
}
function setListen(open, focusFirst = false) {
  if (open && sel >= 0) {
    const L = listenLinks(sel)
    if (!L.length) return
    listenList.innerHTML = ''
    L.forEach(([name, url, logo]) => {
      const li = document.createElement('li')
      const a = document.createElement('a')
      a.href = url; a.target = '_blank'; a.rel = 'noopener noreferrer'
      a.title = name
      const lg = document.createElement('img')
      lg.className = 'lp-logo'; lg.src = './logos/' + logo + '.png'; lg.alt = ''; lg.width = lg.height = 24
      a.appendChild(lg)
      a.setAttribute('aria-label', SONGS[sel].t + ', ' + name + '에서 듣기 (새 창)')
      a.addEventListener('click', () => { track('listen', { s: IDS[sel], svc: logo }); setListen(false) })
      li.appendChild(a)
      listenList.appendChild(li)
    })
    listenPop.hidden = false
    placeListen()
    if (focusFirst) listenList.querySelector('a').focus()
  } else listenPop.hidden = true
  listenBtn.setAttribute('aria-expanded', String(!listenPop.hidden))
}
/* 키보드로 열면(click의 detail 0) 첫 사이트에 초점 */
listenBtn.addEventListener('click', (e) => { if (listenPop.hidden && sel >= 0) track('listen_open', { s: IDS[sel] }); setListen(listenPop.hidden, e.detail === 0) })
listenPop.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') { e.stopPropagation(); setListen(false); listenBtn.focus() }
  if (['ArrowRight', 'ArrowLeft', 'ArrowDown', 'ArrowUp'].includes(e.key)) {
    e.preventDefault()
    const as = [...listenList.querySelectorAll('a')], k = as.indexOf(document.activeElement)
    as[(k + (e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : as.length - 1)) % as.length].focus()
  }
})
document.addEventListener('pointerdown', (e) => { if (!listenPop.hidden && !listenPop.contains(e.target) && !listenBtn.contains(e.target)) setListen(false) })
addEventListener('resize', placeListen)
panel.addEventListener('scroll', () => setListen(false), true)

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
    b.addEventListener('click', () => { q.value = ''; res.hidden = true; via = 'search'; choose(i, true) })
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
/* 돌리기 버튼 (2026-12-04): 두 손가락 회전 · 오른쪽 끌기를 몰라도 버튼으로 돌려 볼 수 있게. 한 번에 30도 */
function rotateBy(deg) {
  const off = camera.position.clone().sub(controls.target).applyAxisAngle(new THREE.Vector3(0, 1, 0), THREE.MathUtils.degToRad(deg))
  controls.autoRotate = false
  flyTo(controls.target.clone().add(off), controls.target.clone(), 0.6)
}
$('#rotl').addEventListener('click', () => rotateBy(30))
$('#rotr').addEventListener('click', () => rotateBy(-30))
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
    if (chain && chain.base !== sel && !vis(chain.base)) chain = startChain(sel)
    if (chain) chain.list = vis10(chain.base)
    nb = arcBase() !== sel ? chain.list : vis10(sel)
    buildArcs(arcBase(), nb)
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
/* 무리로 바로 건너뛰는 칩 줄 */
const listNav = document.createElement('nav')
listNav.className = 'l-nav'
listNav.setAttribute('aria-label', '무리로 이동')
$('#list .l-head').appendChild(listNav)
function renderList() {
  listBody.innerHTML = ''
  listNav.innerHTML = ''
  clKeys.forEach((k) => {
    const ids = SONGS.map((s, i) => i).filter((i) => SONGS[i].cl === k && vis(i))
    if (!ids.length) return
    const jb = document.createElement('button')
    jb.type = 'button'
    jb.innerHTML = '<i aria-hidden="true"></i><span></span>'
    jb.querySelector('i').style.background = moodColor(k)
    jb.querySelector('span').textContent = MOOD[k][0]
    jb.addEventListener('click', () => {
      const t = document.getElementById('lh-' + k)
      listBody.scrollTo({ top: t.closest('.l-sec').offsetTop - 8, behavior: REDUCED ? 'auto' : 'smooth' })
    })
    listNav.appendChild(jb)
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
      b.addEventListener('click', () => { setList(false, false); via = 'list'; choose(i, true) })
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
/* 이어 재생: 영상이 끝나면 기준 곡(직접 고른 곡)의 비슷한 곡 목록을 1위부터 차례로 재생.
   이어 재생 중에는 목록·아치를 기준 곡 것으로 고정해, 화면의 목록 순서가 곧 재생 순서가 됨.
   곡을 직접 고르거나 재생 버튼을 누르면 그 곡이 새 기준 곡 (2026-12-04 요청, 기준 곡 + 비슷한 곡 10곡) */
const CHAIN_MAX = 11 /* 기준 곡을 포함해 이어 재생하는 최대 곡 수 */
let chain = null, autoAdv = false, endedFor = -1
function startChain(i) { return { base: i, list: vis10(i), n: 1, played: new Set([i]), total: 1 } }
/* 계속 재생 (2026-12-05): 켜 두면 한 묶음(기준 곡 + 비슷한 곡)이 끝났을 때 마지막 곡을 새 기준 곡으로 삼아,
   그 곡과 비슷한 곡 중 아직 듣지 않은 곡으로 다음 묶음을 이어 감. 비슷한 곡을 모두 들었으면 지도에서 가장 가까운
   듣지 않은 곡으로 건너뜀. 이 브라우저에 설정을 기억함 */
let loopOn = (() => { try { return localStorage.getItem('sm-loop') === '1' } catch (e) { return false } })()
const loopBtn = $('#p-loop')
loopBtn.setAttribute('aria-pressed', String(loopOn))
loopBtn.addEventListener('click', () => {
  loopOn = !loopOn
  loopBtn.setAttribute('aria-pressed', String(loopOn))
  try { localStorage.setItem('sm-loop', loopOn ? '1' : '0') } catch (e) {}
})
function hopChain() {
  const heard = chain.played, ok = (j) => vis(j) && HL[j] && !heard.has(j)
  let list = SONGS[sel].nb.filter(ok).slice(0, opt.nbN)
  if (!list.length) {
    const s = SONGS[sel]
    let best = -1, bd = Infinity
    SONGS.forEach((t, j) => { if (!ok(j)) return; const d = (t.x - s.x) ** 2 + (t.y - s.y) ** 2; if (d < bd) { bd = d; best = j } })
    if (best >= 0) list = [best]
  }
  if (!list.length) return false
  chain = { base: sel, list, n: 1, played: heard, total: chain.total }
  return true
}
function arcBase() { return chain && chain.base >= 0 && sel >= 0 ? chain.base : sel }
function playNext() {
  if (!playing || sel < 0 || endedFor === sel) return
  endedFor = sel
  if (!chain) chain = startChain(sel)
  let next = chain.n < CHAIN_MAX ? chain.list.find((j) => vis(j) && HL[j] && !chain.played.has(j)) : undefined
  if (next == null && loopOn && hopChain()) next = chain.list[0]
  if (next == null) {
    const n = chain.total
    setPlaying(false)
    if (n > 1 && window.__smNotice) window.__smNotice('비슷한 곡 ' + (n - 1) + '곡까지 이어 재생했습니다.')
    return
  }
  chain.n++; chain.total++; chain.played.add(next)
  autoAdv = true
  try { choose(next) } finally { autoAdv = false }
}
/* 소리 페이드 인: 재생이 시작되면 1.5초 동안 소리를 0에서 원래 크기로 올림.
   휴대폰 브라우저는 페이지가 소리 크기를 바꾸지 못하게 막는 경우가 많아(특히 iPhone) 그때는 바로 원래 크기로 재생됨 */
/* 자막 끄기: YouTube 설정값에는 '항상 끄기'가 없어, 재생이 시작되면 자막 모듈을 내림.
   공식 문서에 없는 기능이라 YouTube가 바꾸면 다시 켜질 수 있음. 영상에 새겨진 자막은 지울 수 없음 */
let ccOffFor = -1
/* 시작 위치 보정: iPhone 등에서 플레이어를 새로 만들 때 시작 위치 설정(start)을 무시하고 0초부터 재생하는 경우가 있음.
   재생이 막 시작된 순간에는 위치를 맞게 알려 주다가 실제로는 처음부터 재생하기도 해서, 재생이 시작된 뒤 6초 동안
   매 프레임 위치를 확인하고, 하이라이트 구간 밖(시작보다 1.5초 넘게 앞, 또는 끝보다 뒤)이면 시작 위치로 옮김(0.8초 간격으로 다시 시도) */
let wantAt = -1, wantEnd = 0, wantUntil = 0, lastSeek = 0, seekN = 0
function checkStart() {
  if (wantAt < 0 || !yt || !yt.getCurrentTime || !yt.getPlayerState) return
  let st = -1
  try { st = yt.getPlayerState() } catch (e) {}
  if (st !== 1) return
  const now = performance.now()
  if (!wantUntil) wantUntil = now + 6000
  if (now > wantUntil) { wantAt = -1; return }
  try {
    const c = yt.getCurrentTime()
    if ((c < wantAt - 1.5 || c > wantEnd + 1) && now - lastSeek > 800) { lastSeek = now; seekN++; yt.seekTo(wantAt, true) }
  } catch (e) {}
}
function setWant(t, end) { wantAt = t; wantEnd = end; wantUntil = 0; lastSeek = 0; seekN = 0; everPlayed = false; lastC = -1 }
let everPlayed = false, lastC = -1
/* 다음 영상으로 막 바꾼 직후에는 플레이어가 이전 영상의 시간·상태를 잠시 돌려줌: 새 영상이 실제로 올라온 뒤에만 끝을 판단 */
function ytIsCurrent() {
  if (!yt || sel < 0 || !HL[sel] || performance.now() - t0 < 1500) return false
  try { const d = yt.getVideoData && yt.getVideoData(); if (d && d.video_id && d.video_id !== HL[sel][0]) return false } catch (e) {}
  return true
}
function captionsOff() {
  if (!yt) return
  ccOffFor = ytSong
  try { yt.unloadModule('captions') } catch (e) {}
  try { yt.unloadModule('cc') } catch (e) {}
}
const FADE_MS = 1500
let baseVol = 100, fadeT = null, fadePending = false
function fadeIn() {
  if (!yt || !yt.setVolume) return
  clearInterval(fadeT)
  const s0 = performance.now()
  fadeT = setInterval(() => {
    const k = Math.min(1, (performance.now() - s0) / FADE_MS)
    try { yt.setVolume(Math.round(baseVol * k * k)) } catch (e) {}
    if (k >= 1) { clearInterval(fadeT); fadeT = null }
  }, 50)
}
/* 소리 페이드 아웃: 하이라이트가 끝까지 재생될 때만, 끝나기 1.5초 전부터 소리를 0으로 내림.
   정지 · 다른 곡 고르기는 바로 반응해야 하므로 적용하지 않음 (2026-12-04 요청) */
const FADE_OUT_S = 1.5
let fadeOutFor = -1
function fadeOut(sec) {
  if (!yt || !yt.setVolume) return
  fadeOutFor = ytSong
  let v0 = baseVol
  try { const v = yt.getVolume(); if (v > 0) v0 = baseVol = v } catch (e) {}
  clearInterval(fadeT)
  const s0 = performance.now(), D = Math.max(300, sec * 1000)
  fadeT = setInterval(() => {
    const k = Math.min(1, (performance.now() - s0) / D)
    try { yt.setVolume(Math.round(v0 * (1 - k) * (1 - k))) } catch (e) {}
    if (k >= 1) { clearInterval(fadeT); fadeT = null }
  }, 50)
}
/* 페이드 아웃 뒤 사용자가 앞으로 되감으면 소리를 되돌림 */
function undoFadeOut() {
  fadeOutFor = -1
  clearInterval(fadeT); fadeT = null
  try { yt.setVolume(baseVol) } catch (e) {}
}
function muteForFade() {
  fadeOutFor = -1
  if (!yt || !yt.setVolume) return
  /* 페이드 도중이 아니면 지금 소리 크기(사용자가 YouTube 화면에서 바꾼 값)를 기억해 둠 */
  try { if (!fadeT && !fadePending) { const v = yt.getVolume(); if (v > 0) baseVol = v } yt.setVolume(0) } catch (e) {}
  clearInterval(fadeT); fadeT = null
  fadePending = true
}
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
  clearInterval(fadeT); fadeT = null; fadePending = false; fadeOutFor = -1
  if (yt && yt.destroy) { try { yt.destroy() } catch (e) {} }
  yt = null; ytSong = -1
  if (ytBox) { ytBox.classList.remove('has-yt', 'v-err', 'need-tap'); const f = ytBox.querySelector('.v-yt'); if (f) f.remove(); resetPh(ytBox) }
  ytBox = null
}
/* 미리 준비(2026-12-04): iPhone의 모든 브라우저는 영상 화면을 직접 누르지 않으면 소리 있는 재생을 막음.
   곡을 고르면 보이지 않는 곳(.vid.pre)에 플레이어를 미리 만들어 영상을 준비해 두고, 재생 버튼을 누르는 순간
   같은 플레이어에서 바로 playVideo()를 부르면 iPhone에서도 한 번에 소리와 함께 재생됨.
   준비가 끝나기 전에 재생을 누르면 영상 아래 줄에 '영상을 눌러 재생합니다' 안내가 뜸 */
let cuedFor = -1
function preload() {
  if (playing || sel < 0 || NO_EMBED || !HL[sel]) return
  /* 보이지 않는 동안 키보드 · 화면 낭독기가 들어가지 않게 inert */
  vids.forEach((v) => { v.hidden = false; v.classList.add('pre'); v.inert = true })
  mountVideo(null, true)
}
async function mountVideo(at, pre = false) {
  if ((!playing && !pre) || sel < 0) return
  const box = shownVid(), h = HL[sel], i = sel
  if (!box || !h) return
  if (NO_EMBED) { vids.forEach((v) => showLink(v, i)); return }
  if (yt && ytBox === box && yt.loadVideoById && at == null) {
    /* 이미 만든 플레이어: 미리 준비면 영상만 바꿔 대기, 재생이면 준비해 둔 영상을 바로 재생 */
    if (pre) { ytSong = i; cuedFor = i; try { yt.cueVideoById({ videoId: h[0], startSeconds: h[1], endSeconds: h[2] }) } catch (e) {} return }
    if (cuedFor === i && ytSong === i) {
      cuedFor = -1; t0 = performance.now(); endedFor = -1
      muteForFade(); setWant(h[1], h[2])
      try { yt.playVideo() } catch (e) {}
      return
    }
    cuedFor = -1
    ytSong = i; t0 = performance.now()
    if (box.classList.contains('v-err')) { box.classList.remove('v-err'); resetPh(box) }
    endedFor = -1
    muteForFade()
    setWant(h[1], h[2])
    yt.loadVideoById({ videoId: h[0], startSeconds: h[1], endSeconds: h[2] })
    return
  }
  unmountVideo()
  ytBox = box; ytSong = i; t0 = performance.now(); endedFor = -1
  box.classList.add('has-yt')
  const wrap = document.createElement('div')
  wrap.className = 'v-yt'
  const host = document.createElement('div')
  wrap.appendChild(host)
  box.querySelector('.v-ph').appendChild(wrap)
  const start = at != null ? Math.floor(at) : h[1]
  setWant(start, h[2])
  const ok = await loadYT()
  if (ytBox !== box || ytSong !== i || (!playing && !pre)) return
  cuedFor = pre && !playing ? i : -1
  if (ok) {
    yt = new window.YT.Player(host, {
      width: '100%', height: '100%', videoId: h[0],
      playerVars: { start, end: h[2], autoplay: pre && !playing ? 0 : 1, playsinline: 1, rel: 0, modestbranding: 1, cc_load_policy: 0, iv_load_policy: 3 },
      events: {
        onReady: (e) => { if (!playing) return; cuedFor = -1; muteForFade(); try { e.target.playVideo() } catch (er) {} },
        onStateChange: (e) => {
          if (e.data === 1) { captionsOff(); checkStart() }
          if (e.data === 1 && fadePending) { fadePending = false; fadeIn() }
          if (e.data === 0 && ytBox === box && ytIsCurrent()) playNext()
        },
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
/* 패널 내려놓기: 재생이 멈추면 다시 펼침. 내려놓은 상태에서 제목줄을 눌러도 펼침 */
const foldBtn = $('#p-fold')
function setFold(on) {
  document.body.classList.toggle('p-folded', on)
  foldBtn.setAttribute('aria-expanded', String(!on))
  const t = on ? '패널 펼치기' : '패널 내려놓기'
  foldBtn.setAttribute('aria-label', t); foldBtn.title = t
}
foldBtn.addEventListener('click', (e) => { e.stopPropagation(); setFold(!document.body.classList.contains('p-folded')) })
let foldDragAt = 0
panel.querySelector('.p-head').addEventListener('click', (e) => {
  if (performance.now() - foldDragAt < 400) return
  if (document.body.classList.contains('p-folded') && !e.target.closest('button')) setFold(false)
})
/* 제스처: 재생 중 세로 휴대폰에서 곡 패널의 제목줄을 아래로 끌면 내려놓고, 위로 끌면 펼침.
   끄는 동안 패널이 손가락을 살짝 따라오고(저항을 줌), 40px 넘게 끌고 놓으면 바뀜 */
{
  const head = panel.querySelector('.p-head')
  let y0 = 0, x0 = 0, dy = 0, drag = false, on = false
  head.addEventListener('touchstart', (e) => {
    on = playing && !isWide() && e.touches.length === 1
    if (!on) return
    y0 = e.touches[0].clientY; x0 = e.touches[0].clientX; dy = 0; drag = false
  }, { passive: true })
  head.addEventListener('touchmove', (e) => {
    if (!on) return
    const t = e.touches[0], ddy = t.clientY - y0, ddx = t.clientX - x0
    if (!drag && Math.abs(ddy) > 8 && Math.abs(ddy) > Math.abs(ddx)) { drag = true; panel.style.transition = 'none' }
    if (!drag) return
    e.preventDefault()
    dy = ddy
    const folded = document.body.classList.contains('p-folded')
    const v = folded ? (dy < 0 ? dy * 0.45 : dy * 0.15) : (dy > 0 ? dy * 0.6 : dy * 0.15)
    panel.style.translate = '0 ' + Math.round(Math.max(-60, Math.min(120, v))) + 'px'
  }, { passive: false })
  const end = () => {
    if (!on) return
    on = false
    if (!drag) return
    foldDragAt = performance.now()
    panel.style.transition = ''
    panel.style.translate = ''
    const folded = document.body.classList.contains('p-folded')
    if (!folded && dy > 40) setFold(true)
    else if (folded && dy < -40) setFold(false)
  }
  head.addEventListener('touchend', end)
  head.addEventListener('touchcancel', end)
}
function setPlaying(on) {
  playing = on
  if (!on) setFold(false)
  if (on) t0 = performance.now()
  document.body.classList.toggle('playing', on)
  playBtn.querySelector('span').textContent = on ? '정지' : '재생'
  playBtn.setAttribute('aria-pressed', String(on))
  vids.forEach((v) => { v.hidden = !on; v.classList.remove('pre'); v.inert = false })
  if (on && sel >= 0) vids.forEach((v) => (v.querySelector('.v-t').textContent = SONGS[sel].t))
  if (on) mountVideo(); else unmountVideo()
  if (!on && sel >= 0 && chain && chain.base !== sel) {
    /* 이어 재생이 끝나거나 멈추면 지금 곡이 기준 곡: 목록·아치를 지금 곡의 비슷한 곡으로 되돌림 */
    chain = startChain(sel); nb = chain.list; buildArcs(sel, nb); rebuildSongLabels()
  }
  if (sel >= 0) renderPanel(false)
  if (!on) preload()
}
playBtn.addEventListener('click', () => {
  if (!playing && sel >= 0) { chain = startChain(sel); track('play', { s: IDS[sel] }) }
  setPlaying(!playing)
})
document.querySelectorAll('.v-x').forEach((b) => b.addEventListener('click', () => { setPlaying(false); playBtn.focus() }))
addEventListener('resize', () => {
  /* 재생 전: 화면이 돌아가 영상 칸이 바뀌면 새 칸에 다시 준비 */
  if (!playing) { if (ytBox && sel >= 0 && shownVid() !== ytBox) preload(); return }
  if (!ytBox) return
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
  if (ytSong === sel) checkStart()
  /* 재생을 눌렀는데 2초가 지나도 영상이 한 번도 실제로 재생되지 않았으면(시작 전 · 대기 · 일시정지로 남음) 자동 재생이 막힌 것:
     영상 아래 줄에 영상을 누르라는 안내(iPhone의 모든 브라우저 등). 재생 시간이 실제로 흐른 적이 있으면(사용자가 직접 멈춘 경우 등) 띄우지 않음 */
  if (ytBox && yt && yt.getPlayerState) {
    let s0 = -1
    try { s0 = yt.getPlayerState() } catch (e) {}
    if (s0 === 1) { try { const c = yt.getCurrentTime(); if (lastC >= 0 && c > lastC + 0.05) everPlayed = true; lastC = c } catch (e) {} }
    ytBox.classList.toggle('need-tap', !everPlayed && s0 !== 1 && s0 !== 3 && performance.now() - t0 > 2000)
  }
  let el = (performance.now() - t0) / 1000
  if (yt && yt.getCurrentTime) { try { const c = yt.getCurrentTime(); if (c > 0) el = c - h[1] } catch (e) {} }
  /* 상태 이벤트가 늦거나 오지 않는 환경(기기가 느릴 때 등)을 위한 보조 확인: 플레이어 상태를 직접 읽음 */
  if (yt && yt.getPlayerState && ytSong === sel) {
    let st = -1
    try { st = yt.getPlayerState() } catch (e) {}
    /* 다음 영상으로 막 바꾼 직후에는 플레이어가 이전 영상의 시간·상태를 잠시 돌려줌: 새 영상이 실제로 올라온 뒤에만 끝을 판단 */
    if (!ytIsCurrent()) st = -1
    if (st === 1 && ccOffFor !== ytSong) captionsOff()
    if (st === 1 && fadePending) { fadePending = false; fadeIn() }
    if (st === 1 && !fadePending && fadeOutFor !== ytSong && el >= len - FADE_OUT_S && el < len) fadeOut(len - el)
    else if (st === 1 && fadeOutFor === ytSong && el < len - FADE_OUT_S - 0.5) undoFadeOut()
    if (st === 0 || (st === 1 && el >= len - 0.2)) playNext()
  }
  /* YouTube API 없이 일반 embed로 재생할 때는 끝을 알 수 없어 시계로 판단 */
  if (!yt && ytBox && el >= len + 1) playNext()
  el = Math.min(Math.max(el, 0), len)
  vids.forEach((v) => {
    v.querySelector('.v-fill').style.width = ((el / len) * 100).toFixed(1) + '%'
    const tap = v === ytBox && v.classList.contains('need-tap')
    v.querySelector('.v-time').textContent = tap ? '영상을 눌러 재생합니다' : KIND[h[3]] + ' · 하이라이트 ' + mmss(el) + ' / ' + mmss(len)
    v.querySelector('.v-t').textContent = SONGS[sel].t
  })
}

/* ── 첫 방문 안내 ── */
const hint = $('#hint')
function hideHint() { hint.classList.add('gone') }
let guide = null  /* 사용법 안내(guide.js). 맨 아래에서 만듦 */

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
  if (e.pointerType === 'mouse' && e.button !== 0) return  // 오른쪽 클릭(회전용)으로는 곡을 고르지 않음
  const r = cv.getBoundingClientRect()
  const i = pickAt(e.clientX - r.left, e.clientY - r.top)
  if (i >= 0) { via = 'map'; choose(i) }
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
/* 세로 휴대폰에서 곡 패널(재생 중 영상 포함)이 길어져 오른쪽 조작 버튼 줄의 아래쪽을 덮으면,
   버튼 줄을 가로 한 줄로 눕혀 패널 위에 둠 (2026-12-04) */
const ctrlsEl = $('.ctrls')
let ctrlsColH = 0
function fitCtrls() {
  const row = ctrlsEl.classList.contains('ctrls-row')
  let want = false
  if (!isWide() && !panel.hidden) {
    if (!row) ctrlsColH = ctrlsEl.offsetHeight
    want = ctrlsEl.getBoundingClientRect().top + ctrlsColH + 10 > panel.getBoundingClientRect().top
  }
  if (want !== row) ctrlsEl.classList.toggle('ctrls-row', want)
}
function frame() {
  if (app.clientWidth !== sizeW || app.clientHeight !== sizeH || renderer.domElement.clientWidth !== sizeW || renderer.domElement.clientHeight !== sizeH) resize()
  const rawDt = clock.getDelta()
  const dt = Math.min(rawDt, 0.05)
  const land = innerHeight < 520 && innerWidth >= 640
  const wx = sel >= 0 && land ? freeShiftX() : 0, wy = sel >= 0 && !isWide() ? freeShiftY() : 0
  if (Math.abs(wx - shift.x) > 1e-4 || Math.abs(wy - shift.y) > 1e-4) {
    /* 실제 흐른 시간 기준(약 0.5초)으로 맞춤: 느린 기기에서도 화면 밀기가 늦게 끝나지 않게 */
    const k = REDUCED ? 1 : 1 - Math.exp(-rawDt * 6)
    shift.x += (wx - shift.x) * k
    shift.y += (wy - shift.y) * k
    const w = app.clientWidth, h = app.clientHeight
    if (Math.abs(shift.x) < 1e-3 && Math.abs(shift.y) < 1e-3 && !wx && !wy) { shift.x = shift.y = 0; camera.clearViewOffset() } else camera.setViewOffset(w, h, shift.x * w, shift.y * h, w, h)
  }
  const t = (U.uTime.value += dt)
  if (xmas.visible && !REDUCED) { const st = xmas.userData.star; st.scale.setScalar(0.11 + 0.008 * Math.sin(t * 1.6)); st.material.rotation = Math.sin(t * 0.4) * 0.08 }
  if (tween) {
    const k = Math.min(1, (performance.now() - tween.s) / tween.d)
    const e = k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2
    camera.position.lerpVectors(tween.p0, tween.p1, e)
    controls.target.lerpVectors(tween.t0, tween.t1, e)
    if (k >= 1) tween = null
  }
  controls.update()
  /* 한 손가락 이동으로 지도 밖으로 멀리 나가지 않게, 시선 중심을 지형 범위 안으로 묶음 */
  if (!tween) {
    const tg = controls.target
    const cx = THREE.MathUtils.clamp(tg.x, -XR, XR), cz = THREE.MathUtils.clamp(tg.z, -ZR, ZR)
    if (cx !== tg.x || cz !== tg.z) { camera.position.x += cx - tg.x; camera.position.z += cz - tg.z; tg.x = cx; tg.z = cz }
  }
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
  if (guide) guide.tick()
  fitCtrls()
  requestAnimationFrame(frame)
}

/* ── 이름표 ── */
const W = () => app.clientWidth, Hh = () => app.clientHeight
function placeLabels() {
  const dist = camera.position.distanceTo(controls.target)
  /* 무리 이름표: 큰 무리부터 자리를 잡고, 겹치면 위로 비켜 섬 */
  const taken = []
  /* 사용법 안내 글 둘레에는 무리 이름을 띄우지 않음 */
  const gz = document.querySelector('#guide:not([hidden]) .g-zone'), gr = gz && gz.getBoundingClientRect()
  /* 세로 휴대폰: 오른쪽 위 조작 버튼 줄 높이에 걸리는 무리 이름은 버튼 왼쪽으로 비켜 놓음 */
  const cr = isWide() ? null : document.querySelector('.ctrls').getBoundingClientRect()
  moodLabels.forEach((m) => {
    const [x0, y0, z] = scrPt(m.p)
    const w = m.w || (m.w = m.el.offsetWidth), h = 18
    let y = y0
    /* 좁은 화면에서 이름표가 좌우로 잘리지 않게 화면 안쪽으로 밀어 넣음 */
    let x = Math.min(Math.max(x0, w / 2 + 8), W() - w / 2 - 8)
    if (cr && y0 > cr.top && y0 - h < cr.bottom + 4) x = Math.min(x, cr.left - w / 2 - 6)
    for (let k = 0; k < 8 && taken.some((q) => x - w / 2 < q[0] + q[2] && x + w / 2 > q[0] && y - h < q[1] + q[3] && y > q[1]); k++) y -= h + 2
    taken.push([x - w / 2, y - h, w, h])
    /* 위쪽 제목 · 버튼 줄과 아래 검색창 자리에는 무리 이름을 띄우지 않음 */
    const topBand = isWide() ? 96 : 84
    const inGuide = gr && gr.width && x - w / 2 < gr.right && x + w / 2 > gr.left && y - h < gr.bottom && y > gr.top
    const show = z < 1 && x0 > -40 && x0 < W() + 40 && y > topBand && y < Hh() - 110 && !inGuide
    m.el.style.transform = 'translate(-50%,-100%) translate(' + x.toFixed(1) + 'px,' + y.toFixed(1) + 'px)'
    /* 곡을 고르면 그 곡의 무리 이름만 남기고 나머지는 숨김(흐린 글자를 남기지 않음) */
    const o = sel >= 0 ? (m.k === SONGS[sel].cl ? 0.9 : 0) : dist > 14 ? 1 : 0.85
    m.el.style.opacity = show ? o : 0
    m.el.style.pointerEvents = show && o > 0 ? 'auto' : 'none'
  })
  const placed = []
  const blocks = songLabels.length ? obstacles() : []
  songLabels.forEach(({ el, j }, k) => {
    const [x, y, z] = scrPt(songPos[j])
    const w = el.offsetWidth, h = el.offsetHeight
    let px = x - w / 2, py = y - h - 14
    for (let m = 0; m < 6 && placed.some((q) => px < q[0] + q[2] && px + w > q[0] && py < q[1] + q[3] && py + h > q[1]); m++) py -= h + 4
    placed.push([px, py, w, h])
    el.style.transform = 'translate(' + px.toFixed(1) + 'px,' + py.toFixed(1) + 'px)'
    /* 제목 · 버튼 · 패널 · 검색창에 겹치는 이름표는 숨김 */
    const hit = blocks.some((r) => px < r.right && px + w > r.left && py < r.bottom && py + h > r.top)
    const edge = py < 4 || px < 4 || px + w > W() - 4
    const on = z < 1 && !hit && !edge
    el.style.opacity = on ? 1 : 0
    el.style.pointerEvents = on ? '' : 'none'
  })
}
const OBS = ['header', '.tools', '.ctrls', '#panel', '.find label', '#guide:not([hidden]) .g-zone']
function obstacles() {
  const out = []
  OBS.forEach((q) => { const e = document.querySelector(q); if (e && !e.hidden) { const r = e.getBoundingClientRect(); if (r.width && r.height) out.push(r) } })
  return out
}
/* 눕힌 휴대폰: 고른 곡이 왼쪽 빈자리(조작 버튼 · 패널 왼쪽) 가운데에 오도록 */
function freeShiftX() {
  const w = app.clientWidth
  if (panel.hidden) return 0.2
  const right = Math.min(...['#panel', '.ctrls'].map((q) => { const e = document.querySelector(q); return e ? e.getBoundingClientRect().left : w }))
  if (!(right > 120)) return 0.2
  return Math.min(0.4, Math.max(0, (w / 2 - right / 2) / w))
}
/* 세로 휴대폰: 고른 곡이 위쪽 버튼 줄과 패널 사이 빈자리에 오도록 화면을 미는 비율 */
function freeShiftY() {
  const h = app.clientHeight
  if (panel.hidden) return 0.2
  const top = Math.max(...['header', '.tools'].map((q) => { const e = document.querySelector(q); return e ? e.getBoundingClientRect().bottom : 0 }))
  const bottom = panel.getBoundingClientRect().top
  if (!(bottom > top + 40)) return 0.2
  /* 비슷한 곡은 대개 고른 곡 뒤쪽(화면 위)에 있으므로 빈자리의 60% 높이에 둠 */
  return Math.min(0.4, Math.max(0, (h / 2 - (top + (bottom - top) * 0.6)) / h))
}

/* ── 라이트 · 다크 전환 ── */
function applyTheme() {
  const T = THEME[theme]
  document.documentElement.dataset.theme = theme
  const W = winterOn()
  document.documentElement.dataset.skin = W ? 'winter' : ''
  BG.set(bgHex())
  FOG.copy(BG).convertLinearToSRGB()
  renderer.setClearColor(BG, 1)
  scene.fog.color.copy(BG)
  U.uSkin.value = W ? 1 : 0
  snow.visible = W && !REDUCED
  xmas.visible = W && XMAS
  U.uGlowCol.value.set(T.glow)
  lineGeos.forEach(({ g, dark, light, winter }) => { g.attributes.color.array.set(isLight() ? light : W ? winter : dark); g.attributes.color.needsUpdate = true })
  SONGS.forEach((s, i) => songCol[i].set(songHex(i)))
  const L = isLight()
  haloMat.uniforms.uLight.value = L ? 1 : 0
  haloMat.blending = L ? THREE.NormalBlending : THREE.AdditiveBlending
  haloMat.needsUpdate = true
  arcMat.uniforms.uLight.value = L ? 1 : 0
  arcMat.blending = L ? THREE.NormalBlending : THREE.AdditiveBlending
  arcMat.needsUpdate = true
  moodLabels.forEach((m) => (m.el.querySelector('i').style.background = moodColor(m.k)))
  if (sel >= 0) { buildArcs(arcBase(), nb); renderPanel(false) }
  const tb = $('#theme-btn')
  tb.setAttribute('aria-label', L ? '다크 모드로 바꾸기' : '라이트 모드로 바꾸기')
  tb.setAttribute('title', L ? '다크 모드' : '라이트 모드')
  const meta = document.querySelector('meta[name="theme-color"]')
  if (meta) meta.content = bgHex()
  const sk = $('#opt-skin')
  sk.hidden = !SKIN
  sk.setAttribute('aria-pressed', String(W))
}
/* 눈 내리는 밤 켜고 끄기. 라이트 테마에서 켜면 밤 테마로 바꿔 보여 줌 */
$('#opt-skin').addEventListener('click', () => {
  if (winterOn()) skinOff = true
  else { skinOff = false; if (isLight()) { theme = 'dark'; try { localStorage.setItem('nanari-terrain-theme', theme) } catch (e) {} } }
  try { if (skinOff) localStorage.setItem(SKIN_KEY, '1'); else localStorage.removeItem(SKIN_KEY) } catch (e) {}
  applyTheme()
})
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
  via = 'url'; choose(i)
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

/* ── 사용법 안내 (2026-12-04): 처음 온 브라우저에서 한 번. 메뉴의 '사용법 다시 보기'로 다시 열 수 있음 ── */
/* 첫 단계가 짚을 봉우리: 화면 안쪽(제목 · 검색창을 피한 자리)에서 가장 높이 솟은 곡 */
function guidePeak() {
  let best = -1, by = -1e9
  for (let i = 0; i < N; i++) {
    if (!vis(i)) continue
    const [x, y, z] = scrPt(songPos[i])
    if (z > 1 || x < W() * 0.2 || x > W() * 0.8 || y < Hh() * 0.25 || y > Hh() * 0.7) continue
    if (songPos[i].y > by) { by = songPos[i].y; best = i }
  }
  return best
}
/* 점 · 재생 · 듣기 단계에서 짚을 곡: 화면 가운데 가까이 보이고, 하이라이트와 음원 링크가 있는 곡 */
function guideSong() {
  let best = -1, bd = 1e9
  const cx = W() / 2, cy = Hh() * 0.48
  for (let i = 0; i < N; i++) {
    if (!vis(i) || !HL[i] || !listenLinks(i).length) continue
    const [x, y, z] = scrPt(songPos[i])
    if (z > 1 || x < 60 || x > W() - 60 || y < 140 || y > Hh() - 180) continue
    const d = Math.hypot(x - cx, y - cy)
    if (d < bd) { bd = d; best = i }
  }
  return best
}
guide = createGuide({
  songPt: (i) => scrPt(songPos[i]),
  pickPeak: guidePeak,
  pickSong: guideSong,
  getSel: () => sel,
  settled: () => tween === null,
  open: (i) => { via = ''; choose(i) },
  home: goHome,
  setListen: (o) => setListen(o),
  rotate: rotateBy,
  hold: (h) => { controls.autoRotate = h ? false : !REDUCED && sel < 0 },
  hideHint,
  reduced: REDUCED,
})
$('#open-guide').addEventListener('click', () => { setMenu(false); guide.start(true) })
if (!guideSeen()) setTimeout(() => guide.start(), sel >= 0 ? 2000 : 3000)
