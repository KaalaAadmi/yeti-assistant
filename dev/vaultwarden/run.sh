#!/usr/bin/env bash
# Local TEST Vaultwarden for this machine only: https://localhost:8222, test items only.
# HTTPS even on localhost: the web vault and `bw` refuse plain http. The certificate comes from mkcert
# (brew install mkcert && mkcert -install) and lives in the git-ignored data/ folder.
# Usage: dev/vaultwarden/run.sh [start|stop|status]     Needs Podman or Colima; no Docker Desktop.
set -euo pipefail
cd "$(dirname "$0")"
PORT=${VW_PORT:-8222}
NAME=yeti-test-vault
IMAGE=docker.io/vaultwarden/server:latest

if command -v podman >/dev/null; then ENGINE=podman
elif command -v docker >/dev/null && docker info >/dev/null 2>&1; then ENGINE=docker  # Colima's docker
else echo "Install Podman (brew install podman) or Colima (brew install colima docker)." >&2; exit 1; fi

case "${1:-start}" in
  start)
    if $ENGINE ps --format '{{.Names}}' | grep -qx "$NAME"; then echo "$NAME already running"; exit 0; fi
    if lsof -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
      echo "Port $PORT is already in use. Stop whatever holds it, then run this again." >&2; exit 1
    fi
    command -v mkcert >/dev/null || { echo "brew install mkcert && mkcert -install" >&2; exit 1; }
    mkdir -p data
    [ -f data/cert.pem ] || mkcert -cert-file data/cert.pem -key-file data/key.pem localhost 127.0.0.1 ::1
    $ENGINE rm -f "$NAME" >/dev/null 2>&1 || true
    # 127.0.0.1 only. Signups on because this vault holds nothing real.
    $ENGINE run -d --name "$NAME" -p "127.0.0.1:$PORT:80" -v "$PWD/data:/data" \
      -e DOMAIN="https://localhost:$PORT" -e SIGNUPS_ALLOWED=true \
      -e ROCKET_TLS='{certs="/data/cert.pem",key="/data/key.pem"}' "$IMAGE" >/dev/null
    for _ in $(seq 1 30); do
      if curl -fs --cacert "$(mkcert -CAROOT)/rootCA.pem" "https://localhost:$PORT/alive" >/dev/null; then
        echo "Test vault: https://localhost:$PORT"; exit 0
      fi
      sleep 1
    done
    echo "Did not come up. See: $ENGINE logs $NAME" >&2; exit 1 ;;
  stop) $ENGINE stop "$NAME" ;;
  status) $ENGINE ps -a --filter "name=$NAME" --format '{{.Names}} {{.Status}}' ;;
  *) echo "usage: $0 [start|stop|status]" >&2; exit 2 ;;
esac
