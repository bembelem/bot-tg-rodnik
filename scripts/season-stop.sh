#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
"$PWD/scripts/backup.sh"
docker compose stop bot caddy
echo "Проект остановлен. data/ и backups/ сохранены."
