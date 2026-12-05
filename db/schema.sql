-- NANARI SOUND MAP 서버 DB (soundmap-db 컨테이너 첫 실행 때 한 번 들어감)
-- 곡 정보는 sim DB에서 읽기만 하고(ID-09), 여기에는 SOUND MAP 자체 데이터만 둔다.

CREATE SCHEMA IF NOT EXISTS sm;

-- 관리자 계정 (nanari-sim 과 같은 방식, 계정은 따로: ID-03)
CREATE TABLE IF NOT EXISTS sm.users (
  id          serial PRIMARY KEY,
  username    text UNIQUE NOT NULL,
  pw_hash     text NOT NULL,                     -- scrypt
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sm.sessions (
  token_hash  text PRIMARY KEY,
  user_id     integer NOT NULL REFERENCES sm.users(id) ON DELETE CASCADE,
  expires_at  timestamptz NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now()
);

-- Claude 토큰: 판 올리기 · 조회까지만. 공개(배포) · 되돌리기는 사람 로그인으로만.
CREATE TABLE IF NOT EXISTS sm.api_tokens (
  id          serial PRIMARY KEY,
  token_hash  text UNIQUE NOT NULL,
  user_id     integer NOT NULL REFERENCES sm.users(id) ON DELETE CASCADE,
  scope       text NOT NULL DEFAULT 'claude',
  label       text,
  expires_at  timestamptz NOT NULL,
  revoked_at  timestamptz,
  last_used_at timestamptz,
  created_at  timestamptz NOT NULL DEFAULT now()
);

-- 판(공개본 한 벌). 지우지 않고 모두 보관(ID-11). 내용은 바꾸지 않는다(새 판으로 올림).
CREATE TABLE IF NOT EXISTS sm.snapshots (
  id          serial PRIMARY KEY,
  label       text NOT NULL,
  note        text NOT NULL DEFAULT '',
  schema      text NOT NULL,                     -- soundmap.snapshot/1
  data        jsonb NOT NULL,
  sha256      text NOT NULL,                     -- 같은 내용을 두 번 올리면 알려 줌
  song_count  integer NOT NULL,
  created_by  text NOT NULL,                     -- user:<아이디> / claude
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS snapshots_sha ON sm.snapshots (sha256);

-- 공개 기록. 가장 마지막 줄의 판이 지금 공개 중인 판. 되돌리기도 한 줄 더 쌓는 것.
CREATE TABLE IF NOT EXISTS sm.publish_log (
  id          serial PRIMARY KEY,
  snapshot_id integer NOT NULL REFERENCES sm.snapshots(id),
  action      text NOT NULL CHECK (action IN ('publish', 'rollback')),
  note        text NOT NULL DEFAULT '',
  by_user     text NOT NULL,
  at          timestamptz NOT NULL DEFAULT now()
);

-- ── I4: 지도 계산 재료 · 설정 · 계산 기록 ─────────────────────────
-- 곡을 더하거나 빼면 표준점수가 다시 매겨지므로 거리표가 아니라 곡별 원재료를 둔다.
-- 이 파일은 몇 번 실행해도 같다(IF NOT EXISTS). 이미 있는 DB에는 tools/manage.py migrate 로 넣는다.

-- 지도에 올릴 곡 목록. 곡 정보(제목 · 앨범 등)는 sim DB에서 읽고(ID-09), 여기는 넣고 빼기와 계산 순서만.
-- 계산 순서가 바뀌면 무리 · 좌표가 아주 조금 달라질 수 있어 순서 번호(seq)를 둔다.
-- 6차 설정의 순서를 그대로 옮기고, 새 곡은 뒤에 붙인다.
CREATE TABLE IF NOT EXISTS sm.map_songs (
  song_id     integer PRIMARY KEY,
  kind        text NOT NULL CHECK (kind IN ('group', 'solo')),
  seq         integer NOT NULL UNIQUE,
  included    boolean NOT NULL DEFAULT true,     -- false: 지도에서 뺀 곡(OST · 방송 등), 이유는 note
  note        text NOT NULL DEFAULT '',
  updated_by  text NOT NULL,
  updated_at  timestamptz NOT NULL DEFAULT now()
);

-- 곡별 소리 벡터 (블록 6개 + 음량 등 정보). 맥에서 분석한 숫자만(ID-12). 음원은 서버에 없음.
CREATE TABLE IF NOT EXISTS sm.song_sound (
  song_id     integer PRIMARY KEY,
  blocks      jsonb NOT NULL,                    -- {"clap":[512], "librosa":[65], "mood":[56], "instrument":[40], "essentia":[7], "effnet":[1280]}
  info        jsonb NOT NULL,                    -- {"lufs":..., "bpm_essentia":..., ...}
  analyzer    text NOT NULL,                     -- 분석 도구 판 (예: poc-cache-2026-11)
  uploaded_by text NOT NULL,
  uploaded_at timestamptz NOT NULL DEFAULT now()
);

-- 곡별 가사 채점 결과(가사 분류 체계 v2)와 채점한 가사 줄. 줄은 영어 비율 · 반복 · 줄 길이 계산에 씀.
CREATE TABLE IF NOT EXISTS sm.song_lyrics (
  song_id     integer PRIMARY KEY,
  parsed      jsonb NOT NULL,
  lines       jsonb NOT NULL,
  taxonomy    text NOT NULL,                     -- sm.taxonomies.version
  model       text NOT NULL DEFAULT '',
  uploaded_by text NOT NULL,
  uploaded_at timestamptz NOT NULL DEFAULT now()
);

-- 새 가사 분석(2026-12-05, 분석가 PoC poc_keyword): 분류표 대신 LLM이 뽑은 키워드 · 상황 · 흐름 · 밝기.
-- 거리는 계산할 때 만든다(곡 묶음이 바뀌면 표준점수가 달라지므로). 벡터는 float32 리틀엔디언, 길이 1로 맞춘 값.
CREATE TABLE IF NOT EXISTS sm.song_lyrics_v2 (
  song_id       integer PRIMARY KEY,
  kw_emotion    bytea NOT NULL,                  -- 감정 키워드 벡터를 비중(max 0.05)으로 더해 길이 1로
  kw_value      bytea NOT NULL,                  -- 가치관
  kw_expression bytea NOT NULL,                  -- 표현
  situation     bytea NOT NULL,                  -- 처지 한 구
  arc_start     bytea NOT NULL,                  -- 출발점
  arc_end       bytea NOT NULL,                  -- 도착점
  arc_shape     bytea NOT NULL,                  -- 변화 모양
  dim           integer NOT NULL,
  addressee     jsonb NOT NULL,                  -- 말 거는 대상 갈래 → 확신도(갈래별 최댓값)
  stage         text NOT NULL,                   -- 이야기 단계
  bright        jsonb NOT NULL,                  -- {overall, start, end, intensity}
  parsed        jsonb NOT NULL,                  -- 뽑은 결과 원본(키워드 · 상황 · 밝기). 기록 · 나중 표시용
  model         text NOT NULL,                   -- 뽑은 모델
  embed_model   text NOT NULL,                   -- 임베딩 모델
  uploaded_by   text NOT NULL,
  uploaded_at   timestamptz NOT NULL DEFAULT now()
);

-- 곡 패널 태그(2026-12-05, 분석가 PoC poc_keyword/tags.py): 곡마다 LLM이 만든 짧은 말 2~3개.
-- 화면(공개 판 songs[].tags)에는 긴 버전을 순서 그대로 쓴다. 짧은 버전은 저장만. 지도 계산에는 쓰지 않는다.
-- 새 태그가 없는 곡은 공개 판에서 태그를 비운다(옛 분류표 태그 engine.lyric_tags 는 쓰지 않음).
-- 가사 해설(2026-12-05, 분석가 PoC out_comment_final): 곡마다 한 문단(100자 안팎). 공개 판 songs[].lyric_desc.
-- 태그와 따로 다시 올릴 수 있게 표를 나눔. 없는 곡은 공개 판에서 뺀다(곡 패널은 태그를 누를 수 없게 됨).
CREATE TABLE IF NOT EXISTS sm.song_descs (
  song_id       integer PRIMARY KEY,
  lyric_desc    text NOT NULL CHECK (length(lyric_desc) BETWEEN 1 AND 300),
  model         text NOT NULL,
  uploaded_by   text NOT NULL,
  uploaded_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sm.song_tags (
  song_id       integer PRIMARY KEY,
  tags_full     jsonb NOT NULL,                  -- ["감정", "상황 · 주제", "소재 · 장면"] 화면용
  reason_full   text NOT NULL DEFAULT '',
  tags_short    jsonb NOT NULL,                  -- 짧은 버전(저장만)
  reason_short  text NOT NULL DEFAULT '',
  model         text NOT NULL,
  uploaded_by   text NOT NULL,
  uploaded_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sm.taxonomies (
  version     text PRIMARY KEY,                  -- v2
  domains     jsonb NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now()
);

-- 공연 구역(함께 불린 곡). 당분간 단독 콘서트 세트리스트 엑셀에서 옮긴 값, 뒤에 sim DB 세트리스트로 바꿈.
CREATE TABLE IF NOT EXISTS sm.setlist_sections (
  id          serial PRIMARY KEY,
  show_no     integer NOT NULL,
  section_no  integer NOT NULL,
  song_ids    integer[] NOT NULL,
  source      text NOT NULL,
  imported_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (source, show_no, section_no)
);

-- 팬 묶음(시리즈 · 연작 등). 지우지 않고 active 로 끔.
CREATE TABLE IF NOT EXISTS sm.fan_groups (
  id          serial PRIMARY KEY,
  name        text NOT NULL,
  song_ids    integer[] NOT NULL,
  active      boolean NOT NULL DEFAULT true,
  updated_by  text NOT NULL,
  updated_at  timestamptz NOT NULL DEFAULT now()
);

-- 이름 붙인 설정. 고치면 새 줄(번호)로 저장하고 옛 설정은 그대로 둔다.
-- data: mix, w{블록:비중}, k, cb, setw, setT, fgw, pinw, apw, pins[[a,b]], apart[[a,b]]
CREATE TABLE IF NOT EXISTS sm.settings (
  id          serial PRIMARY KEY,
  name        text NOT NULL,
  data        jsonb NOT NULL,
  note        text NOT NULL DEFAULT '',
  created_by  text NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now()
);

-- 가깝게 묶기 · 멀리 떼기 목록 (2026-12-05). 설정과 따로 저장해 두고 불러와 씀. 고치지 않고 새 번호로 쌓음.
CREATE TABLE IF NOT EXISTS sm.pair_sets (
  id          serial PRIMARY KEY,
  name        text NOT NULL,
  pins        jsonb NOT NULL DEFAULT '[]',          -- [[곡 id, 곡 id], ...]
  apart       jsonb NOT NULL DEFAULT '[]',
  note        text NOT NULL DEFAULT '',
  created_by  text NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now()
);

-- 하이라이트(ID-10). 처음 값 = 고르기 페이지 확정본 186곡. 고친 기록은 highlight_log.
CREATE TABLE IF NOT EXISTS sm.highlights (
  song_id     integer PRIMARY KEY,
  type        text NOT NULL CHECK (type IN ('mv', 'audio')),
  source      text NOT NULL,                     -- day6_live_clip · youtube_topic_audio 등
  video       text NOT NULL,                     -- 유튜브 영상 id
  start_s     integer NOT NULL CHECK (start_s >= 0),
  end_s       integer CHECK (end_s IS NULL OR end_s > start_s),   -- null: 시작 + 30초(BD-71)
  updated_by  text NOT NULL,
  updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS sm.highlight_log (
  id          serial PRIMARY KEY,
  song_id     integer NOT NULL,
  before      jsonb,
  after       jsonb NOT NULL,
  by_user     text NOT NULL,
  at          timestamptz NOT NULL DEFAULT now()
);

-- 계산 기록: 어느 설정으로, 어느 판에 맞춰(ID-18), 결과 시안 판 번호
CREATE TABLE IF NOT EXISTS sm.compute_runs (
  id          serial PRIMARY KEY,
  setting_id  integer NOT NULL REFERENCES sm.settings(id),
  align_to    integer REFERENCES sm.snapshots(id),
  status      text NOT NULL CHECK (status IN ('running', 'done', 'failed')),
  snapshot_id integer REFERENCES sm.snapshots(id),
  song_count  integer,
  summary     jsonb,                             -- 지금 공개본과 차이 요약
  error       text,
  by_user     text NOT NULL,
  started_at  timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);

-- I4 5단계 (ID-23): 셀 공연 목록과 세트리스트 출처
-- 셀 공연(회차)은 관리자가 고르고, 세트리스트 내용은 음악 DB(sim)에서 읽어 sm.setlist_sections 에 source 'sim' 으로 넣는다.
-- source 'sim' 의 show_no 는 음악 DB의 schedule_id.
CREATE TABLE IF NOT EXISTS sm.map_shows (
  schedule_id integer PRIMARY KEY,
  note        text NOT NULL DEFAULT '',
  added_by    text NOT NULL,
  added_at    timestamptz NOT NULL DEFAULT now()
);

-- 회차 안에서 계산에 넣지 않을 세트리스트 항목(음악 DB setlist_entry.entry_id). 새로 생긴 항목은 기본으로 들어간다.
ALTER TABLE sm.map_shows ADD COLUMN IF NOT EXISTS skip_entries bigint[] NOT NULL DEFAULT '{}';

-- 작은 설정값(지금 쓰는 세트리스트 출처 등)
CREATE TABLE IF NOT EXISTS sm.app_state (
  key        text PRIMARY KEY,
  value      jsonb NOT NULL,
  updated_by text NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- 이용 기록 (2026-12-04): 이용자 화면의 곡 고르기 · 재생 · 다른 앱에서 듣기 등. 통계용.
-- 개인을 알아볼 수 있는 값(IP · 브라우저 정보 · 쿠키)은 두지 않는다. sid 는 브라우저 탭마다 새로 만드는 임의 값.
CREATE TABLE IF NOT EXISTS sm.events (
  id          bigserial PRIMARY KEY,
  at          timestamptz NOT NULL DEFAULT now(),
  sid         text NOT NULL,                     -- 탭 하나(방문 한 번)
  kind        text NOT NULL,                     -- visit / select / play / listen_open / listen
  song_id     integer,                           -- 음악 DB song_id
  via         text,                              -- select: map / label / near / search / list / mood / url / chain
  svc         text,                              -- listen: melon / genie / bugs / flo / ytmusic / spotify / apple
  dev         text,                              -- m(휴대폰 화면) / d(넓은 화면)
  snapshot_id integer                            -- 그때 공개 중이던 판
);
CREATE INDEX IF NOT EXISTS events_at ON sm.events (at);
