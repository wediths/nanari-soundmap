# 파이썬 판은 맥 계산 환경(3.11)과 같게: 지도 계산 결과를 똑같이 맞추기 위해
FROM python:3.11-slim
WORKDIR /app
COPY server/requirements.txt server/requirements.txt
RUN pip install --no-cache-dir -r server/requirements.txt
COPY server server
COPY tools tools
COPY db/schema.sql db/schema.sql
COPY db/map_shows_initial.json db/map_shows_initial.json
ENV PYTHONUNBUFFERED=1 NUMBA_CACHE_DIR=/tmp/numba
EXPOSE 8000
CMD ["uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
