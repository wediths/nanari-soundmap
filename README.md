# NANARI SOUND MAP

DAY6 곡을 소리 · 가사 · 공연 기록으로 묶은 3D 지도. 결정 기록은 구현 작업 문서(ID-01~)에 있다.

| 폴더 | 내용 |
|---|---|
| `pipeline/` | 공개본(snapshot) 만들기. 지금은 맥에서 6차 설정 결과로 만든다 (`build_snapshot_v1.py`) |
| `server/` | API · 관리자 (FastAPI). `soundmap-api.nanari.today` |
| `db/` | 서버 DB 표 (`sm` 스키마) |
| (화면) | 이용자 화면은 UI/UX 개발자님 담당(ID-15). 저장소 위치는 개발자님과 정함 |
| `admin/` | 관리자 화면 (I4) |
| `docs/` | 공개본 형식 등 |

## 맥에서 서버 시험

```bash
cp .env.example .env   # POSTGRES_PASSWORD 채우기
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build
docker compose exec soundmap-api python tools/manage.py adduser <아이디>
curl http://127.0.0.1:8791/api/health
```

판 올리기 → 공개 → 되돌리기는 `server/app.py` 맨 위 설명 참고. 공개 · 되돌리기는 브라우저 로그인으로만 된다.
