#!/usr/bin/env bash
# Exercise the built application and its real API using one private local server.
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
scratch="$(mktemp -d)"
server_pid=''
cleanup() {
  if [[ -n "$server_pid" ]]; then
    kill "$server_pid" 2>/dev/null || true
    wait "$server_pid" 2>/dev/null || true
  fi
  rm -rf "$scratch"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
export DR_DATABASE_URL="sqlite:///$scratch/e2e.db" DR_STORAGE_DIR="$scratch/images"
export E2E_ENV_FILE="$scratch/users.env" DR_SECURE_COOKIES=false
cd "$ROOT/frontend"
npm run build -- --outDir "$scratch/dist"
export DR_FRONTEND_DIR="$scratch/dist" E2E_DIST="$scratch/dist"
cd "$ROOT/backend"
export PYTHONPATH=.
.venv/bin/alembic upgrade head >/dev/null
.venv/bin/python ../frontend/e2e/seed_users.py
.venv/bin/python - "$scratch/origin" >"$scratch/backend.log" 2>&1 <<'PY' &
import os
from pathlib import Path
import socket
import sys
import uvicorn

with socket.socket() as listener:
    listener.bind(('127.0.0.1', 0))
    origin = f'http://127.0.0.1:{listener.getsockname()[1]}'
    os.environ['DR_ORIGIN'] = origin
    Path(sys.argv[1]).write_text(origin)
    config = uvicorn.Config('app.main:create_app', factory=True)
    uvicorn.Server(config).run(sockets=[listener])
PY
server_pid=$!
ready=false
for _ in $(seq 60); do
  if ! kill -0 "$server_pid" 2>/dev/null; then break; fi
  if [[ -s "$scratch/origin" ]] && curl -fsS --max-time 1 "$(cat "$scratch/origin")/api/health" >/dev/null 2>&1; then ready=true; break; fi
  sleep 1
done
if [[ "$ready" != true ]]; then cat "$scratch/backend.log" >&2; exit 1; fi
E2E_BASE_URL="$(cat "$scratch/origin")"
export E2E_BASE_URL
cd "$ROOT/frontend"
npx --no-install playwright test "$@"
