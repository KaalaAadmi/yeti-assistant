#!/usr/bin/env bash
# A production-like run of the built images: deploy/compose.yaml with compose.smoke.yaml's stand-ins.
# Usage: deploy/smoke.sh <registry> <tag>. Needs Docker; uses port 8000 and throwaway networks, and
# removes them all again. Everything it creates is named `yeti-smoke-` and labelled `yeti.agent=1`,
# so it can share a machine with other projects. Nothing here reaches outside it once the images are
# pulled.
set -euo pipefail
cd "$(dirname "$0")"
registry=$1 tag=$2
work=$(mktemp -d) && chmod 755 "$work" && mkdir -m 777 "$work/vault" "$work/backups"
made=()
extra=() # containers of our own outside the compose project

label=yeti.agent=1
compose() { docker compose -p yeti-smoke --env-file "$work/env" -f "$work/compose.yaml" -f compose.smoke.yaml --project-directory . "$@"; }
cleanup() {
  code=$?
  [ $code -eq 0 ] || compose logs --no-color --tail 40 yeti yeti-worker yeti-hindsight yeti-backup postgres litellm caddy || true
  for c in ${extra[@]+"${extra[@]}"}; do docker rm -f "$c" >/dev/null 2>&1 || true; done
  compose down -v --remove-orphans >/dev/null 2>&1 || true
  for n in ${made[@]+"${made[@]}"}; do docker network rm "$n" >/dev/null || true; done
  rm -rf "$work" 2>/dev/null || true # on Linux the containers' user may own files in the vault
  exit $code
}
trap cleanup EXIT

# the box's networks are `homelab` and `db`: compose.smoke.yaml points at these stand-ins instead
for net in homelab:172.30.0.0/24:172.30.0.128/25 db:172.31.0.0/24: tailnet:100.100.0.0/24: memory:172.29.0.0/24:; do
  IFS=: read -r name subnet range <<<"$net"
  closed=() && [ "$name" != memory ] || closed=(--internal) # Hindsight's has no way out
  docker network create --label $label ${closed[@]+"${closed[@]}"} --subnet "$subnet" ${range:+--ip-range "$range"} "yeti-smoke-$name" >/dev/null
  made+=("yeti-smoke-$name")
done

sed "s|ghcr.io/kaalaaadmi|$registry|" compose.yaml >"$work/compose.yaml"
# the real block, less its certificate: there is no Cloudflare here, and `local_certs` signs instead
sed '/^[[:space:]]*tls {$/,/^[[:space:]]*}$/d' caddy/yeti.caddy >"$work/yeti.caddy"
if cmp -s caddy/yeti.caddy "$work/yeti.caddy"; then echo "FAIL  no tls block to take out of yeti.caddy"; exit 1; fi
secret=$(openssl rand -hex 32)
cat >"$work/env" <<ENV
YETI_IMAGE_TAG=$tag
YETI_SMOKE_REGISTRY=$registry
YETI_SMOKE_CADDY_SITE=$work/yeti.caddy
YETI_UID=1000
YETI_GID=1000
YETI_VAULT_DIR=$work/vault
YETI_VAULT_HOST=vault.invalid
YETI_BOT_ADDRESS=172.30.0.7
YETI_TRUSTED_PROXY=172.30.0.3
YETI_TUNNEL_ADDRESS=172.30.0.9
YETI_BOX_CALLERS=172.30.0.7,172.31.0.1
YETI_WEB_URL=https://yeti.example.test
WEBAUTHN_RP_ID=yeti.example.test
WEBAUTHN_ORIGIN=https://yeti.example.test
YETI_SECRET_KEY=$secret
YETI_DATABASE_URL=postgresql+asyncpg://yeti_app:apppw@postgres:5432/yeti
YETI_MIGRATE_DATABASE_URL=postgres://yeti@postgres:5432/yeti?sslmode=disable
YETI_MIGRATE_DB_PASSWORD=ownerpw
YETI_VALKEY_PASSWORD=$(openssl rand -hex 32)
YETI_DISCORD_SERVICE_TOKEN=$secret
YETI_DISCORD_BOT_TOKEN=$secret
DISCORD_GUILD_ID=1
BW_SERVER=https://vault.invalid
BW_CLIENTID=user.smoke
BW_CLIENTSECRET=smoke
BW_PASSWORD=smoke
OIDC_ISSUER_URL=https://auth.example.test/application/o/yeti/
OIDC_CLIENT_ID=yeti-test-client
OIDC_JWKS_URL=http://idp:9100/application/o/yeti/jwks/
YETI_OWNER_EMAIL=owner@example.test
YETI_HINDSIGHT_DB_PASSWORD=hindsightpw
HINDSIGHT_API_KEY=$secret
YETI_HINDSIGHT_LITELLM_KEY=smoke-key
YETI_BACKUP_DIR=$work/backups
YETI_BACKUP_UID=1001
YETI_BACKUP_GID=1001
YETI_BACKUP_DB_PASSWORD=backuppw
ENV

