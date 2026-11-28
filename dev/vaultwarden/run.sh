#!/usr/bin/env bash
# Local TEST Vaultwarden for this machine only: http://localhost:8222, test items only.
# Usage: dev/vaultwarden/run.sh [start|stop|status]     Needs Podman or Colima; no Docker Desktop.
set -euo pipefail
cd "$(dirname "$0")"
NAME=yeti-test-vault
IMAGE=docker.io/vaultwarden/server:latest

if command -v podman >/dev/null; then ENGINE=podman
elif command -v docker >/dev/null && docker info >/dev/null 2>&1; then ENGINE=docker  # Colima's docker
else echo "Install Podman (brew install podman) or Colima (brew install colima docker)." >&2; exit 1; fi

case "${1:-start}" in
  start)
    if $ENGINE ps --format '{{.Names}}' | grep -qx "$NAME"; then echo "$NAME already running"; exit 0; fi
    if lsof -iTCP:8222 -sTCP:LISTEN >/dev/null 2>&1; then
      echo "Port 8222 is already in use. Stop whatever holds it, then run this again." >&2; exit 1
    fi
    mkdir -p data
    $ENGINE rm -f "$NAME" >/dev/null 2>&1 || true
    # 127.0.0.1 only. Signups on because this vault holds nothing real.
    $ENGINE run -d --name "$NAME" -p 127.0.0.1:8222:80 -v "$PWD/data:/data" \
      -e DOMAIN=http://localhost:8222 -e SIGNUPS_ALLOWED=true "$IMAGE" >/dev/null
    for _ in $(seq 1 30); do
      curl -fs http://localhost:8222/alive >/dev/null && { echo "Test vault: http://localhost:8222"; exit 0; }
      sleep 1
    done
    echo "Did not come up. See: $ENGINE logs $NAME" >&2; exit 1 ;;
  stop) $ENGINE stop "$NAME" ;;
  status) $ENGINE ps -a --filter "name=$NAME" --format '{{.Names}} {{.Status}}' ;;
  *) echo "usage: $0 [start|stop|status]" >&2; exit 2 ;;
esac
