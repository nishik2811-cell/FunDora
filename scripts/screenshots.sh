#!/usr/bin/env bash
# Regenerate docs/screenshots/*.png from an isolated FunDora instance (throwaway DB + images; ports 8000/5173 must be free).
# Usage: scripts/screenshots.sh [right-eye.jpg left-eye.jpg]   (use openly licensed images, e.g. DeepDRiD, CC BY-SA 4.0)
set -euo pipefail
set -m
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
export DR_DATABASE_URL="sqlite:///$TMP/s.db" DR_STORAGE_DIR="$TMP/images" DR_ORIGIN="http://localhost:5173"
export E2E_ENV_FILE="$TMP/users.env" PYTHONPATH=.
pids=()
cleanup() { for p in "${pids[@]}"; do kill -- "-$p" 2>/dev/null || true; done; wait 2>/dev/null || true; rm -rf "$TMP"; }
trap cleanup EXIT INT TERM
cd "$ROOT/backend"
.venv/bin/alembic upgrade head >/dev/null
.venv/bin/python ../frontend/e2e/seed_users.py
.venv/bin/uvicorn app.main:create_app --factory --port 8000 >"$TMP/backend.log" 2>&1 & pids+=($!)
cd "$ROOT/frontend"
npx vite --port 5173 --strictPort >"$TMP/frontend.log" 2>&1 & pids+=($!)
for _ in $(seq 60); do curl -sf http://localhost:5173/api/health >/dev/null && break; sleep 1; done
node "$ROOT/scripts/capture_screenshots.mjs" "$E2E_ENV_FILE" "${1:-}" "${2:-}"
