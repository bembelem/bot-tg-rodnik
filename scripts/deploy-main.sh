#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
git fetch origin main
git reset --hard origin/main
docker compose up -d --build
docker image prune -f
echo "Развернут origin/main."
