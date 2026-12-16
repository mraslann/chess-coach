#!/usr/bin/env bash
set -euo pipefail
umask 077

COMPOSE_FILE="docker-compose.yml"
ENV_FILE=""
ENV_FILE_EXPLICIT=0
PROJECT_NAME=""
OUTPUT_DIR="./backups"
SERVICE="db"

usage() {
  cat <<'EOF'
Usage: ./scripts/backup-db.sh [options]

Options:
  --compose-file <path>   Docker Compose file (default: docker-compose.yml)
  --env-file <path>       Optional env file passed to docker compose
  --project-name <name>   Optional Docker Compose project name (-p)
  --output-dir <dir>      Directory for .dump and .sha256 output (default: ./backups)
  --service <name>        Postgres service name in Compose (default: db)
  -h, --help              Show this help
EOF
}

require_arg() {
  if [ "$#" -lt 2 ] || [ -z "${2:-}" ]; then
    echo "Error: option $1 requires a value." >&2
    usage >&2
    exit 1
  fi
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --compose-file)
      require_arg "$@"
      COMPOSE_FILE="$2"
      shift 2
      ;;
    --env-file)
      require_arg "$@"
      ENV_FILE="$2"
      ENV_FILE_EXPLICIT=1
      shift 2
      ;;
    --project-name)
      require_arg "$@"
      PROJECT_NAME="$2"
      shift 2
      ;;
    --output-dir)
      require_arg "$@"
      OUTPUT_DIR="$2"
      shift 2
      ;;
    --service)
      require_arg "$@"
      SERVICE="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

COMPOSE_ARGS=(docker compose)
if [ -n "$PROJECT_NAME" ]; then
  COMPOSE_ARGS+=(-p "$PROJECT_NAME")
fi
COMPOSE_ARGS+=(-f "$COMPOSE_FILE")
if [ "$ENV_FILE_EXPLICIT" -eq 1 ]; then
  if [ ! -f "$ENV_FILE" ]; then
    echo "Error: specified env file not found: $ENV_FILE" >&2
    exit 1
  fi
  COMPOSE_ARGS+=(--env-file "$ENV_FILE")
elif [ -f ".env.prod" ] && [ "$COMPOSE_FILE" = "docker-compose.prod.yml" ]; then
  COMPOSE_ARGS+=(--env-file ".env.prod")
elif [ -f ".env" ] && [ "$COMPOSE_FILE" = "docker-compose.yml" ]; then
  COMPOSE_ARGS+=(--env-file ".env")
fi

mkdir -p "$OUTPUT_DIR"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DUMP_PATH="${OUTPUT_DIR%/}/chesscoach_${TIMESTAMP}.dump"
TMP_PATH="${DUMP_PATH}.tmp"
SHA_PATH="${DUMP_PATH}.sha256"

cleanup() {
  if [ -n "${TMP_PATH:-}" ] && [ -f "$TMP_PATH" ]; then
    rm -f "$TMP_PATH"
  fi
}
trap cleanup EXIT

echo "Checking PostgreSQL readiness in service '${SERVICE}'..."
"${COMPOSE_ARGS[@]}" exec -T "$SERVICE" sh -c 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB" >/dev/null'

echo "Creating compressed custom-format backup..."
"${COMPOSE_ARGS[@]}" exec -T "$SERVICE" \
  sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --compress=6 --no-owner --no-acl' \
  > "$TMP_PATH"

if [ ! -s "$TMP_PATH" ]; then
  echo "Error: backup dump is empty." >&2
  exit 1
fi

chmod 600 "$TMP_PATH"
mv "$TMP_PATH" "$DUMP_PATH"
TMP_PATH=""

DUMP_DIR="$(dirname "$DUMP_PATH")"
DUMP_BASE="$(basename "$DUMP_PATH")"
if command -v sha256sum >/dev/null 2>&1; then
  (cd "$DUMP_DIR" && sha256sum "$DUMP_BASE" > "${DUMP_BASE}.sha256")
elif command -v shasum >/dev/null 2>&1; then
  (cd "$DUMP_DIR" && shasum -a 256 "$DUMP_BASE" > "${DUMP_BASE}.sha256")
else
  echo "Error: neither sha256sum nor shasum is installed." >&2
  exit 1
fi
chmod 600 "$SHA_PATH"

FILE_SIZE="$(du -h "$DUMP_PATH" | awk '{print $1}')"
SHA_VALUE="$(awk '{print $1}' "$SHA_PATH")"

echo ""
echo "Backup complete:"
echo "  Dump file : ${DUMP_PATH} (${FILE_SIZE}, mode 0600)"
echo "  Checksum  : ${SHA_PATH} (${SHA_VALUE})"
echo "  Row counts:"

"${COMPOSE_ARGS[@]}" exec -T "$SERVICE" sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -F": " -c "
  SELECT '\''linked_accounts'\'', COUNT(*)::text FROM linked_accounts
  UNION ALL SELECT '\''games'\'', COUNT(*)::text FROM games
  UNION ALL SELECT '\''game_plies'\'', COUNT(*)::text FROM game_plies
  UNION ALL SELECT '\''training_drills'\'', COUNT(*)::text FROM training_drills
  UNION ALL SELECT '\''alembic_version'\'', COALESCE((SELECT version_num FROM alembic_version LIMIT 1), '\''none'\'');
"' | sed 's/^/    /'
