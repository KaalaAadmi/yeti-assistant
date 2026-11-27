"""Who is calling. Development only for now: `X-Dev-User: owner|partner|flatmate|guest`, honoured
only when YETI_ENV=development and YETI_DEV_LOGIN=true. Real sign-in (Authentik) and the dev login
picker come with the permissions milestone; every owner-only route depends on `require_owner`, so
that is the one place to swap."""

from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request

ROLES = ("owner", "partner", "flatmate", "guest")


def current_role(request: Request, x_dev_user: Annotated[str | None, Header()] = None) -> str:
    if request.app.state.settings.dev_login_enabled and x_dev_user in ROLES:
        return x_dev_user
    raise HTTPException(401, "Sign in first")


def require_owner(role: Annotated[str, Depends(current_role)]) -> None:
    if role != "owner":
        raise HTTPException(403, "Owner only")
