set -euo pipefail
cd "$(dirname "$0")"

COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.prod.yml)

echo "== 1/2 migrate =="
"${COMPOSE[@]}" run --rm backend alembic upgrade head

echo "== 2/2 up =="
"${COMPOSE[@]}" up -d
echo "deploy done: http://localhost:8080  (Grafana: http://localhost:3001)"
