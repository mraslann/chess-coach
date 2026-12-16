#!/bin/sh
set -eu

# Passthrough any explicit command (e.g. worker, alembic, python -m app.auth_cli)
if [ "$#" -gt 0 ]; then
  exec "$@"
fi

alembic upgrade head
# Intentionally omit --proxy-headers so backend/app/auth/ parses forwarded headers
# as the single source of truth against the real TCP peer IP via AUTH_TRUSTED_PROXIES.
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
