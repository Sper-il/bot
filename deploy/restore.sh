#!/usr/bin/env bash
# =====================================================================
# Khoi phuc PostgreSQL tu file backup
#
#   bash deploy/restore.sh backups/vn30_20261206_030000.sql.gz
# =====================================================================
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

FILE="${1:?Dung: bash deploy/restore.sh <file.sql.gz>}"
[ -f "$FILE" ] || { echo "[restore] khong tim thay file: $FILE"; exit 1; }

echo "[restore] se khoi phuc tu $FILE"
echo "[restore] DU LIEU Hien tai SE BI GHI DE."
read -rp "Nhan 'yes' de xac nhan: " ANS
[ "$ANS" = "yes" ] || { echo "[restore] huy."; exit 1; }

echo "[restore] dung mau..."
gunzip -c "$FILE" | docker compose exec -T db psql -U "${POSTGRES_USER:-vn30}" -d "${POSTGRES_DB:-vn30bot}"

echo "[restore] xong. Kiem tra:"
echo "  docker compose exec db psql -U ${POSTGRES_USER:-vn30} -d ${POSTGRES_DB:-vn30bot} -c 'SELECT COUNT(*) FROM users;'"
