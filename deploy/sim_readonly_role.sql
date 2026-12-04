-- SOUND MAP 이 음악 · 공연 DB(nanari-sim-db, nanari_music)를 읽기만 하는 계정 (ID-09, ID-22)
-- 사용자가 sim 서버 폴더에서 한 번 실행한다 (docs/서버_설치.md 3단계). 여러 번 돌려도 같은 결과.
-- 비밀번호는 이 파일에 넣지 않는다. 실행 뒤 \password soundmap_reader 로 직접 넣는다.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'soundmap_reader') THEN
    CREATE ROLE soundmap_reader LOGIN;
  END IF;
END $$;

ALTER ROLE soundmap_reader SET default_transaction_read_only = on;
ALTER ROLE soundmap_reader CONNECTION LIMIT 5;
GRANT CONNECT ON DATABASE nanari_music TO soundmap_reader;
GRANT USAGE ON SCHEMA public TO soundmap_reader;

-- SOUND MAP 이 읽는 표만 (곡 정보 · 원곡 연결 · 부른 이름 · 회차 · 세트리스트)
GRANT SELECT ON public.song, public.album, public.album_owner, public.artist, public.artist_group, public.credit,
                public.schedule, public.schedule_series, public.setlist_section, public.setlist_entry
  TO soundmap_reader;
GRANT EXECUTE ON FUNCTION public.schedule_spoiler_active(public.schedule) TO soundmap_reader;
