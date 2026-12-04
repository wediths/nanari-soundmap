# NANARI SOUND MAP · 소리의 지형 (이용자 화면)

디자인 전달본(2026-12-04, `개발자_전달_2026-12-04/01_사운드맵_소스`)을 옮겨 와, 지도 데이터를 서버에서 받도록 바꾼 것입니다.

DAY6의 186곡을 분위기 무리에 따라 하나의 산맥으로 그린 3D 지도입니다. 곡이 많이 모인 곳은 봉우리가 되고, 봉우리는 그 자리를 채운 무리의 색으로 물듭니다. 곡을 고르면 능선을 타고 물결이 퍼지고, 비슷한 곡까지 빛의 아치가 이어집니다.

디자이너 시안(`03_디자이너_원본/사운드맵`)에 다음을 더한 버전입니다.
- 서비스 소개 페이지 교체, 라이트 모드와 워드마크 글꼴 SUIT로 통일
- YouTube 하이라이트 재생, 곡별 주소(`#song-<번호>`)
- 상태 화면: 불러오는 중, 오류 2종, 영상 재생 불가, 잘못된 곡 주소 알림
- 링크 공유 이미지(OG)·아이콘
- 배포본에서 주석 제거, 쓰지 않는 글꼴 제외

## 실행

```bash
npm install
npm run build   # src/entry.js(+ main.js) → public/app.js (압축) + src/index.html → public/index.html (주석 제거)
npm run serve   # http://localhost:8080 (python3 필요)
```

- `npm run dev`: JS만 다시 묶어 보여 줍니다. **`src/index.html`을 고친 뒤에는 `npm run build`(또는 `npm run build:html`)를 해야 `public/index.html`에 반영됩니다.**
- 결과물은 `public/` 폴더 하나(정적 파일)입니다. 배포는 Vercel(ID-05)이 `web/` 에서 `npm run build` 뒤 `public/` 만 올립니다(`vercel.json`).

## 구성

| 경로 | 내용 |
|------|------|
| `src/index.html` | 화면 구조·CSS·상태 화면 스크립트 (주석 포함 원본) |
| `src/main.js` | 3D 장면, 상호작용, 영상, 주소 처리 (three.js, 프레임워크 없음) |
| `src/entry.js` | 데이터를 받은 뒤 `main.js`를 엶. 실패하면 오류 화면 |
| `src/data.js` | 지도 데이터 받기 · 바꾸기(`SONGS` `HL` `IDS` `LINKS` `MOOD` `MOOD_L`). `LINKS`는 지도 데이터의 `links` 주소를 그대로 씀(디자인 전달본의 `links.js` · `make-links.mjs`는 쓰지 않음) |
| `public/logos/` | 음원 서비스 로고 7개. 출처는 `docs/음원서비스_로고_출처.md` |
| `public/map.json` | 정적 사본(API가 안 될 때) |
| `scripts/fetch-map.mjs` | 공개 중인 지도 데이터를 `public/map.json`으로 받음 |
| `scripts/build-html.mjs` | `src/index.html`의 주석을 지워 `public/index.html`로 씀 |
| `public/` | 배포 파일: `index.html`, `app.js`, `SUIT-Variable.woff2`, `intro/`(서비스 소개 이미지·CSS), `icons/`, `og.jpg`, `manifest.webmanifest` |
| `docs/` | 디자이너의 접근성·레이아웃 점검 문서, 참고 화면 |

의존성은 `three` 0.180.0 하나이고, 묶기는 `esbuild` 0.28.2로 합니다.

## 데이터 (ID-06, ID-24~26)

지도 데이터는 코드에 넣지 않고 화면을 열 때 받습니다.

1. 서버 API `https://soundmap-api.nanari.today/api/map` (6초 안에 못 받으면 2로)
2. 함께 올린 정적 사본 `public/map.json`

형식은 저장소 `docs/공개본_형식_v1.md`의 "공개 응답"입니다(화면에 쓰는 값만). `src/data.js`가 이것을 `main.js`가 읽는 모양으로 바꿉니다.

| main.js 값 | 공개 응답에서 |
|---|---|
| `SONGS[i]` `t` `al` `yr` `x` `y` `s` `cl` `tags` `solo` | `title` `album` `year` `p2[0]` `p2[1]` `size` `cluster` `tags` `kind == 'solo'` |
| `SONGS[i].nb` | `near`(곡 번호)를 SONGS 순서 번호로 |
| `SONGS[i].D` (다크 곡 색) | 제 무리 다크 색을 `mix.with` 무리 다크 색 쪽으로 `mix.ratio`만큼 섞음(ID-25) |
| `MOOD[글자]` = [이름, 다크 색], `MOOD_L[글자]` | `clusters[]`의 `name`, `color_dark`, `color`(ID-24: 관리자 화면에서 판의 무리 이름 · 색을 고치면 화면에도 반영) |
| `HL[i]` | `highlight`: `[video, start, end ?? start + 30, mv → 'L' / audio → 'A']` |
| `IDS[i]` | `id` (곡별 주소 `#song-<번호>`) |

