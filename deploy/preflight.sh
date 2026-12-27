#!/usr/bin/env bash
# Checks the box before the first `up` and before each upgrade. Run it from anywhere:
#
#   sudo deploy/preflight.sh      (sudo: it has to read every file in the vault's permissions)
#
# It only reads. The one value from `.env` it prints is the image tag, and it never prints a file's
# name. One line a check, `ok` or `FAIL` with the fix; exit 1 if anything failed.
set -uo pipefail
cd "$(dirname "$0")" || exit 1

env_file=${YETI_ENV_FILE:-.env}
homelab=${PREFLIGHT_HOMELAB_NET:-homelab} db=${PREFLIGHT_DB_NET:-db}
memory=${PREFLIGHT_MEMORY_NET:-yeti-memory}
registry=${PREFLIGHT_REGISTRY:-ghcr.io/kaalaaadmi}
read -ra image_check <<<"${PREFLIGHT_IMAGE_CHECK:-docker manifest inspect}" # smoke.sh: local images
min_gb=${PREFLIGHT_MIN_FREE_GB:-20}
failed=0

ok() { echo "ok    $1"; }
bad() { echo "FAIL  $1 — fix: $2"; failed=1; }

[ -r "$env_file" ] || { bad "there is no $env_file" "cp .env.example .env && chmod 600 .env, and fill it in"; exit 1; }

# a value from the file, which is never sourced: quotes and a trailing comment go
val() {
  local v
  v=$(grep -E "^$1=" "$env_file" | tail -1 | cut -d= -f2- | tr -d '\r')
  case $v in
    \"*) v=${v#\"} && v=${v%%\"*} ;;
    \'*) v=${v#\'} && v=${v%%\'*} ;;
    *) v=${v%%[[:space:]]#*} && v=${v%"${v##*[![:space:]]}"} ;;
  esac
  printf '%s' "$v"
}
listing() { ls -ldnL "$1" 2>/dev/null | awk '{print substr($1,1,10), $3, $4}'; }

# --- .env ------------------------------------------------------------------------------------
missing='' empty=''
for n in $(grep -oE '^[A-Z0-9_]+=' .env.example | tr -d =); do
  grep -qE "^$n=" "$env_file" || missing="$missing $n"
done
# the bot, and a first start, also stop without the last two, though compose lets them be empty
for n in $(grep -oE '\$\{[A-Z0-9_]+:\?' compose.yaml | tr -d '${:?' | sort -u) DISCORD_GUILD_ID YETI_OWNER_EMAIL; do
  [ -n "$(val "$n")" ] || empty="$empty $n"
done
[ -z "$missing" ] && ok ".env has a line for every setting" ||
  bad ".env has no line for:$missing" "copy those lines from .env.example"
[ -z "$empty" ] && ok "every setting the stack needs is set" ||
  bad "missing:$empty" "fill them in; .env.example says what each is"

[ "$(listing "$env_file" | cut -c5-10)" = ------ ] && ok ".env is closed to others" ||
  bad ".env can be read by others" "chmod 600 $env_file"
dollars=$(grep -E '^[A-Z0-9_]+=([^'"'"'].*)?\$' "$env_file" | cut -d= -f1 | tr '\n' ' ')
[ -z "$dollars" ] && ok "no value holds a \$ that compose would change" ||
  bad "compose changes a \$ in: $dollars" "put that value in single quotes"
for n in YETI_UID YETI_GID YETI_BACKUP_UID YETI_BACKUP_GID; do
  [ "$(val $n)" != 0 ] || bad "$n is 0" "nothing of YETI's runs as root"
done

docker info -f '{{.DockerRootDir}}' >/dev/null 2>&1 ||
  { bad "Docker does not answer" "run this as a user who may use Docker (sudo)"; exit 1; }

