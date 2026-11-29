"""Who is calling. Development only for now: `X-Dev-User: owner|partner|flatmate|guest` picks one
of the seeded fake users, honoured only when YETI_ENV=development and YETI_DEV_LOGIN=true. Anywhere
else sign-in answers "not set up yet" until Authentik OIDC is built. Every route that needs a person
depends on `current_user`, and every owner-only route on `require_owner`, so those are the places
to swap."""

from dataclasses import dataclass
from typing import Annotated, Protocol
from uuid import UUID

from fastapi import Depends, Header, HTTPException, Request

ROLES = ("owner", "partner", "flatmate", "guest")


@dataclass(frozen=True)
class User:
    id: UUID
    display_name: str
    role: str


class UserStore(Protocol):
    async def add_missing(self, users: list[User]) -> None: ...
    async def by_role(self, role: str) -> User | None: ...
    async def all(self) -> list[User]: ...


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