- 정적 사본 갱신: 판을 공개한 뒤 `npm run fetch-map` → `public/map.json`을 커밋.
- 맥에서 로컬 API로 보기: `npx esbuild src/entry.js --bundle --minify --format=iife --outfile=public/app.js '--define:__MAP_API__="http://127.0.0.1:8791/api/map"'` 뒤 `npm run serve`.
- `public/app.js`는 빌드 결과라 저장소에 넣지 않습니다(배포할 때 `npm run build`).

## 화면 동작

- **첫 화면:** 위에서 내려앉으며 산맥 전체가 보이고, 손대기 전에는 천천히 돕니다. 무리 이름이 봉우리 위에 떠 있습니다.
- **탐색:** 끌기·휠·두 손가락으로 회전, 확대, 이동(OrbitControls). 오른쪽 아래(모바일은 위쪽) 버튼으로 확대·축소·지도 전체 보기·처음 화면으로.
- **곡 고르기:** 지도의 점 클릭, 검색(제목), 메뉴의 "곡 목록 보기"(무리별 목록).
- **곡을 고른 뒤:** 카메라가 봉우리로 내려앉고 물결이 퍼지며, 비슷한 곡 10개(메뉴에서 5개로)로 빛의 아치가 이어집니다. 곡 패널에는 무리, 제목, 앨범·연도, 태그, 재생, 비슷한 곡 목록이 나옵니다.
- **곡별 주소:** 곡을 고르면 주소가 `#song-<번호>`로 바뀝니다(`history.replaceState`, 뒤로 가기 기록을 늘리지 않음). 이 주소로 들어오면 그 곡이 열린 채 시작합니다. 솔로곡 주소면 솔로곡 표시를 켭니다.
- **재생:** PC는 왼쪽 위 떠 있는 창(`.vid.float`), 모바일·눕힌 휴대폰은 패널 안 창(`.vid.in-panel`)에서 YouTube 하이라이트 구간을 재생합니다. 영상 창은 최소 200×200px입니다(YouTube 정책).
- **메뉴:** 솔로곡 표시, 비슷한 곡 10개, 곡 목록 보기, 서비스 소개(5장 스크롤, `#about`), 나날이 인스타그램 링크.
- **테마:** 오른쪽 위 해·달 버튼. 선택은 localStorage `nanari-terrain-theme`에 저장되고, 저장된 값이 없으면 기기 설정(`prefers-color-scheme`)을 따릅니다. 깜빡임을 막으려고 `<head>`에서 먼저 정합니다.

### YouTube 연결

- `https://www.youtube.com/iframe_api`를 처음 재생할 때 불러옵니다. 6초 안에 못 불러오면 일반 embed(`start`·`end` 지정)로 재생하고 진행 막대는 시계로 계산합니다.
- 영상이 삭제·비공개이거나 다른 사이트 재생을 막은 경우(`onError`): "영상을 재생할 수 없습니다" + "YouTube에서 하이라이트 보기 (m:ss부터)" 링크로 바뀝니다(시안 16).
- claude.ai 미리보기(`*.claudeusercontent.com`)는 외부 iframe을 막기 때문에 처음부터 링크만 보여 줍니다. 실제 도메인에서는 해당되지 않습니다.
- 화면 크기가 바뀌어 창 위치가 바뀌면 재생하던 시점부터 다시 붙입니다.

## 상태 화면 (시안 10~16)

`src/index.html` 안의 짧은 스크립트(`app.js`보다 먼저 실행)가 전역 함수 세 개를 만들고, `main.js`가 이를 부릅니다.

| 함수 | 부르는 곳 | 동작 |
|------|-----------|------|
| `__smReady()` | 첫 프레임을 그린 직후 | 불러오는 화면(`#boot`)을 흐리게 닫음 |
| `__smFail('load')` | 20초 안에 준비되지 않음, 또는 준비 전 스크립트 오류 | "지도를 불러오지 못했습니다" + 다시 시도 버튼 |
| `__smFail('webgl')` | WebGL 렌더러 생성 실패 | "이 환경에서는 지도를 표시할 수 없습니다" |
| `__smNotice(text)` | 잘못된 곡 주소로 들어왔을 때 | 위쪽 알림을 5초 보여 주고, 지도 전체 보기로 시작 |

- 불러오는 화면·오류 화면은 테마 색(`--bg`, `--ink`)과 SUIT를 그대로 씁니다.
- `prefers-reduced-motion`이면 불러오는 막대 애니메이션과 페이드를 끕니다.

## 공유 이미지·아이콘

