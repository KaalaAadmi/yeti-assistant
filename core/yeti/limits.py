"""How often anyone may call, in production: 120 a minute a person, chat included, and 10 a minute
an address for anything unsigned. Counted in Valkey, in windows of a minute.

"Signed" means verified here: an access token Authentik signed (current, or expired under 10
minutes ago), or the bot's or Home Assistant's secret. A person is one count however they call.
Pictures have their own count, because a wardrobe asks for one per item at once (Q95)."""

import asyncio
import hmac
import logging
from ipaddress import IPv6Address, ip_network
from urllib.parse import parse_qs

from starlette.exceptions import HTTPException
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse

from yeti.net import address_of, client_ip, from_box, is_tailscale

log = logging.getLogger("yeti.limits")

EXPIRED_GRACE = 600  # seconds an expired, signed token still counts as its person (Q104)

PERSON, BULK, UNSIGNED = 120, 600, 10  # BULK: pictures, and the bot speaking for nobody
WINDOW = 60
WAIT = 1.0  # seconds Valkey may take before it counts as down
PICTURE_ROUTES = frozenset(
    {
        "GET /v1/media/poster",
        "GET /v1/wardrobe/items/{item_id}/photo",
        "GET /v1/wardrobe/collages/{file}",
    }
)


def _same(given: str, secret: str | None) -> bool:
    return bool(secret) and hmac.compare_digest(given.encode(), secret.encode())


async def _person(conn: HTTPConnection) -> str | None:
    """Who is verifiably calling, or None for unsigned."""
    st = conn.app.state
    given = conn.headers.get("authorization", "")
    scheme, _, token = given.partition(" ")
    bearer = given.removeprefix("Bearer ")
    if _same(bearer, st.settings.yeti_discord_service_token):
        discord = conn.headers.get("x-discord-user-id")
        if not discord:
            return "bot"
        if discord == st.settings.discord_owner_id:
            user = await st.users.by_role("owner")
        else:
            user = await st.users.by_discord_id(discord)
        return f"user:{user.id}" if user else f"discord:{discord[:32]}"
    if _same(bearer, st.settings.ha_webhook_secret):
        return "ha"
    if scheme.lower() != "bearer" or not token or st.verifier is None:
        return None
    try:
        # just expired is still its person's: counted as theirs, and auth answers 401 (Q104)
        claims = await st.verifier.verify(token.strip(), leeway=EXPIRED_GRACE)
    except Exception:  # boundary: a bad token, or keys that can't be read, is unsigned
        return None
    account = await st.users.by_sub(claims.sub)
    return f"user:{account.user.id}" if account else f"sub:{claims.sub}"


async def _ticket_holder(conn: HTTPConnection) -> str | None:
    """The person behind a socket's ticket. Only looked at: the socket still has to use it."""
    ticket = parse_qs(conn.scope.get("query_string", b"").decode("latin-1")).get("ticket")
    if not ticket:
        return None
    try:
        raw = await asyncio.wait_for(conn.app.state.bus.get(f"ticket:{ticket[0]}"), WAIT)
    except Exception:  # boundary: Valkey down
        return None
    return f"user:{raw.partition(' ')[0]}" if raw else None


def _address_key(conn: HTTPConnection) -> str:
    s = conn.app.state.settings
    address = client_ip(conn, s.yeti_trusted_proxy)
    # everyone outside arrives from cloudflared, and only there is Cloudflare's header believed
    if address and address == s.yeti_tunnel_address:
        address = address_of(conn.headers.get("cf-connecting-ip", "")) or address
    if isinstance(address, IPv6Address) and not is_tailscale(address):
        # one visitor holds a whole /64 and could take a new address for every guess
        return f"net:{ip_network((address, 64), strict=False)}"
    return f"address:{address}"


async def refusal(conn: HTTPConnection, route: str | None) -> JSONResponse | None:
    """None to let the call through."""
    # the container's own healthcheck: a slow or absent Valkey must not mark core unhealthy
    if route == "GET /healthz" and conn.client and address_of(conn.client.host).is_loopback:
        if from_box(conn, conn.app.state.settings.yeti_trusted_proxy, []):
            return None
    socket = conn.scope["type"] == "websocket"
    person = await (_ticket_holder(conn) if socket else _person(conn))
    if person is None:
        key, limit = _address_key(conn), UNSIGNED
    elif route in PICTURE_ROUTES:
        key, limit = f"pictures:{person}", BULK
    else:  # the outbox acks each message it claimed: a backlog after an outage is many calls
        key, limit = person, BULK if person == "bot" else PERSON
    try:
        count, left = await asyncio.wait_for(conn.app.state.bus.hit(f"rate:{key}", WINDOW), WAIT)
    except Exception as err:  # boundary: shut to strangers, open to the household
        log.warning("Rate limit off, Valkey can't be reached: %s", type(err).__name__)
        if person:
            return None
        return JSONResponse(
            {"detail": "Try again shortly."}, 503, headers={"Retry-After": str(WINDOW)}
        )
    if count <= limit:
        return None
    return JSONResponse(
        {"detail": "Too many requests. Wait a moment and try again."},
        429,
        headers={"Retry-After": str(max(1, left))},
    )


MAX_BODY = 1024 * 1024  # the largest real upload is a voice note, about 600 kB


class BodyCap:
    """Core reads a JSON body whole, before it asks who sent it, so one unsigned request could fill
    its memory. Counted as it arrives: `Content-Length` is not trusted."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        seen = 0

        async def counted():
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            if seen > MAX_BODY:
                raise HTTPException(413, "That is too big.")
            return message

        await self.app(scope, counted, send)
