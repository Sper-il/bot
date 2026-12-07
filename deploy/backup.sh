#!/usr/bin/env bash
# =====================================================================
# Sao luu PostgreSQL cua bot VN30F1M Supertrend
#
#   bash deploy/backup.sh            # tu sao luu + xoa ban cu
#   bash deploy/backup.sh --keep 30  # giu 30 ban sao
# =====================================================================
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

KEEP="${1:-14}"
[[ "${1:-}" == "--keep" ]] && KEEP="${2:-14}"

BACKUP_DIR="./backups"
mkdir -p "$BACKUP_DIR"

STAMP="$(date +%Y%m%d_%H%M%S)"
OUT="${BACKUP_DIR}/vn30_${STAMP}.sql.gz"

echo "[backup] tao $OUT ..."
docker compose exec -T db pg_dump -U "${POSTGRES_USER:-vn30}" -d "${POSTGRES_DB:-vn30bot}" \
  | gzip > "$OUT"

SIZE="$(du -h "$OUT" | cut -f1)"
echo "[backup] xong: $OUT ($SIZE)"

# Xoa ban sao cu (chi giu KEEP ban moi nhat)
COUNT="$(ls -1t "${BACKUP_DIR}"/vn30_*.sql.gz 2>/dev/null | wc -l)"
if [ "$COUNT" -gt "$KEEP" ]; then
    echo "[backup] xoa $((COUNT - KEEP)) ban sao cu..."
    ls -1t "${BACKUP_DIR}"/vn30_*.sql.gz | tail -n +$((KEEP + 1)) | xargs -r rm --
fi

echo "[backup] hien co $(ls -1t "${BACKUP_DIR}"/vn30_*.sql.gz 2>/dev/null | wc -l) ban sao"