# the folders as the box has them (HOMELAB-CHANGES), for deploy/preflight.sh below
if [ "$(uname)" = Linux ]; then
  chmod 750 "$work/vault" && sudo -n chown 1000:1000 "$work/vault"
  chmod 700 "$work/backups" && sudo -n chown 1001:1001 "$work/backups"
fi

compose config -q
compose up -d --wait postgres
db_logins() { compose exec -T postgres psql -q -U postgres -d postgres -v ON_ERROR_STOP=1 -v owner_password=ownerpw -v app_password=apppw -v hindsight_password=hindsightpw -v backup_password=backuppw -f /db-logins.sql; }
db_logins
compose run --rm --no-deps yeti-migrate
compose up -d --wait yeti-valkey
compose run --rm --no-deps -T yeti python /smoke/seed.py
compose up -d --wait litellm yeti-hindsight
compose up -d --wait yeti yeti-worker yeti-web yeti-backup idp caddy
echo "ok    core, the worker, the web app and Valkey are healthy, as production"
# its two search models are inside the image: there is no network to fetch them from
models=$(compose exec -T yeti-hindsight sh -c 'ls -d "$HOME"/.cache/huggingface/hub/models--*') || true
for m in models--BAAI--bge-small-en-v1.5 models--hindsight-ai--hs-rerank-1; do
  grep -qF "$m" <<<"$models" || { echo "FAIL  Hindsight's image lacks $m"; exit 1; }
done
echo "ok    Hindsight's embedder and reranker are in its image"

fail() { echo "FAIL  $1"; exit 1; }
for svc in yeti yeti-worker yeti-web yeti-valkey yeti-hindsight yeti-backup; do
  id=$(compose ps -q $svc)
  read -r ro user <<<"$(docker inspect -f '{{.HostConfig.ReadonlyRootfs}} {{.Config.User}}' "$id")"
  [ "$ro" = true ] || fail "$svc's filesystem is writable"
  case ${user%%:*} in '' | 0 | root) fail "$svc runs as ${user:-root}" ;; esac
done
compose exec -T yeti sh -c '[ "$(id -u)" != 0 ] && ! touch /app/x 2>/dev/null' || fail "core can write its code"
compose exec -T yeti-web /nodejs/bin/node -e 'try{require("fs").writeFileSync("/app/x","");process.exit(1)}catch{}' || fail "the web app can write its code"
echo "ok    containers are read-only and not root"
compose run --rm --no-deps -T yeti-discord python -c '
from yeti_discord.settings import load_settings
import yeti_discord.__main__
load_settings()' || fail "the bot does not load on its own settings"
echo "ok    the bot's image loads under its restrictions (it isn't started: no Discord from here)"
compose run --rm --no-deps -T yeti python -c 'from yeti.evals.cases import load_cases; assert load_cases()' ||
  fail "the eval cases do not load inside the image"
