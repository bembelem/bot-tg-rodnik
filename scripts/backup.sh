#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
mkdir -p backups
umask 077
stamp="$(date +%Y%m%d-%H%M%S)"
archive="backups/rodnik-${stamp}.tar.gz"
test -f data/db.sqlite3 || { echo "База не найдена: data/db.sqlite3" >&2; exit 1; }
tar -czf "$archive" data
echo "Создана резервная копия: $archive"
