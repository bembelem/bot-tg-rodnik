#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
archive="${1:-}"
test -n "$archive" && test -f "$archive" || { echo "Использование: $0 backups/rodnik-YYYYMMDD-HHMMSS.tar.gz" >&2; exit 1; }
docker compose stop bot caddy || true
mv data "data.before-restore-$(date +%Y%m%d-%H%M%S)" 2>/dev/null || true
tar -xzf "$archive"
docker compose up -d --build
echo "Данные восстановлены."