- `og.jpg` 1200×630, `og:url`·`og:image`는 `https://soundmap.nanari.today/` 기준 절대 주소입니다. **도메인이 바뀌면 `src/index.html`의 meta 두 곳을 고쳐 주세요.**
- `icons/`: `favicon.svg`, `favicon-32.png`, `apple-touch-icon.png`(180), `icon-192.png`, `icon-512.png`. `manifest.webmanifest`가 192·512를 씁니다.

## 테마와 색

| | 다크 | 라이트 |
|---|---|---|
| 바탕 | #0b0c11 | #ffffff |
| 글꼴 | SUIT | SUIT |
| 강조 | 흰 버튼 + 검은 글자 | 나날이 청록 #00c2a8 + 글자 #141918 |
| 진한 청록(포커스 테두리·작은 강조 글자) | — | #00806f |
| 무리 색 | `MOOD`의 파스텔(밝은 계열) | `MOOD_L` |

- #00c2a8 위의 흰 글자는 대비 2.3:1이라 청록 버튼 글자는 어두운 색을 씁니다.
- 라이트 모드 보조 글자는 #6b6e76(4.9:1)을 씁니다.

## 반응형 기준

| 배치 | 조건 | 특징 |
|------|------|------|
| 넓은 배치 | 가로 ≥ 900px, 또는 가로 ≥ 640px이면서 세로 < 520px(눕힌 휴대폰) | 곡 패널 오른쪽, 영상 창 왼쪽 위(눕힌 휴대폰은 패널 안) |
| 세로 배치 | 그 밖 | 곡 패널 아래(최대 560px 가운데), 영상은 패널 안 |

JS의 `isWide()`와 CSS 미디어 쿼리가 같은 기준을 씁니다.

## 조절하기 쉬운 값 (`src/main.js` 위쪽)

| 이름 | 뜻 | 현재 값 |
|------|----|---------|
| `ROWS`, `COLS` | 능선 줄 수, 줄마다 점 수 | 120, 320 |
| `H` | 산 최대 높이 | 3.1 |
| `SIG_C`, `SIG_S` | 무리 봉우리 · 곡 하나 봉우리의 퍼짐 | 0.95, 0.2 |
| `XR`, `ZR` | 지형 가로·세로 반폭 | 11.5, 9.5 |
| `LIFT` | 봉우리 위 점 높이 | 0.42 |
| `HOME` | 첫 화면 카메라 위치·시선 | — |

## 접근성

- 지도 캔버스: `role="img"`와 설명. 곡을 고르면 화면 밖 상태 안내(`role="status"`)가 읽히고, 키보드로 고르면 패널 제목으로 포커스 이동.
- 곡 목록 보기: 지도를 보지 않고 무리별로 곡을 고르는 길.
- 메뉴·서비스 소개·곡 목록: Esc로 닫기, 대화상자 안에서만 Tab 이동, 닫으면 원래 버튼으로 포커스 복귀.
- `prefers-reduced-motion`이면 자동 회전·물결·박동·카메라 이동 애니메이션을 끕니다.
- 실제 스크린 리더(VoiceOver·TalkBack) 확인은 하지 않았습니다.

## 디자이너 시안과 달라진 점

- 첫 화면 안내 문구: 결정된 문체(합니다체)에 맞춰 "지형을 끌어 둘러보고, 봉우리 위 빛나는 점을 누르면 곡이 열립니다"로 바꿨습니다.
- 테마 기본값: 시안은 다크 고정이었으나, 결정 사항대로 기기 설정을 따릅니다.
- 글꼴: Pretendard·Pretendard JP(약 8MB)를 빼고 SUIT 하나로 통일했습니다.

## 정리가 필요한 점

- **CSS가 여러 겹입니다.** 다크 기본 규칙 → `:root[data-theme="light"]` 라이트 규칙 → 레이아웃 보정·접근성 보강 → 적용 단계에서 더한 규칙. 실제 구현에서는 테마 변수(토큰) 하나에 컴포넌트 CSS 하나로 정리하는 것을 권합니다.
- **React Three Fiber가 아닙니다.** three.js를 직접 썼습니다. R3F로 옮긴다면 능선(Line + 가림막 Mesh)·점(InstancedMesh)·빛 번짐(Points)·아치(LineSegments)를 컴포넌트로 나누면 됩니다. 서비스 소개는 `04_서비스소개_React_참고`에 React 버전이 있습니다.
- **솔로곡을 숨겨도 지형 높이는 그대로**입니다(점·목록·검색에서만 빠짐).
- **곡 이름표 높이 24px**: WCAG 2.2 최소는 충족하지만 권장 44px보다 작습니다.

## 다음 공개로 미룬 것

- 음원 사이트 링크 (데이터 추후 전달)
- 이전/다음 곡, 지나온 길 표시, 무작위 곡

## 글꼴 라이선스

SUIT: SIL Open Font License 1.1.