# --- the fixed addresses ---------------------------------------------------------------------
number() { # an IPv4 address as a number; fails on anything else
  local a b c d x
  [[ $1 =~ ^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$ ]] || return 1
  a=${BASH_REMATCH[1]} b=${BASH_REMATCH[2]} c=${BASH_REMATCH[3]} d=${BASH_REMATCH[4]}
  for x in $a $b $c $d; do [ $((10#$x)) -le 255 ] || return 1; done
  echo $(((10#$a << 24) + (10#$b << 16) + (10#$c << 8) + 10#$d))
}
within() { # address-number, a.b.c.d/len
  local base len=${2#*/}
  base=$(number "${2%/*}") || return 1
  [ $(($1 >> (32 - len))) -eq $((base >> (32 - len))) ]
}

subnet='' range=''
while read -r s r; do
  [[ $s == *.*/* ]] && subnet=$s range=$r
done <<<"$(docker network inspect -f '{{range .IPAM.Config}}{{.Subnet}} {{.IPRange}}{{"\n"}}{{end}}' "$homelab" 2>/dev/null)"
held=$(docker network inspect -f '{{range $id, $c := .Containers}}{{$c.Name}} {{$c.IPv4Address}}{{"\n"}}{{end}}' "$homelab" 2>/dev/null)
holder() { awk -v ip="$1" 'index($2, ip "/") == 1 {print $1; exit}' <<<"$held"; }

if [ -z "$subnet" ]; then
  bad "the $homelab network is missing or has no IPv4 subnet" "see HOMELAB-CHANGES section 1"
else
  seen=' ' wrong=0
  for spec in "YETI_TRUSTED_PROXY:${PREFLIGHT_CADDY_NAME:-caddy}" \
    "YETI_TUNNEL_ADDRESS:${PREFLIGHT_TUNNEL_NAME:-cloudflared}" YETI_BOT_ADDRESS:yeti-discord; do
    name=${spec%:*} want=${spec#*:} ip=$(val "${spec%:*}")
    [ -n "$ip" ] || continue # already reported as missing
    if ! n=$(number "$ip"); then
      bad "$name is not an IPv4 address" "give one address in $homelab's subnet" && wrong=1
    elif [[ $seen == *" $ip "* ]]; then
      bad "$name has the same address as another of the three" "give each its own" && wrong=1
    elif ! within "$n" "$subnet"; then
      bad "$name is not inside $homelab's subnet" "see HOMELAB-CHANGES section 1" && wrong=1
    elif [ -n "$range" ] && within "$n" "$range"; then
      bad "$name is inside the range Docker hands out on $homelab" "pick one outside it" && wrong=1
    else
      who=$(holder "$ip")
      # the container itself, or compose's <project>-<name>-<number>: a lookalike is not it
      if [ -n "$who" ] && [[ $who != "$want" && ! $who =~ -"$want"-[0-9]+$ ]]; then
        bad "$name is held by $who" \
          "give it to $want (another name: PREFLIGHT_CADDY_NAME or PREFLIGHT_TUNNEL_NAME), or change $name" && wrong=1
      elif [ -z "$who" ] && [ "$want" != yeti-discord ]; then
        bad "no $want container is at $name" "give it that fixed address and start it" && wrong=1
      fi
    fi
    seen="$seen$ip "
  done
  [ $wrong = 0 ] && ok "the three fixed addresses are apart, in $homelab, and where they belong"
fi
relayed=0
for a in $(val YETI_BOX_CALLERS | tr ',' ' '); do
  if [ "$a" = "$(val YETI_TRUSTED_PROXY)" ] || [ "$a" = "$(val YETI_TUNNEL_ADDRESS)" ] ||
    { n=$(number "$a") && within "$n" 100.64.0.0/10; }; then relayed=1; fi
done
[ $relayed = 0 ] && ok "no box caller is the proxy, the tunnel or a Tailscale address" ||
  bad "YETI_BOX_CALLERS holds one core refuses to start with" "take out the proxy, tunnel or Tailscale address"
odd=0
for a in $(val YETI_BOX_CALLERS | tr ',' ' '); do
  [[ $a == *:* ]] || number "$a" >/dev/null || odd=1
done
[ $odd = 0 ] || bad "YETI_BOX_CALLERS holds something that is not an address" "single IP addresses only, no subnet or name"
bot=$(val YETI_BOT_ADDRESS)
[[ ",$(val YETI_BOX_CALLERS | tr -d ' ')," == *",$bot,"* ]] &&
  ok "YETI_BOX_CALLERS lists the bot" ||
  bad "YETI_BOX_CALLERS does not list YETI_BOT_ADDRESS" "add it, or the bot's calls answer 404"

# --- networks ---------------------------------------------------------------------------------
nets=0
for net in "$homelab" "$db" "$memory"; do
  docker network inspect -f '{{.Internal}}' "$net" >/dev/null 2>&1 ||
    { bad "there is no $net network" "see HOMELAB-CHANGES" && nets=1; }
done
[ $nets = 0 ] && ok "the $homelab, $db and $memory networks exist"

llm=$(val LITELLM_BASE_URL)
llm=${llm#*://} && llm=${llm%%/*} # the host alone: the address may hold a password
llm=${llm##*@} && llm=${llm%%:*} && llm=${llm:-litellm}
on_net() { # network, name: the container on it that answers to the name
  local c rest memory=$1
  while read -r c rest; do
    [ -n "$c" ] || continue
    names=" $c $(docker inspect -f "{{range (index .NetworkSettings.Networks \"$memory\").Aliases}}{{.}} {{end}}{{range (index .NetworkSettings.Networks \"$memory\").DNSNames}}{{.}} {{end}}" "$c" 2>/dev/null) "
    [[ $names == *" $2 "* ]] && { echo "$c"; return 0; }
  done <<<"$(docker network inspect -f '{{range $id, $c := .Containers}}{{$c.Name}} {{$c.IPv4Address}}{{"\n"}}{{end}}' "$1" 2>/dev/null)"
  return 1
}
if [ "$(docker network inspect -f '{{.Internal}}' "$memory" 2>/dev/null)" = false ]; then
  bad "$memory has a way out" "recreate it with: docker network create --internal $memory"
elif [ $nets = 0 ]; then
  ok "$memory has no way out"
fi
pg=$(on_net "$memory" postgres) && ok "postgres is on $memory" ||
  bad "postgres is not on $memory" "join the shared Postgres to it, answering to 'postgres'"
on_net "$db" postgres >/dev/null && ok "postgres is on $db" ||
  bad "postgres is not on $db" "core and yeti-migrate reach it there, answering to 'postgres'"
on_net "$memory" "$llm" >/dev/null && ok "the gateway in LITELLM_BASE_URL is on $memory" ||
  bad "the host in LITELLM_BASE_URL is not on $memory" "join LiteLLM to it, answering to the host in LITELLM_BASE_URL"

# --- Postgres ----------------------------------------------------------------------------------
if [ -n "$pg" ]; then
  ask() { docker exec "$pg" psql -U "${PREFLIGHT_PG_USER:-postgres}" -d postgres -tAc "$1" 2>/dev/null; }
  version=$(ask "SHOW server_version_num")
  if [[ ! $version =~ ^[0-9]+$ ]]; then
    bad "Postgres did not answer" "check it is up; PREFLIGHT_PG_USER names its superuser"
  else
    [ $((version / 10000)) -le 17 ] && ok "Postgres is version $((version / 10000))" ||
      bad "Postgres must be 17 or older for the backup's pg_dump" "do not upgrade past 17"
    [ "$(ask "SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")" = 1 ] &&
      ok "pgvector is available" ||
      bad "pgvector is not available" "use a pgvector/pgvector image of the same major version"
  fi
fi

# --- folders -----------------------------------------------------------------------------------
backups=$(val YETI_BACKUP_DIR)
[ "$(listing "$backups")" = "drwx------ $(val YETI_BACKUP_UID) $(val YETI_BACKUP_GID)" ] &&
  ok "the backup folder is yeti-backup's alone" ||
  bad "the backup folder is missing, or not mode 700 and owned by YETI_BACKUP_UID:GID" \
    "sudo install -d -m 700 -o yeti-backup -g yeti-backup <YETI_BACKUP_DIR>"
vault=$(val YETI_VAULT_DIR) gid=$(val YETI_GID)
if [ ! -d "$vault" ] || [ "$(listing "$vault" | awk '{print $2}')" != "$(val YETI_UID)" ]; then
  bad "the vault folder is missing or not owned by YETI_UID" "set YETI_VAULT_DIR, YETI_UID and YETI_GID"
else
  closed=$(find -H "$vault" ! -type l \( ! -group "$gid" -o \( -type d ! -perm -g+rx \) -o \( -type f ! -perm -g+r \) \) -print 2>&1 | head -1)
  [ -z "$closed" ] && ok "the vault is readable by its group" ||
    bad "something in the vault is not readable by YETI_GID" \
      "sudo chgrp -R <YETI_GID> <vault> && sudo chmod -R g+rX <vault>"
fi

if [ -e "$vault/YETI" ] && [ "$(listing "$vault/YETI" | awk '{print $2}')" != "$(val YETI_UID)" ]; then
  bad "the vault's YETI/ folder is not owned by YETI_UID" "sudo chown -R <YETI_UID> <vault>/YETI"
fi

# a missing file would be made a folder by Docker, and core and the worker would crash on it
key=$(val YETI_APNS_KEY_FILE)
if [ -n "$key" ]; then
  read -r mode owner group <<<"$(listing "$key")"
  bit=7
  [ "$group" != "$gid" ] || bit=4
  [ "$owner" != "$(val YETI_UID)" ] || bit=1
  [ -f "$key" ] && [ "${mode:$bit:1}" = r ] && ok "the APNs key file is there for core to read" ||
    bad "YETI_APNS_KEY_FILE is no file that YETI_UID can read" "put the .p8 there, owned by YETI_UID, mode 400"
fi

# --- images ------------------------------------------------------------------------------------
tag=$(val YETI_IMAGE_TAG) wrong=0
for n in core discord web migrate backup; do
  if ! said=$("${image_check[@]}" "$registry/yeti-$n:$tag" 2>&1); then
    wrong=1
    if grep -qiE 'denied|unauthorized|authentication' <<<"$said"; then
      bad "GHCR refused to show the images" "docker login ghcr.io with a read:packages token (as the user running this)"
      break
    fi
    bad "there is no image yeti-$n:$tag" "set YETI_IMAGE_TAG to a commit of main whose CI run is green"
    break
  fi
done
[ $wrong = 0 ] && ok "all five images of $tag exist"

# --- disk ---------------------------------------------------------------------------------------
free_gb() { df -Pk "$1" 2>/dev/null | awk 'NR==2 {print int($4 / 1048576)}'; }
root=$(docker info -f '{{.DockerRootDir}}' 2>/dev/null)
[ -d "$root" ] || root=/
short=''
for folder in "$root" "$backups"; do
  got=$(free_gb "$folder")
  [ -z "$got" ] || [ "$got" -ge "$min_gb" ] || short=$got
done
[ -z "$short" ] && ok "at least $min_gb GB free for Docker and the backups" ||
  bad "only $short GB free; it needs $min_gb" "free some space before going on"

exit $failed
