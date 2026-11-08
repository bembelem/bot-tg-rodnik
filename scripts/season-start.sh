#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
test -f .env || { echo "Нет .env" >&2; exit 1; }
test -f google-service-account.json || { echo "Нет google-service-account.json" >&2; exit 1; }
docker compose up -d --build
domain="$(sed -n 's/^DOMAIN=//p' .env | head -1)"
if [[ -n "$domain" ]]; then
  for _ in {1..20}; do
    if curl -ksSf --max-time 5 --resolve "${domain}:443:127.0.0.1" "https://${domain}/health" >/dev/null; then
      echo "Родник запущен: https://${domain}/"; exit 0
    fi
    sleep 3
  done
  docker compose ps; exit 1
fi
docker compose ps
