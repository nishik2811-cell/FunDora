#!/usr/bin/env bash
# Public demo from this laptop: production frontend + backend behind a Cloudflare quick tunnel (HTTPS, no account,
# no open ports). Ctrl+C stops everything. The URL is random and changes every run.
#
# Prereqs: ml/models/CURRENT (a trained model), backend/.venv, frontend/node_modules, cloudflared on PATH.
# Optional: Ollama running with the Copilot model (`ollama pull qwen3:8b`).
#
# Anyone with the URL reaches the sign-in page. Use only test accounts and demo images, never real patient data.
set -euo pipefail
set -m  # each background job gets its own process group, so cleanup also stops children (npx -> node)
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOG="$ROOT/scripts/.demo-logs"; mkdir -p "$LOG"

command -v cloudflared >/dev/null || { echo "cloudflared is not installed (see README: Public demo)." >&2; exit 1; }
[ -f "$ROOT/ml/models/CURRENT" ] || { echo "No trained model in ml/models/ (see README: Quick start)." >&2; exit 1; }
for port in 8000 4173; do
  if (exec 3<>/dev/tcp/127.0.0.1/$port) 2>/dev/null; then
    echo "Port $port is in use. Stop the dev servers first (only one backend may use the database)." >&2; exit 1
  fi
done

pids=()
cleanup() { trap - EXIT INT TERM; for p in "${pids[@]}"; do kill -- "-$p" 2>/dev/null || true; done; wait 2>/dev/null || true; echo "Stopped."; }
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "Building frontend..."
(cd "$ROOT/frontend" && npx vite build >"$LOG/build.log" 2>&1)
(cd "$ROOT/frontend" && exec npx vite preview --host 127.0.0.1 >"$LOG/frontend.log" 2>&1) & pids+=($!)

# The provisioning error also contains a trycloudflare.com URL. Only the boxed success banner is an origin.
URL=""
for attempt in 1 2 3; do
  echo "Requesting Cloudflare tunnel (attempt $attempt/3)..."
  : >"$LOG/tunnel.log"
  cloudflared tunnel --no-autoupdate --url http://127.0.0.1:4173 >>"$LOG/tunnel.log" 2>&1 & tunnel=$!
  pids+=("$tunnel")
  for _ in $(seq 60); do
    kill -0 "$tunnel" 2>/dev/null || break
    URL=$(sed -nE 's@^.*[|][[:space:]]+(https://[a-z0-9-]+[.]trycloudflare[.]com)[[:space:]]+[|][[:space:]]*$@\1@p' "$LOG/tunnel.log" | head -1)
    [[ -z "$URL" || "$URL" == https://api.trycloudflare.com ]] || break
    URL=""
    sleep 1
  done
  if [[ -n "$URL" ]] && kill -0 "$tunnel" 2>/dev/null; then break; fi
  URL=""
  kill "$tunnel" 2>/dev/null || true
  wait "$tunnel" 2>/dev/null || true
  unset 'pids[-1]'
  tail -n 1 "$LOG/tunnel.log" >&2
  if (( attempt < 3 )); then sleep "$((attempt * 2))"; fi
done
services=("frontend:${pids[0]}")
secure=true
if [[ -n "$URL" ]]; then
  services+=("tunnel:$tunnel")
else
  echo "Cloudflare did not issue a demo URL. Starting the laptop-only demo." >&2
  URL=http://127.0.0.1:4173
  secure=false
fi

# Match session cookies and the CSRF origin to the address the reviewer opens.
(cd "$ROOT/backend" && DR_ORIGIN="$URL" DR_SECURE_COOKIES="$secure" PYTHONPATH=. \
  exec .venv/bin/uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 >"$LOG/backend.log" 2>&1) & pids+=($!)

services+=("backend:${pids[-1]}")
ready=false
for _ in $(seq 30); do
  for service in "${services[@]}"; do
    if ! kill -0 "${service#*:}" 2>/dev/null; then
      echo "${service%:*} exited during startup. See $LOG/${service%:*}.log" >&2
      exit 1
    fi
  done
  if [[ $(curl -fsS --max-time 4 "$URL/api/health" 2>/dev/null) == '{"status":"ok"}' ]]; then
    ready=true
    break
  fi
  sleep 1
done
if [[ "$ready" != true ]]; then
  echo "The health check for $URL failed. See $LOG/tunnel.log, $LOG/frontend.log and $LOG/backend.log." >&2
  exit 1
fi

if [[ "$secure" == true ]]; then
  echo "FunDora is live at: $URL"
else
  echo "FunDora on this laptop only: $URL"
fi
echo "Logs: $LOG    Press Ctrl+C to stop."
status=0
wait -n -p stopped "${pids[@]}" || status=$?
for service in "${services[@]}"; do
  if [[ ${service#*:} == "${stopped:-}" ]]; then
    echo "${service%:*} exited (status $status). See $LOG/${service%:*}.log" >&2
  fi
done
exit 1
