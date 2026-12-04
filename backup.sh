#!/usr/bin/env bash
#
# 백업 — SOUND MAP DB(판 · 공개 기록 · 설정 · 계산 재료 · 하이라이트)를 날짜별로 남긴다.
#
#   쓰기:   cd ~/app/soundmap && ./backup.sh
#   매일:   crontab -e 에  40 4 * * * cd $HOME/app/soundmap && ./backup.sh >> $HOME/backup/soundmap/backup.log 2>&1
#
# 남는 것 (BACKUP_DIR, 기본 ~/backup/soundmap): db_YYYYMMDD-HHMM.dump (pg_restore 로 되살림)
# KEEP_DAYS(기본 30)일보다 오래된 백업은 지운다. 지우는 것은 BACKUP_DIR 안의 db_*.dump 뿐이다.
set -euo pipefail
cd "$(dirname "$0")"

BACKUP_DIR=${BACKUP_DIR:-$HOME/backup/soundmap}
KEEP_DAYS=${KEEP_DAYS:-30}
STAMP=$(date +%Y%m%d-%H%M)
mkdir -p "$BACKUP_DIR"; chmod 700 "$BACKUP_DIR"; umask 077

echo "▶ $(date '+%F %T') 백업 시작 → $BACKUP_DIR"
docker exec nanari-soundmap-db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$BACKUP_DIR/db_$STAMP.dump.part"
mv "$BACKUP_DIR/db_$STAMP.dump.part" "$BACKUP_DIR/db_$STAMP.dump"
echo "  DB    $(du -h "$BACKUP_DIR/db_$STAMP.dump" | cut -f1)"
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'db_*.dump' -mtime +"$KEEP_DAYS" -print -delete | sed 's/^/  지움 /'
echo "✓ 백업 끝"
