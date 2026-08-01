#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

COMPOSE=(docker compose -f docker-compose.prod.yml)

die() { echo "[ERROR] $*" >&2; exit 1; }
command -v docker >/dev/null 2>&1 || die "Docker is not installed. Install Docker Engine and Compose v2 first."
docker compose version >/dev/null 2>&1 || die "Docker Compose v2 is unavailable."

if [[ ! -f .env ]]; then
  [[ -f .env.example ]] || die ".env.example was not found."
  cp .env.example .env
  chmod 600 .env
  echo "[INFO] Created .env from .env.example."
fi

set_env_if_placeholder() {
  local key="$1"
  local value="$2"
  local current
  current="$(grep -E "^${key}=" .env | head -n1 | cut -d= -f2- || true)"
  if [[ -z "$current" || "$current" == replace-* || "$current" == change-* ]]; then
    if grep -qE "^${key}=" .env; then
      sed -i "s|^${key}=.*|${key}=${value}|" .env
    else
      printf '\n%s=%s\n' "$key" "$value" >> .env
    fi
  fi
}

if command -v openssl >/dev/null 2>&1; then
  set_env_if_placeholder POSTGRES_PASSWORD "$(openssl rand -hex 24)"
  set_env_if_placeholder ADMIN_TOKEN "$(openssl rand -hex 32)"
  set_env_if_placeholder IP_HASH_SECRET "$(openssl rand -hex 32)"
  set_env_if_placeholder PRIZE_ENCRYPTION_KEY "$(openssl rand -base64 32 | tr -d '\n')"
else
  echo "[WARN] openssl is unavailable; replace placeholder secrets in .env manually."
fi
chmod 600 .env

ACTION="${1:-up}"
case "$ACTION" in
  up|start)
    "${COMPOSE[@]}" up -d --build
    "${COMPOSE[@]}" ps
    echo "[OK] LuckyOps is running behind Caddy at https://lucky.yaoheqi.xyz"
    ;;
  stop) "${COMPOSE[@]}" stop ;;
  down) "${COMPOSE[@]}" down ;;
  restart)
    "${COMPOSE[@]}" down
    "${COMPOSE[@]}" up -d --build
    ;;
  status) "${COMPOSE[@]}" ps ;;
  logs) "${COMPOSE[@]}" logs -f --tail=200 ;;
  *)
    echo "Usage: $(basename "$0") [up|start|stop|down|restart|status|logs]"
    exit 2
    ;;
esac
