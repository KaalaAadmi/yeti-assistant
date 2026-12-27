#!/usr/bin/env bash
# Puts one night's backup back. Run on the box, from anywhere:
#
#   deploy/restore.sh 20270105T023000Z            into the real, EMPTY databases and vault folder
#   deploy/restore.sh 20270105T023000Z --drill    into yeti_drill and hindsight_drill only
#
# It refuses anything that isn't empty, and any file that doesn't match the manifest. Run it before
# `docker compose up`: core's migrations and Hindsight make tables, and then it won't go in.
set -euo pipefail
cd "$(dirname "$0")"
name=$(basename "${1:?usage: restore.sh <backup folder> [--drill]}")
read -ra dc <<<"${YETI_COMPOSE:-docker compose}" # deploy/smoke.sh names its own project
extra=()

case "${2:-}" in --drill | "") ;; *) echo "usage: restore.sh <backup folder> [--drill]"; exit 2 ;; esac
if [ "${2:-}" = --drill ]; then
  # the scratch databases, a vault in memory, and no timers put into the running Valkey
  export YETI_RESTORE_SUFFIX=_drill
  extra=(-e RESTORE_VAULT=/tmp/drill-vault -e RESTORE_VALKEY_URL=)
else
  export YETI_RESTORE_SUFFIX=
  running=$("${dc[@]}" ps -q --status running yeti yeti-worker yeti-hindsight yeti-backup)
  if [ -n "$running" ]; then
    echo "REFUSED: stop them first: docker compose stop yeti yeti-worker yeti-hindsight yeti-backup"
    exit 1
  fi
  "${dc[@]}" up -d --wait yeti-valkey
fi

# root for this one run: the backup folder belongs to one user and the vault to another
"${dc[@]}" run --rm --no-deps -T --user 0:0 --cap-add DAC_OVERRIDE --cap-add CHOWN --cap-add FOWNER \
  ${extra[@]+"${extra[@]}"} yeti-restore python -m yeti.restore "/backups/$name"
