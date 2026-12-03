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
