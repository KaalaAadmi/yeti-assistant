"""The callers of the smoke run. `client.py <who>` runs from a container placed where `who` would
be; each line it prints is a check, and it exits non-zero if one failed."""

import http.client
import json
import os
import ssl
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

HOST = "yeti.example.test"
failed = []


def call(path, method="GET", token=None, body=None, headers=None, to=None):
    """The path goes on the wire exactly as written: nothing here tidies `..` or `//` away."""
    if to:
        conn = http.client.HTTPConnection(*to, timeout=20)
    else:
        context = ssl._create_unverified_context()  # Caddy's throwaway certificate
        conn = http.client.HTTPSConnection(HOST, 443, context=context, timeout=20)
    headers = dict(headers or {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        headers["Content-Type"] = "application/json"
    conn.request(method, path, None if body is None else json.dumps(body), headers)
    got = conn.getresponse()
    return got.status, dict((k.lower(), v) for k, v in got.getheaders()), got.read().decode()


def check(what, ok, got=""):
    print(("ok    " if ok else "FAIL  ") + what + ("" if ok else f"  -> {got}"), flush=True)
    if not ok:
        failed.append(what)


token, secret = os.environ.get("TOKEN"), os.environ.get("SERVICE_TOKEN")
bot = {"X-Discord-User-Id": "1", "Authorization": f"Bearer {secret}"}
who = sys.argv[1]
core = os.environ.get("CORE_HOST", "yeti-box")  # from `db` only the service name resolves

if who == "tailnet":
    status, headers, page = call("/")
    check("the web app serves a page to the tailnet", status == 200 and "<html" in page, status)
    csp = headers.get("content-security-policy", "")
    check("its policy lets it call only its own origin and the issuer", "connect-src 'self'" in csp, csp)
    status, _, got = call("/v1/me", token=token)
    check("the owner signs in from Tailscale with the test issuer's token", status == 200, got)
    status, _, got = call("/v1/people", token=token)
    check("the owner's screens answer Tailscale", status == 200, f"{status} {got}")
    due = (datetime.now(timezone.utc) + timedelta(seconds=45)).isoformat()
    body = {"text": "smoke reminder", "when": due}
    status, _, got = call("/v1/reminders", "POST", token, body)
    check("a reminder is set for after the worker restarts", status == 201, got)
elif who == "seed":
    status, _, got = call("/v1/notes", "POST", token, {"body": "smoke note: the key is under the pot"})
    check("a note is written", status == 201, got)
    due = (datetime.now(timezone.utc) + timedelta(seconds=150)).isoformat()
    status, _, got = call("/v1/reminders", "POST", token, {"text": "restored reminder", "when": due})
    check("a reminder is set for after the restore", status == 201, got)
elif who == "restored":
    _, _, got = call("/v1/notes", token=token)
    check("the note came back", "under the pot" in got, got)
    _, _, got = call("/v1/people", token=token)
    check("the people came back", "Smoke Flatmate" in got, got)
    texts = sorted(r["text"] for r in json.loads(call("/v1/reminders", token=token)[2]))
    check("both reminders came back", texts == ["restored reminder", "smoke reminder"], texts)
elif who == "reminder":
    mine = [r for r in json.loads(call("/v1/reminders", token=token)[2]) if r["text"] == "smoke reminder"]
    check("the reminder was delivered", [r["status"] for r in mine] == ["delivered"], mine)
elif who == "tunnel":
    status, _, got = call("/v1/people", token=token)
    check("the owner's screens don't answer through the tunnel", status in (403, 404), status)
    status, _, got = call("/v1/me", token=token)
    check("the household's routes do", status == 200, f"{status} {got}")
    for path in ("/join", "/auth?code=c&state=s", "/connect/google", "/export"):
        status, _, _ = call(path)
        check(f"the tunnel flow's page {path.split('?')[0]} is served", status == 200, status)
    status, _, got = call("/v1/auth/config")
    check("the pages can ask how to sign in", status == 200, f"{status} {got}")
    for back in ("error=access_denied&state=s", "code=c&state=s"):
        status, headers, _ = call(f"/v1/connect/google/callback?{back}")
        to = urlsplit(headers.get("location", ""))
        check(f"Google's callback ({back.split('=')[0]}) sends the browser to a page",
              status == 303 and to.path == "/connect/google", f"{status} {to.path}")  # fmt: skip
        status, _, _ = call(to.path)
        check("and the tunnel serves that page", status == 200, status)
    for path in ("/", "/people", "/system", "/healthz", "/docs", "/openapi.json"):
        status, _, _ = call(path)
        check(f"{path} is not there through the tunnel", status == 404, status)
    for path in (
        "/_next/static/../../people", "/_next/static/%2e%2e/%2e%2e/people",
        "/_next/static/..%2f..%2fpeople", "/_next/static/%2e%2e%2f%2e%2e%2fpeople",
        "//people", "/join/../people", "/join/..%2fpeople", "/v1/%2e%2e/people",
        "/v1/..%2fpeople", "/v1/../people",
    ):  # fmt: skip
        status, headers, page = call(path)
        if status in (301, 302, 307, 308):
            status, headers, page = call(headers["location"])
        check(f"{path} does not reach a page the tunnel isn't for", status != 200, status)
    status, _, got = call("/v1/discord/members", headers=bot)
    check("a box route is refused through Caddy, even with the bot's token", status in (403, 404), status)
elif who in ("bot", "neighbour"):
    status, _, got = call("/v1/discord/members", headers=bot, to=(core, 8000))
    if who == "bot":
        check("a box route answers the listed bot address", status == 200, f"{status} {got}")
    else:
        check("a box route refuses a container that isn't listed", status in (403, 404), status)
        forged = bot | {"X-Forwarded-For": "100.100.0.5"}
        status, _, _ = call("/v1/people", token=token, headers=forged, to=(core, 8000))
        check("a neighbour can't claim to be on Tailscale", status in (403, 404), status)
        status, _, _ = call("/healthz", to=(core, 8000))
        check("health refuses a neighbour", status in (403, 404), status)
        try:
            call("/", to=("yeti-valkey", 6379))
            check("Valkey is out of a neighbour's reach", False, "connected")
        except OSError:
            check("Valkey is out of a neighbour's reach", True)

sys.exit(1 if failed else 0)
