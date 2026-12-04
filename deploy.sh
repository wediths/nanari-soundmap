#!/usr/bin/env bash
#
# 배포 — 서버에서 이미지를 다시 만들고 올린 뒤, 실제로 응답하는지 확인한다.
#
#   쓰기:  cd ~/app/soundmap && git pull && ./deploy.sh
#
# git pull 을 이 안에 두지 않는다 (pull 로 이 파일이 바뀌면 돌고 있던 bash 가 옛 내용과 새 내용을 섞어 읽는다).
# DB 컨테이너는 다시 만들지 않는다 — 바뀌는 것은 soundmap-api 뿐이다. 데이터는 볼륨에 남는다.
# 새 표가 생긴 판이면 끝에 migrate 가 새 표만 더한다(이미 있는 표 · 값은 그대로).
set -euo pipefail
cd "$(dirname "$0")"

command -v docker >/dev/null || { echo "✗ docker 가 없습니다. 이 스크립트는 서버에서 돕니다(docs/서버_설치.md)." >&2; exit 1; }
[ -f .env ] || { echo "✗ .env 가 없습니다. .env.example 을 복사해 값을 채우세요." >&2; exit 1; }

echo "▶ 이미지 만들기 · soundmap-api 다시 올리기 (처음에는 5분 남짓)"
docker compose up -d --build soundmap-api

echo "▶ 확인"
for i in $(seq 1 30); do
  if docker exec nanari-soundmap-api python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3).status == 200 else 1)" 2>/dev/null; then
    docker exec nanari-soundmap-api python tools/manage.py migrate >/dev/null
    echo "✓ 배포 끝 — soundmap-api 가 응답합니다."
    docker exec nanari-soundmap-api python -c "
from server import simdb
if not simdb.configured():
    print('  음악 DB 연결: 설정 없음 (.env 의 SIM_POSTGRES_*). 곡 정보는 공개 중인 판에서 이어 받습니다.')
else:
    try:
        with simdb.connect() as c: n = c.execute('SELECT count(*) AS n FROM song').fetchone()['n']
        print(f'  음악 DB 연결: 됨 (곡 {n}개, 읽기 전용)')
    except Exception as e:
        print('  음악 DB 연결 실패:', str(e).strip().splitlines()[-1])
"
    exit 0
  fi
  sleep 2
done
echo "✗ soundmap-api 가 60초 안에 응답하지 않습니다." >&2
docker exec nanari-soundmap-api python -c "
import os, psycopg
try:
    psycopg.connect(host=os.environ.get('POSTGRES_HOST','soundmap-db'), dbname=os.environ.get('POSTGRES_DB'), user=os.environ.get('POSTGRES_USER'), password=os.environ.get('POSTGRES_PASSWORD'), connect_timeout=5).close()
    print('  DB 연결은 됩니다. 기록을 보세요: docker logs --tail 50 nanari-soundmap-api')
except Exception as e:
    print('  DB 연결 실패:', str(e).strip().splitlines()[-1])
" >&2 || echo "  기록 보기: docker logs --tail 50 nanari-soundmap-api" >&2
echo "  해결 방법: docs/서버_설치.md 의 '막혔을 때'" >&2
exit 1
