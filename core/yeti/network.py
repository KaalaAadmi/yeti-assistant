"""Who may reach which route from where, in production. The lists are here and nowhere else.

A route is on exactly one of them. One that is on none is refused from everywhere but Tailscale,
so a new route stays shut until it is listed. A test walks the whole route table against these.

- `TAILSCALE_ONLY`: Tailscale addresses only (Arnav's screens).
- `TUNNEL`: the household's routes, from anywhere.
- `BOX`: the Discord bot and Home Assistant, which call core directly from the box: only core's
  loopback and `YETI_BOX_CALLERS`, never through Caddy or the tunnel. Each still wants its secret.
- `TAILSCALE_OR_BOX`: health and metrics, which Prometheus on the box reads directly.
"""

from fastapi.routing import iter_route_contexts
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse
from starlette.routing import Match
from starlette.websockets import WebSocket

from yeti import limits
from yeti.net import from_box, from_tailscale
from yeti.reach import from_tailnet


def _routes(text: str) -> frozenset[str]:
    return frozenset(" ".join(line.split()) for line in text.strip().splitlines())


# Named by the spec and not written yet: listed, so they are born shut.
NOT_BUILT_YET = _routes("""
    GET /metrics
    GET /v1/budget
""")

TAILSCALE_OR_BOX = _routes("""
    GET /healthz
    GET /metrics
""")

TAILSCALE_ONLY = _routes("""
    GET /v1/budget
    GET /openapi.json
    GET /docs
    GET /docs/oauth2-redirect
    GET /redoc
    POST /v1/dev/sign-in
    GET /v1/dev/users
    POST /v1/dev/zone
    POST /v1/dev/routines/{name}/run
    GET /v1/people
    POST /v1/people
    PATCH /v1/people/{person_id}
    DELETE /v1/people/{person_id}
    DELETE /v1/people/{person_id}/discord
    GET /v1/people/removed
    POST /v1/people/{person_id}/restore
    GET /v1/people/discord-blocks
    DELETE /v1/people/discord-blocks/{discord_id}
    GET /v1/people/invites
    POST /v1/people/invites
    DELETE /v1/people/invites/{invite_id}
    POST /v1/people/invites/{invite_id}/link
    GET /v1/services
    GET /v1/system
    POST /v1/system/timetable/refresh
    GET /v1/usage
    GET /v1/media/space
    GET /v1/health/connectors
    POST /v1/admin/credentials/reload
    GET /v1/proposals
    POST /v1/proposals/{proposal_id}/decision
    PATCH /v1/home/rooms/{room_id}
    GET /v1/wardrobe
    POST /v1/wardrobe/sync
    PATCH /v1/wardrobe/items/{item_id}
    POST /v1/wardrobe/items/{item_id}/resolve
    GET /v1/wardrobe/items/{item_id}/photo
    GET /v1/wardrobe/collages/{file}
    POST /v1/wardrobe/outfits
    POST /v1/wardrobe/outfits/{set_id}/another
    POST /v1/wardrobe/worn
    GET /v1/wardrobe/history
    POST /v1/wardrobe/buy-checks/{check_id}/second-opinion
    POST /v1/wardrobe/buy-checks/{check_id}/decision
    PATCH /v1/wardrobe/settings
""")