echo "ok    the eval cases load inside core's image"

# the box's own check before an upgrade, against real Docker: green, then one planted fault each.
# Linux only: elsewhere the folders above can't be given their owners
if [ "$(uname)" = Linux ]; then
  extra+=(yeti-smoke-cloudflared-1) # holds the tunnel's address while the check looks
  docker run -d --label $label --name yeti-smoke-cloudflared-1 --network yeti-smoke-homelab --ip 172.30.0.9 \
    "$registry/yeti-core:$tag" sleep 600 >/dev/null
  preflight() { # env file
    sudo -n env YETI_ENV_FILE="$1" PREFLIGHT_HOMELAB_NET=yeti-smoke-homelab PREFLIGHT_DB_NET=yeti-smoke-db \
      PREFLIGHT_MEMORY_NET=yeti-smoke-memory PREFLIGHT_REGISTRY="$registry" \
      PREFLIGHT_IMAGE_CHECK="docker image inspect" PREFLIGHT_MIN_FREE_GB="${min_gb:-1}" ./preflight.sh
  }
  # smoke's env holds no empty optional lines, and the box's file has them all
  cp "$work/env" "$work/box.env"
  for n in $(grep -oE '^[A-Z0-9_]+=' .env.example); do
    grep -q "^$n" "$work/box.env" || echo "$n" >>"$work/box.env"
  done
  chmod 600 "$work/box.env"
  no_leak() { # nothing preflight says may hold any of the made-up secrets
    local s
    for s in "$secret" apppw ownerpw hindsightpw backuppw; do
      if grep -qF "$s" <<<"$1"; then echo "FAIL  preflight printed a secret"; exit 1; fi
    done
  }
  said=$(preflight "$work/box.env" 2>&1) || { echo "$said"; echo "FAIL  preflight on a good setup"; exit 1; }
  echo "$said"
  no_leak "$said"
  planted() { # the line preflight must fail with, then the change to the env file
    local out
    sed "$2" "$work/box.env" >"$work/bad.env"
    chmod 600 "$work/bad.env"
    if out=$(preflight "$work/bad.env" 2>&1); then echo "FAIL  preflight passed with: $1"; exit 1; fi
    grep -q "^FAIL  .*$1" <<<"$out" || { echo "$out"; echo "FAIL  preflight did not say: $1"; exit 1; }
    no_leak "$out"
    echo "ok    preflight fails on: $1"
  }
  planted "missing: BW_PASSWORD" 's/^BW_PASSWORD=.*/BW_PASSWORD=/'
  planted "same address" 's/^YETI_TUNNEL_ADDRESS=.*/YETI_TUNNEL_ADDRESS=172.30.0.3/'
  planted "inside the range Docker hands out" 's/^YETI_BOT_ADDRESS=.*/YETI_BOT_ADDRESS=172.30.0.200/'
  planted "LITELLM_BASE_URL is not on" '$a LITELLM_BASE_URL=http://litellm-gone:4000'
  planted "backup folder" 's/^YETI_BACKUP_UID=.*/YETI_BACKUP_UID=4242/'
  planted "vault" 's/^YETI_GID=.*/YETI_GID=4242/'
  planted "no image yeti-core:nothing" 's/^YETI_IMAGE_TAG=.*/YETI_IMAGE_TAG=nothing/'
  min_gb=1000000
  planted "GB free" ''
  unset min_gb
  docker rm -f yeti-smoke-cloudflared-1 >/dev/null
fi

token=$(compose logs --no-log-prefix idp | awk '/^TOKEN /{print $2; exit}')
client() { # who, network, address
  docker run --rm --label $label --name "yeti-smoke-client-$1" --platform linux/amd64 --network "yeti-smoke-$2" ${3:+--ip "$3"} -e TOKEN="$token" -e SERVICE_TOKEN="$secret" -e CORE_HOST="${CORE_HOST:-yeti-box}" \
    -v "$PWD/smoke:/smoke:ro" "$registry/yeti-core:$tag" python /smoke/client.py "$1"
}
client tailnet tailnet
compose restart yeti-worker >/dev/null
client tunnel homelab 172.30.0.9
client bot homelab 172.30.0.7
client neighbour homelab
CORE_HOST=yeti client neighbour db

