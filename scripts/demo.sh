#!/usr/bin/env bash
# keeps the hosted demo up: the chat server plus its cloudflare tunnel, restarted when either stops answering
#
#   scripts/demo.sh <tunnel-name> <public-url>       e.g. scripts/demo.sh tutoragent https://tutoragent.matheus.wiki
#
# needs ~/.cloudflared/<tunnel-name>.yml (see the hosted demo section of README.md). logs go to logs/.
set -u
cd "$(dirname "$0")/.."
NAME=${1:?tunnel name}
URL=${2:?public url}
CONFIG=${TUNNEL_CONFIG:-$HOME/.cloudflared/$NAME.yml}
CHECK_EVERY=${CHECK_EVERY:-20}   # seconds between checks
FAILS_BEFORE_RESTART=3           # one slow answer is not an outage
mkdir -p logs
server_pid="" tunnel_pid="" fails=0

start_server() {
  uv run --frozen python -m tutor.agent serve >>logs/server.log 2>&1 &
  server_pid=$!
  echo "$(date +%T) server started ($server_pid)"
}

start_tunnel() {
  cloudflared tunnel --config "$CONFIG" run "$NAME" >>logs/tunnel.log 2>&1 &
  tunnel_pid=$!
  echo "$(date +%T) tunnel started ($tunnel_pid)"
}

stop() {
  [ -n "$1" ] && kill "$1" 2>/dev/null && wait "$1" 2>/dev/null
}

trap 'stop "$tunnel_pid"; stop "$server_pid"; exit 0' INT TERM

up() {
  [ "$(curl -s -m 10 -o /dev/null -w '%{http_code}' "$1/healthz")" = "200" ]
}

start_server
for _ in $(seq 60); do up http://localhost:8000 && break; sleep 1; done
start_tunnel

while sleep "$CHECK_EVERY"; do
  if ! kill -0 "$server_pid" 2>/dev/null || ! up http://localhost:8000; then
    echo "$(date +%T) server down, restarting"
    stop "$server_pid"; start_server; fails=0
    continue
  fi
  if ! kill -0 "$tunnel_pid" 2>/dev/null; then
    echo "$(date +%T) tunnel exited, restarting"; start_tunnel; fails=0
  elif up "$URL"; then
    fails=0
  elif (( ++fails >= FAILS_BEFORE_RESTART )); then
    echo "$(date +%T) $URL not answering ${fails}x, restarting the tunnel"
    stop "$tunnel_pid"; start_tunnel; fails=0
  fi
done
