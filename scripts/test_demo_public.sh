#!/usr/bin/env bash
# Exercise the real launcher under a temporary root with local process fixtures.
set -euo pipefail
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
mkdir -p "$dir"/{bin,frontend,scripts,ml/models,backend/.venv/bin}
cp "$(dirname "$0")/demo_public.sh" "$dir/scripts/"
touch "$dir/ml/models/CURRENT"
export PATH="$dir/bin:$PATH" DEMO_FIXTURE="$dir"
cat >"$dir/bin/cloudflared" <<'SH'
#!/usr/bin/env bash
echo attempt >> "$DEMO_FIXTURE/attempts"
if [[ "$SCENARIO" == eof || $(wc -l < "$DEMO_FIXTURE/attempts") == 1 ]]; then
  echo 'failed to request quick Tunnel: Post "https://api.trycloudflare.com/tunnel": EOF' >&2
  exit 1
fi
echo 'INF |  https://working-test-name.trycloudflare.com  |'
exec /bin/sleep 180
SH
cat >"$dir/bin/curl" <<'SH'
#!/usr/bin/env bash
[[ -f "$DEMO_FIXTURE/origin" && "${!#}" == "$(cat "$DEMO_FIXTURE/origin")/api/health" && "$SCENARIO" != unreachable ]] || exit 1
echo '{"status":"ok"}'
SH
cat >"$dir/backend/.venv/bin/uvicorn" <<'SH'
#!/usr/bin/env bash
echo "$DR_SECURE_COOKIES" > "$DEMO_FIXTURE/secure"
echo "$DR_ORIGIN" > "$DEMO_FIXTURE/origin"
exec /bin/sleep 1
SH
cat >"$dir/bin/npx" <<'SH'
#!/usr/bin/env bash
[[ "$2" == build ]] || exec /bin/sleep 180
SH
printf '#!/bin/sh\nexec /bin/sleep 0.03\n' > "$dir/bin/sleep"
chmod +x "$dir"/bin/* "$dir/backend/.venv/bin/uvicorn"
for scenario in eof healthy unreachable; do
  export SCENARIO=$scenario
  rm -f "$dir/attempts" "$dir/origin"
  if timeout 12 bash "$dir/scripts/demo_public.sh" >"$dir/output" 2>&1; then exit 1; fi
  case "$scenario" in
    eof) [[ $(wc -l < "$dir/attempts") == 3 && $(cat "$dir/secure") == false && $(cat "$dir/origin") == http://127.0.0.1:4173 ]]
         grep -qx 'FunDora on this laptop only: http://127.0.0.1:4173' "$dir/output"
         ! grep -q 'FunDora is live' "$dir/output" || exit 1 ;;
    healthy) [[ $(cat "$dir/origin") == https://working-test-name.trycloudflare.com && $(cat "$dir/secure") == true ]]
             grep -qx 'FunDora is live at: https://working-test-name.trycloudflare.com' "$dir/output"
             grep -q 'backend exited' "$dir/output" ;;
    unreachable) ! grep -q 'FunDora is live' "$dir/output" || exit 1
                 grep -Eq 'health check for .* failed|backend exited during startup' "$dir/output" ;;
  esac
  echo "PASS $scenario"
done