# who the host's own callers arrive as (Home Assistant on the box), for YETI_BOX_CALLERS
curl -fsS -o /dev/null -H "Authorization: Bearer $secret" -H "X-Discord-User-Id: 1" http://127.0.0.1:8000/v1/discord/members && host_ok=yes || host_ok=no
seen=$(compose logs --no-log-prefix yeti | grep 'GET /v1/discord/members' | tail -1 | grep -oE '([0-9]{1,3}\.){3}[0-9]{1,3}' | tail -1)
echo "note  the host's caller arrived as $seen (db's gateway is 172.31.0.1), box route answered: $host_ok"
if [ "$(uname)" = Linux ]; then
  [ "$seen" = 172.31.0.1 ] && [ $host_ok = yes ] || fail "host callers don't arrive as db's gateway"
fi

sleep 60
client reminder tailnet
fired=$(compose exec -T postgres psql -tA -U postgres -d yeti -c "SELECT count(*) FROM notices WHERE kind = 'reminder'")
[ "$fired" = 1 ] || fail "the reminder fired $fired times across a restart"
echo "ok    the reminder fired once across the worker's restart"

# --- back up, wipe everything, restore, and it is all there ----------------------------------
sql() { compose exec -T postgres psql -qtA -U postgres -v ON_ERROR_STOP=1 -d "$1" -c "$2"; }
sql yeti "INSERT INTO users (id, display_name, role) VALUES (gen_random_uuid(), 'Smoke Flatmate', 'flatmate')"
if [ "$(uname)" = Linux ]; then # the contract core relies on, against Hindsight as compose.yaml runs it
  ip=$(docker inspect -f '{{(index .NetworkSettings.Networks "yeti-smoke-memory").IPAddress}}' "$(compose ps -q yeti-hindsight)")
  (cd ../core && HINDSIGHT_TEST_URL="http://$ip:8888" HINDSIGHT_TEST_API_KEY="$secret" uv run pytest -q tests/test_hindsight_contract.py) || fail "the Hindsight contract"
fi
client seed tailnet
compose exec -T yeti python /smoke/memory.py seed || fail "memory does not work"
compose exec -T yeti sh -c 'mkdir -p /vault/YETI/Memory && printf "%s\n" "---" "tag: private" "---" "Smoke imports this." >/vault/YETI/Memory/smoke.md'
for want in 1 0; do # the box's one-off import, and running it again
  out=$(compose exec -T yeti python -m yeti.memory_import) && grep -qF "Imported $want " <<<"$out" || fail "the memory import: $out"
done
compose exec -T yeti-backup python -m yeti.backup now || fail "the backup failed"
status=$(compose exec -T yeti-valkey sh -c 'REDISCLI_AUTH="$VALKEY_PASSWORD" valkey-cli get backup:last')
grep -qF '"ok": true' <<<"$status" || fail "the worker would not see the backup: $status"
# the newest: the job also makes one when it first starts, before anything was seeded
folder=$(compose exec -T yeti-backup sh -c 'ls /backups | tail -1' | tr -d '\r')
compose exec -T yeti-backup sh -c "cd /backups/$folder && [ \"\$(stat -c %a .)\" = 700 ] && [ \"\$(stat -c %a yeti.dump)\" = 600 ]" || fail "the backup is readable by others"
if compose exec -T yeti sh -c 'ls /backups' >/dev/null 2>&1; then fail "core can see the backups"; fi

