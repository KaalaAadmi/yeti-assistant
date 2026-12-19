#!/usr/bin/env bash
# Run from the root of yeti-assistant on the work laptop. It reads only; it changes nothing.
# It checks the last two sessions' claims against the repo itself, without trusting any report.
set -u

echo "== Branch and commits =="
git fetch -q origin
git branch --show-current
echo "-- on m12b-parity, not on main:"
git log --oneline origin/main..origin/m12b-parity 2>/dev/null | head -40
echo "-- uncommitted:"
git status --short | head -20

echo
echo "== Prompt 31 Part A =="
for f in docs/31-m12b-plan.md docs/31-m12b-start.md docs/30-close-m12.md; do
  if [ -f "$f" ]; then echo "present  $f"; else echo "MISSING  $f"; fi
done
echo "-- Q47 to Q49 answered?"
grep -nE '^4[789]\.' docs/QUESTIONS.md | grep -c ANSWERED | sed 's/^/answered: /'
echo "-- AGENTS.md has the end-to-end home-test rule?"
grep -c "end to end" AGENTS.md | sed 's/^/mentions: /'
echo "-- HOME-TESTS.md is one run (look for its three parts and a results block):"
grep -nE '^#+ .*(Part 1|Part 2|Part 3|Results)' docs/HOME-TESTS.md | head
echo "-- pnpm workspace added?"
ls pnpm-workspace.yaml pnpm-lock.yaml 2>/dev/null || echo "no pnpm files"

echo
echo "== Do the screens' routes exist in the REAL core? =="
cd core
uv run python - <<'EOF'
import re
from yeti.main import app
paths = app.openapi()["paths"]
norm = lambda p: re.sub(r"\{[^}]+\}", "{}", p)
real = {(m.upper(), norm(p)) for p, ops in paths.items() for m in ops}
claimed = """
GET /v1/today
PUT /v1/office-days/{day}
GET /v1/home/rooms
POST /v1/home/actions
GET /v1/lists
POST /v1/lists/{id}/items
PATCH /v1/lists/items/{id}
GET /v1/reminders
GET /v1/timers
DELETE /v1/timers/{id}
GET /v1/notes
GET /v1/notes/{id}
PUT /v1/notes/{id}
DELETE /v1/notes/{id}
GET /v1/memories
DELETE /v1/memories/{id}
GET /v1/media/requests
GET /v1/media/downloads
GET /v1/media/space
GET /v1/people
GET /v1/people/{id}
PATCH /v1/people/{id}
GET /v1/history
GET /v1/proposals
POST /v1/proposals/{id}/decision
GET /v1/health/connectors
GET /v1/discord/link-requests
POST /v1/discord/links
GET /v1/routines
PATCH /v1/routines/{name}
"""
missing = 0
for line in claimed.split("\n"):
    if not line.strip():
        continue
    m, p = line.split(" ", 1)
    ok = (m, norm(p)) in real
    missing += not ok
    print(("ok       " if ok else "MISSING  ") + line)
print(f"\n{missing} claimed routes are not in core.")
EOF
cd ..

echo
echo "== Do the screens call core through the typed client, or raw fetch? =="
grep -rnE "fetch\(|as never\)|as any" "apps/mobile/app/(app)" apps/mobile/src 2>/dev/null | grep -v router.push | head -20

echo
echo "== Screenshots committed for 12b =="
git log --name-only --format= origin/main..origin/m12b-parity -- docs/design/built 2>/dev/null | sort -u | head -30