TUNNEL = _routes("""
    GET /v1/auth/config
    POST /v1/join
    GET /v1/export
    GET /v1/me
    PATCH /v1/me/settings
    DELETE /v1/me/discord
    POST /v1/chat
    POST /v1/events/ticket
    WS /v1/events
    GET /v1/requests/{request_id}
    GET /v1/discord/link-requests
    GET /v1/discord/link-requests/{request_id}/challenge
    GET /v1/discord/link-requests/{request_id}/device-challenge
    POST /v1/discord/link-requests/{request_id}/decision
    GET /v1/conversations
    GET /v1/conversations/{conversation_id}
    GET /v1/history
    GET /v1/approvals
    GET /v1/approvals/{approval_id}/challenge
    GET /v1/approvals/{approval_id}/device-challenge
    POST /v1/approvals/{approval_id}/decision
    GET /v1/passkeys
    DELETE /v1/passkeys/{device_id}
    POST /v1/passkeys/options
    POST /v1/passkeys
    GET /v1/devices
    POST /v1/devices
    POST /v1/devices/approval-key
    DELETE /v1/devices/{device_id}
    PUT /v1/devices/{device_id}/push-token
    DELETE /v1/devices/{device_id}/push-token
    POST /v1/notices/{notice_id}/actions/{action}
    GET /v1/notices/settings
    PUT /v1/notices/settings
    PATCH /v1/notices/settings
    POST /v1/notices/test
    GET /v1/location/shares
    POST /v1/location/shares
    DELETE /v1/location/shares/{viewer_id}
    GET /v1/location/people
    GET /v1/reminders
    POST /v1/reminders
    PATCH /v1/reminders/{reminder_id}
    DELETE /v1/reminders/{reminder_id}
    GET /v1/timers
    POST /v1/timers
    DELETE /v1/timers/{timer_id}
    GET /v1/lists
    POST /v1/lists/{list_id}/items
    PATCH /v1/lists/items/{item_id}
    DELETE /v1/lists/items/{item_id}
    GET /v1/home/people
    GET /v1/home/rooms
    PUT /v1/home/rooms/{room_id}/access
    DELETE /v1/home/rooms/{room_id}/access/{person_id}
    POST /v1/home/actions
    GET /v1/home/routines
    POST /v1/home/routines
    PATCH /v1/home/routines/{routine_id}
    DELETE /v1/home/routines/{routine_id}
    POST /v1/home/routines/{routine_id}/run
    GET /v1/media/search
    GET /v1/media/poster
    POST /v1/media/requests
    GET /v1/media/requests
    GET /v1/media/downloads
    GET /v1/notes
    GET /v1/notes/{note_id}
    POST /v1/notes
    PATCH /v1/notes/{note_id}
    GET /v1/memories
    PATCH /v1/memories/{memory_id}
    DELETE /v1/memories/{memory_id}
    GET /v1/routines
    PATCH /v1/routines/{name}
    GET /v1/office-days
    PUT /v1/office-days/{day}
    GET /v1/today
    POST /v1/today/brief
    GET /v1/connect/google
    GET /v1/connect/google/start
    GET /v1/connect/google/callback
    POST /v1/connect/google/finish
    PATCH /v1/connect/google/calendars
    DELETE /v1/connect/google
    GET /v1/voice
    POST /v1/voice/transcribe
    POST /v1/voice/speak
""")

BOX = _routes("""
    POST /v1/discord/triage
    GET /v1/discord/linked
    POST /v1/discord/origin
    GET /v1/discord/members
    POST /v1/discord/link
    POST /v1/discord/unlink
    POST /v1/discord/office-day
    POST /v1/discord/buy-check
    GET /v1/discord/outbox
    POST /v1/discord/outbox/{outbox_id}/fail
    POST /v1/discord/outbox/{outbox_id}/ack
    POST /v1/webhooks/ha
    POST /v1/webhooks/ha/phone
""")


def route_of(app, scope) -> str | None:
    """ "METHOD /template" of the route the router will pick, or None."""
    socket = scope["type"] == "websocket"
    method = "WS" if socket else scope["method"]
    for context in iter_route_contexts(app.routes):
        if context.matches(scope)[0] is Match.FULL:
            return f"{method} {context.path}"
    return None


def allowed(conn: HTTPConnection, route: str | None) -> bool:
    s = conn.app.state.settings
    box = from_box(conn, s.yeti_trusted_proxy, s.yeti_box_callers)
    if "x-discord-user-id" in conn.headers:  # only the bot names who it speaks for
        return box and route in TUNNEL | BOX
    if route in BOX:
        return box
    if route in TAILSCALE_OR_BOX and box:
        return True
    return route in TUNNEL or from_tailscale(conn, s.yeti_trusted_proxy)


class NetworkRules:
    """Where from, then how often. ASGI, so the event socket goes through the same rules as a
    request, and a refused upload is never read."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        conn = HTTPConnection(scope)
        route = route_of(conn.app, scope)
        from_tailnet.set(from_tailscale(conn, conn.app.state.settings.yeti_trusted_proxy))
        if not allowed(conn, route):
            refused = JSONResponse({"detail": "Not Found"}, status_code=404)
        elif not (refused := await limits.refusal(conn, route)):
            return await self.app(scope, receive, send)
        if scope["type"] != "websocket":
            return await refused(scope, receive, send)
        if "websocket.http.response" in scope.get("extensions", {}):
            return await WebSocket(scope, receive, send).send_denial_response(refused)
        code = 4404 if refused.status_code == 404 else 1013  # not here, or try again later
        return await send({"type": "websocket.close", "code": code})