compose stop yeti yeti-worker yeti-hindsight yeti-backup >/dev/null
for db in yeti hindsight; do sql postgres "DROP DATABASE $db WITH (FORCE)"; done
db_logins
compose run --rm --no-deps -T --user 0:0 --cap-add DAC_OVERRIDE yeti sh -c 'rm -rf /vault/* /vault/.[!.]*'
compose exec -T yeti-valkey sh -c 'REDISCLI_AUTH="$VALKEY_PASSWORD" valkey-cli flushall' >/dev/null
export YETI_COMPOSE="docker compose -p yeti-smoke --env-file $work/env -f $work/compose.yaml -f $PWD/compose.smoke.yaml --project-directory $PWD"
./restore.sh "$folder" || fail "the restore failed"
if ./restore.sh "$folder" >/dev/null 2>&1; then fail "a second restore went over the first"; fi
# the cached credentials are not backed up: core fetches them from the vault again, and here there
# is none, so the stand-in one is put back
compose run --rm --no-deps -T yeti python /smoke/seed.py
compose up -d --wait yeti-hindsight yeti yeti-worker
client restored tailnet
compose exec -T yeti python /smoke/memory.py check || fail "the memory did not come back"
sleep 180
fired=$(sql yeti "SELECT count(*) FROM notices WHERE summary LIKE '%restored reminder%'")
[ "$fired" = 1 ] || fail "after the restore the reminder fired $fired times"
asked=$(compose logs --no-log-prefix litellm) # not piped: under pipefail an early match would be lost
if grep -q REFUSED <<<"$asked"; then fail "Hindsight asked for another model role"; fi
echo "ok    backed up, wiped and restored: notes, people, reminders and memory; the reminder fired once"

refuses() { # what core must say, then `docker compose run` options
  local want=$1 out code=0
  shift
  out=$(compose run --rm --no-deps -T "$@" yeti timeout 60 uvicorn yeti.main:app --host 127.0.0.1 --port 8001 2>&1) || code=$?
  [ $code -ne 0 ] && [ $code -ne 124 ] && grep -qF "$want" <<<"$out" || fail "core did not refuse ($want): rc=$code $(tail -3 <<<"$out")"
  echo "ok    core refuses to start: $want"
}
refuses "YETI_DEV_LOGIN" -e YETI_DEV_LOGIN=true
refuses "must not run as root" --user 0:0
refuses "YETI_WEB_URL" -e YETI_WEB_URL=
refuses "OIDC_ISSUER_URL must be an https" -e OIDC_ISSUER_URL=http://auth.example.test/
refuses "OIDC_CLIENT_ID" -e OIDC_CLIENT_ID=
refuses "YETI_TRUSTED_PROXY" -e YETI_TRUSTED_PROXY=
refuses "YETI_TUNNEL_ADDRESS" -e YETI_TUNNEL_ADDRESS=
refuses "YETI_BOX_CALLERS" -e YETI_BOX_CALLERS=
refuses "YETI_BOX_CALLERS holds" -e YETI_BOX_CALLERS=172.30.0.7,172.30.0.3
refuses "YETI_BOX_CALLERS holds" -e YETI_BOX_CALLERS=172.30.0.9
refuses "YETI_BOX_CALLERS holds" -e YETI_BOX_CALLERS=100.100.0.1
refuses "WEBAUTHN_RP_ID" -e WEBAUTHN_RP_ID=localhost
refuses "WEBAUTHN_ORIGIN" -e WEBAUTHN_ORIGIN=http://yeti.example.test
refuses "LiteLLM does not list yeti-private" -e LITELLM_BASE_URL=http://litellm:4000/missing
psql() { compose exec -T postgres psql -q -U postgres -d yeti -c "$1"; }
last=$(compose exec -T postgres psql -tA -U postgres -d yeti -c "SELECT max(version) FROM schema_migrations")
psql "DELETE FROM schema_migrations WHERE version = '$last'"
refuses "run yeti-migrate"
psql "INSERT INTO schema_migrations (version) VALUES ('$last')"
echo "smoke passed"
