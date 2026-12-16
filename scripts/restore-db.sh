#!/usr/bin/env bash
set -euo pipefail

COMPOSE_FILE="docker-compose.prod.yml"
ENV_FILE=""
ENV_FILE_EXPLICIT=0
PROJECT_NAME=""
SERVICE="db"
FORCE=0
DUMP_PATH=""

usage() {
  cat <<'EOF'
Usage: ./scripts/restore-db.sh <backup.dump> [options]

Options:
  --compose-file <path>   Docker Compose file (default: docker-compose.prod.yml)
  --env-file <path>       Optional env file passed to docker compose
  --project-name <name>   Optional Docker Compose project name (-p)
  --service <name>        Postgres service name in Compose (default: db)
  --force                 Allow overwriting a non-empty target database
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
    --service)
      require_arg "$@"
      SERVICE="$2"
      shift 2
      ;;
    --force)
      FORCE=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    -*)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
    *)
      if [ -z "$DUMP_PATH" ]; then
        DUMP_PATH="$1"
      else
        echo "Unexpected positional argument: $1" >&2
        usage >&2
        exit 1
      fi
      shift
      ;;
  esac
done

if [ -z "$DUMP_PATH" ]; then
  echo "Error: path to backup .dump file is required." >&2
  usage >&2
  exit 1
fi

if [ ! -f "$DUMP_PATH" ] || [ ! -s "$DUMP_PATH" ]; then
  echo "Error: backup file missing or empty: $DUMP_PATH" >&2
  exit 1
fi

# 1. Verify SHA-256 checksum BEFORE stopping containers or modifying target DB
SHA_PATH="${DUMP_PATH}.sha256"
if [ -f "$SHA_PATH" ]; then
  echo "Verifying SHA-256 checksum (${SHA_PATH})..."
  DUMP_DIR="$(dirname "$DUMP_PATH")"
  SHA_BASE="$(basename "$SHA_PATH")"
  if command -v sha256sum >/dev/null 2>&1; then
    (cd "$DUMP_DIR" && sha256sum -c "$SHA_BASE")
  elif command -v shasum >/dev/null 2>&1; then
    (cd "$DUMP_DIR" && shasum -a 256 -c "$SHA_BASE")
  else
    echo "Error: neither sha256sum nor shasum is installed." >&2
    exit 1
  fi
else
  echo "Note: no ${SHA_PATH} checksum file found; skipping checksum verification."
fi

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

echo "Checking PostgreSQL readiness in service '${SERVICE}'..."
"${COMPOSE_ARGS[@]}" exec -T "$SERVICE" sh -c 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB" >/dev/null'

# 2. Non-empty target database safety guard (2 queries so brand-new empty DB never fails at parse time)
HAS_GAMES_TABLE="$("${COMPOSE_ARGS[@]}" exec -T "$SERVICE" sh -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "SELECT to_regclass('\''public.games'\'') IS NOT NULL;"' \
  | tr -d '[:space:]')"

EXISTING_GAMES="0"
if [ "$HAS_GAMES_TABLE" = "t" ]; then
  EXISTING_GAMES="$("${COMPOSE_ARGS[@]}" exec -T "$SERVICE" sh -c \
    'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "SELECT COUNT(*)::text FROM games;"' \
    | tr -d '[:space:]')"
fi

if [ "${EXISTING_GAMES:-0}" -gt 0 ] && [ "$FORCE" -ne 1 ]; then
  echo "Refusing to overwrite non-empty target database (${EXISTING_GAMES} games present)." >&2
  echo "Re-run with --force if you intentionally want to replace all target data." >&2
  exit 2
fi

# 3. Stop worker and backend cleanly to avoid table lock conflicts
echo "Stopping worker and backend services..."
"${COMPOSE_ARGS[@]}" stop worker backend

# 4. Unconditionally terminate any lingering non-self sessions on target DB
echo "Terminating lingering database sessions..."
"${COMPOSE_ARGS[@]}" exec -T "$SERVICE" sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -c "
  SELECT pg_terminate_backend(pid)
  FROM pg_stat_activity
  WHERE datname = current_database() AND pid <> pg_backend_pid();
" >/dev/null'

# 5. Atomic restore inside single transaction
echo "Restoring ${DUMP_PATH} into PostgreSQL..."
if ! "${COMPOSE_ARGS[@]}" exec -T "$SERVICE" \
  sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner --no-acl --single-transaction --exit-on-error' \
  < "$DUMP_PATH"; then
  echo "Error: pg_restore failed and rolled back cleanly. backend and worker remain stopped." >&2
  exit 1
fi

# 6. Apply any newer Alembic migrations cleanly before restarting services
echo "Running alembic upgrade head..."
"${COMPOSE_ARGS[@]}" run --rm --no-deps backend alembic upgrade head

# 7. Restart backend and worker and wait for backend healthcheck
echo "Restarting backend and worker..."
"${COMPOSE_ARGS[@]}" up -d backend worker

echo "Waiting for backend to become healthy..."
for i in $(seq 1 30); do
  if "${COMPOSE_ARGS[@]}" exec -T backend \
    python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" \
    >/dev/null 2>&1; then
    break
  fi
  if [ "$i" -eq 30 ]; then
    echo "Warning: backend did not report healthy within 60s; check logs." >&2
    exit 1
  fi
  sleep 2
done

echo ""
echo "Restore complete. Verified post-restore row counts:"
"${COMPOSE_ARGS[@]}" exec -T "$SERVICE" sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -F": " -c "
  SELECT '\''linked_accounts'\'', COUNT(*)::text FROM linked_accounts
  UNION ALL SELECT '\''games'\'', COUNT(*)::text FROM games
  UNION ALL SELECT '\''game_plies'\'', COUNT(*)::text FROM game_plies
  UNION ALL SELECT '\''training_drills'\'', COUNT(*)::text FROM training_drills
  UNION ALL SELECT '\''alembic_version'\'', COALESCE((SELECT version_num FROM alembic_version LIMIT 1), '\''none'\'');
"' | sed 's/^/    /'
