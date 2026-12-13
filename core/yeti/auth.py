"""Who is calling. Two ways in.

The web app, development only for now: `X-Dev-User: owner|partner|flatmate|guest` picks one of the
seeded fake users, honoured only when YETI_ENV=development and YETI_DEV_LOGIN=true. Anywhere else
sign-in answers "not set up yet" until Authentik OIDC is built. Every route that needs a person
depends on `current_user`, and every owner-only route on `require_owner`, so those are the places
to swap.

The Discord bot (`chat_caller`): its service token plus `X-Discord-User-Id`, for chat and triage
only. A Discord account that is not linked to a person is a guest, who has no `users` row.
"""

import hmac
from dataclasses import dataclass, replace
from typing import Annotated, Protocol
from uuid import UUID

from fastapi import Depends, Header, HTTPException, Request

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


class UserStore(Protocol):
    async def add_missing(self, users: list[User]) -> None: ...
    async def by_role(self, role: str) -> User | None: ...
    async def by_discord_id(self, discord_id: str) -> User | None: ...
    async def by_id(self, user_id: UUID) -> User | None: ...
    async def all(self) -> list[User]: ...
    async def set_discord(self, user_id: UUID, discord_id: str | None) -> None: ...


async def current_user(
    request: Request, x_dev_user: Annotated[str | None, Header()] = None
) -> User:
    if not request.app.state.settings.dev_login_enabled:
        raise HTTPException(501, "Sign-in is not set up yet")
    # ponytail: the dev handle is the role. Dev seeds exactly one user per role.
    user = await request.app.state.users.by_role(x_dev_user) if x_dev_user in ROLES else None
    if user is None:
        raise HTTPException(401, "Sign in first")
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
    if authorization:
        return await discord_caller(request, authorization, x_discord_user_id)
    return Caller(await current_user(request, x_dev_user), "web")
