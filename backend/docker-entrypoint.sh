#!/bin/sh
set -e

if [ "${DB_ENGINE:-postgres}" != "sqlite" ] && [ "${WAIT_FOR_DB:-true}" = "true" ]; then
python - <<'PY'
import os, socket, sys, time
host, port = os.environ.get("DB_HOST", "localhost"), int(os.environ.get("DB_PORT", "5432"))
for i in range(60):
    try:
        socket.create_connection((host, port), timeout=2).close()
        sys.exit(0)
    except OSError:
        time.sleep(1)
print(f"database {host}:{port} not reachable after 60s", file=sys.stderr)
sys.exit(1)
PY
fi

if [ "${RUN_MIGRATIONS:-false}" = "true" ]; then
  python manage.py migrate --noinput
fi

exec "$@"
