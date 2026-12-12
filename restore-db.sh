#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_FILE="${SCRIPT_DIR}/db-backup/clothshop-demo.sql.gz"

SITE_NAME="clothshop.localhost"
DB_ROOT_PASSWORD="admin"

if [ -f "${SCRIPT_DIR}/.env" ]; then
  # shellcheck disable=SC1091
  set -a
  source "${SCRIPT_DIR}/.env"
  set +a
  SITE_NAME="${SITE_NAME:-clothshop.localhost}"
  DB_ROOT_PASSWORD="${DB_ROOT_PASSWORD:-admin}"
fi

if [ ! -f "${BACKUP_FILE}" ]; then
  echo "Không tìm thấy file backup: ${BACKUP_FILE}" >&2
  exit 1
fi

echo ">>> [1/5] Đảm bảo Docker stack đang chạy..."
docker compose up -d

echo ">>> [2/5] Copy file backup vào container backend..."
docker compose cp "${BACKUP_FILE}" backend:/tmp/clothshop-demo.sql.gz

echo ">>> [3/5] Restore database cho site ${SITE_NAME}..."
docker compose exec -T backend bench --site "${SITE_NAME}" restore /tmp/clothshop-demo.sql.gz --db-root-password "${DB_ROOT_PASSWORD}" --force

echo ">>> [4/5] Chạy migrate & xóa cache..."
docker compose exec -T backend bench --site "${SITE_NAME}" migrate
docker compose exec -T backend bench --site "${SITE_NAME}" clear-cache
docker compose exec -T backend bench --site "${SITE_NAME}" clear-website-cache
docker compose exec -T backend rm -f /tmp/clothshop-demo.sql.gz

echo ">>> [5/5] Khởi động lại backend & workers..."
docker compose restart backend queue-short queue-long scheduler

echo ""
echo ">>> Hoàn tất! Mở trình duyệt tại: http://localhost:8080"
