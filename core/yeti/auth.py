"""Who is calling. Every route that needs a person depends on `current_user`, and every owner-only
route on `require_owner`.

The apps send an Authentik access token; the person is whoever its `sub` is bound to
(`users.authentik_sub`). A token for nobody is refused: there is no sign-up, except the first
owner and an invite (`/v1/join`). In development only, `X-Dev-User: owner|partner|flatmate|guest`
picks one of the seeded fake users (YETI_ENV=development and YETI_DEV_LOGIN=true). A request that
sends a token is judged by the token alone.

The Discord bot (`chat_caller`): its service token plus `X-Discord-User-Id`, for chat and triage
only. A Discord account that is not linked to a person is a guest, who has no `users` row.
"""

import hmac
import logging
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Annotated, Protocol
from uuid import UUID

from fastapi import Depends, Header, HTTPException, Request

from yeti.net import client_ip, is_tailscale
from yeti.oidc import BadToken, Claims, IssuerDown

log = logging.getLogger("yeti.signin")

ROLES = ("owner", "partner", "flatmate", "guest")
PERSONALITIES = ("composed", "tired")


@dataclass(frozen=True)
class User:
    id: UUID | None  # None: a guest from Discord, not in the users table
    display_name: str
    role: str
    personality: str = "composed"
    address: str | None = None  # how they want to be addressed; None means their first name
    discord_id: str | None = None  # None: not linked (Arnav's comes from DISCORD_OWNER_ID)

    @property
    def called(self) -> str:
        return self.address or self.display_name.split()[0]


@dataclass(frozen=True)
class Account:
    """The person a `sub` is bound to. `removed_at`: moving out, so refused all but their export."""

    user: User
    removed_at: datetime | None = None


class UserStore(Protocol):
    async def by_sub(self, sub: str) -> Account | None: ...
    async def has_owner(self) -> bool: ...
    async def claim_owner(
        self, sub: str, email: str, name: str, personality: str
    ) -> User | None: ...
    async def add_missing(self, users: list[User]) -> None: ...
    async def by_role(self, role: str) -> User | None: ...
    async def by_discord_id(self, discord_id: str) -> User | None: ...
    async def by_id(self, user_id: UUID) -> User | None: ...
    async def all(self) -> list[User]: ...
    async def set_discord(self, user_id: UUID, discord_id: str | None) -> None: ...


def not_in_the_house(why: str) -> HTTPException:
    """401 for a good token whose person may not come in. Only its own holder can read `why`
    ("unknown" or "removed"), so the apps don't ask them to sign in again for ever."""
    return HTTPException(401, "Sign in first", headers={"X-YETI-Account": why})


def _refused(request: Request) -> HTTPException:
    st = request.app.state
    if st.verifier is None and not st.settings.dev_login_enabled:
        return HTTPException(501, "Sign-in is not set up yet")
    return HTTPException(401, "Sign in first")


async def token_claims(request: Request) -> Claims:
    """What the request's access token proves, whoever it belongs to. Nobody is made here."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    verifier = request.app.state.verifier
    if verifier is None or scheme.lower() != "bearer" or not token:
        raise _refused(request)
    try:
        return await verifier.verify(token.strip())
    except BadToken:
        raise HTTPException(401, "Sign in first") from None
    except IssuerDown:
        raise HTTPException(503, "Sign-in can't be checked right now") from None


async def _first_owner(request: Request, claims: Claims) -> User | None:
    """While there is no owner: a verified `YETI_OWNER_EMAIL`, from a Tailscale address."""
    st = request.app.state
    users: UserStore = st.users
    if await users.has_owner():
        return None
    wanted = (st.settings.yeti_owner_email or "").strip().casefold()
    given = (claims.email or "").casefold()
    why = None
    if not wanted:
        why = "YETI_OWNER_EMAIL is not set"
    elif not claims.email_verified:
        why = "Authentik does not mark the email verified"
    elif given != wanted:
        why = "the email is not YETI_OWNER_EMAIL"
    elif not is_tailscale(client_ip(request, st.settings.yeti_trusted_proxy)):
        why = "the request is not from a Tailscale address"
    if why:
        log.warning("Sign-in by nobody known, and not made the first owner: %s", why)
        return None
    name = (claims.name or given.split("@")[0]).strip()[:80] or "Owner"
    user = await users.claim_owner(
        claims.sub, claims.email, name, st.settings.yeti_personality_default
    )
    if user:
        await st.link_owner()
    return user


async def _signed_in(request: Request) -> User:
    claims = await token_claims(request)
    request.state.claims = claims
    account = await request.app.state.users.by_sub(claims.sub)
    if account and account.removed_at:
        raise not_in_the_house("removed")
    user = account.user if account else await _first_owner(request, claims)
    if user is None:
        raise not_in_the_house("unknown")
    return user


async def current_user(
    request: Request, x_dev_user: Annotated[str | None, Header()] = None
) -> User:
    if "authorization" in request.headers:
        return await _signed_in(request)  # a token is judged alone, never beside X-Dev-User
    user = None
    if request.app.state.settings.dev_login_enabled and x_dev_user in ROLES:
        # ponytail: the dev handle is the role. Dev seeds exactly one user per role.
        user = await request.app.state.users.by_role(x_dev_user)
    if user is None:
        raise _refused(request)
    return user


def require_owner(user: Annotated[User, Depends(current_user)]) -> None:
    if user.role != "owner":
        raise HTTPException(403, "Owner only")


GUEST = User(None, "Guest", "guest")


@dataclass(frozen=True)
class Caller:
    user: User
    channel: str  # a value the conversations table allows


def _service_token_ok(request: Request, authorization: str | None) -> bool:
    expected = request.app.state.settings.yeti_discord_service_token
    given = (authorization or "").removeprefix("Bearer ")
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


async def discord_caller(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
    x_discord_user_id: Annotated[str | None, Header()] = None,
) -> Caller:
    """Only the bot's service token gets in. It names who it speaks for."""
    if not _service_token_ok(request, authorization) or not x_discord_user_id:
        raise HTTPException(401, "Sign in first")
    s = request.app.state.settings
    users: UserStore = request.app.state.users
    if x_discord_user_id == s.discord_owner_id:
        user = await users.by_role("owner")  # the owner's Discord id is a setting, not a column
    else:
        user = await users.by_discord_id(x_discord_user_id)
    # a guest has no row, so no choice of their own: they get the house style
    return Caller(user or replace(GUEST, personality=s.yeti_personality_default), "discord")


async def chat_caller(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
    x_discord_user_id: Annotated[str | None, Header()] = None,
    x_dev_user: Annotated[str | None, Header()] = None,
) -> Caller:
    # the bot names who it speaks for; an app's token never does
    if x_discord_user_id is not None:
        return await discord_caller(request, authorization, x_discord_user_id)
    return Caller(await current_user(request, x_dev_user), "web")
