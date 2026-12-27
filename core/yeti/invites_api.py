"""Invites (Arnav only). Asking makes an approval; approving makes the invite; the link is made
when he asks to see it, and only its hash is kept. A person exists only once the link is used.

The sign-in itself is Authentik's. Joining binds the signed-in account to the invited person."""

import asyncio
import base64
import hashlib
import io
import logging
import secrets
from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

import segno
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints, field_validator

from yeti import policy
from yeti.auth import User, current_user, require_owner, token_claims
from yeti.connectors.base import NeedsApproval, Refused, Risk, ToolResult
from yeti.policy import Call
from yeti.removal import export_link
from yeti.schemas import Area, PersonOut

log = logging.getLogger("yeti.people")
LASTS = timedelta(hours=24)
NO_LINK = "That invite link doesn't work. Ask Arnav for a new one."
CLOSED = "That invite has already been used, cancelled or expired."


class InviteIn(BaseModel):
    display_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
    ]
    role: Literal["partner", "flatmate", "guest"]
    grants: list[Area] = []

    @field_validator("grants")
    @classmethod
    def once_each(cls, grants: list[str]) -> list[str]:
        return list(dict.fromkeys(grants))  # one row each, or the join fails on the primary key


class InviteOut(BaseModel):
    id: UUID
    display_name: str
    role: str
    grants: list[str]
    expires_at: datetime


class Asked(BaseModel):
    approval_id: UUID


class InviteLink(BaseModel):
    url: str
    qr: str  # a PNG data URI, so both apps draw it as an ordinary image


class JoinIn(BaseModel):
    token: Annotated[str, Field(min_length=1, max_length=100)]


class Joined(BaseModel):
    display_name: str
    role: str


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def qr_of(text: str) -> str:
    png = io.BytesIO()
    segno.make(text, error="m").save(png, kind="png", scale=6, border=2)
    return "data:image/png;base64," + base64.b64encode(png.getvalue()).decode()


async def create_invite(app, given: dict) -> ToolResult:
    """Run by the executor, after his approval."""
    await app.state.access.add_invite(
        given["display_name"],
        given["role"],
        given["grants"],
        app.state.clock() + LASTS,
        UUID(given["user_id"]),
    )
    return ToolResult(f"Invite ready for {given['display_name']}. It lasts 24 hours.", False)


async def cancel_invite(app, given: dict) -> ToolResult:
    if not await app.state.access.cancel_invite(UUID(given["invite_id"]), app.state.clock()):
        raise Refused(CLOSED)
    return ToolResult(f"Invite for {given['display_name']} cancelled.", False)


async def ask(app, user: User, tool: str, summary: str, given: dict) -> Asked:
    """Every change to who is in the house waits for his approval, on his device (Q70)."""
    st = app.state
    call = Call("people", tool, given)
    verdict = policy.decide(user, call, Risk.SENSITIVE)
    action = {"server": call.server, "tool": tool, "input": given}
    need = NeedsApproval(summary, action)
    approval = await st.approvals.request(user, user, verdict.category, None, need)
    await st.access.log_call(
        None, call, Risk.SENSITIVE, "pending_approval", summary, 0, approval.id
    )
    return Asked(approval_id=approval.id)


async def changeable(app, person_id: UUID) -> dict:
    """Checked when it is asked and again when it runs: an approval can be a day old."""
    found = await app.state.access.person(person_id)
    if found is None:
        raise Refused("That person is no longer here.")
    if found["role"] == "owner":
        raise Refused("The owner can't be changed or removed here.")
    return found


# one at a time, or two approvals both pass the check before either writes.
# shortcut: within one core process; a second process would need it in the UPDATE itself
_changing = asyncio.Lock()


async def change_person(app, given: dict) -> ToolResult:
    person_id = UUID(given["person_id"])
    async with _changing:
        found = await changeable(app, person_id)
        # a card asked before versions were stored has none, and is refused with the rest
        if given.get("version") != PersonOut(**found).version:
            raise Refused(
                f"{found['display_name']} changed since this was asked, so nothing was changed."
                " Ask again."
            )
        grants = None
        if given["add"] or given["remove"]:
            grants = sorted((set(found["grants"]) - set(given["remove"])) | set(given["add"]))
        by = UUID(given["user_id"])
        await app.state.access.update_person(person_id, given["fields"], grants, by)
    return ToolResult(f"Changed {found['display_name']}.", False)


async def remove_person(app, given: dict) -> ToolResult:
    person_id = UUID(given["person_id"])
    found = await changeable(app, person_id)
    await app.state.access.remove_person(person_id)
    link = export_link(app.state.settings.yeti_web_url)
    log.info("Removed a person; their export is at %s", link)  # no name in the log
    name = found["display_name"]
    # Q78: YETI has no admin access to Authentik, so the account is the owner's to disable
    return ToolResult(
        f"{name} is removed. Their data is deleted in 7 days. "
        "Then, or once they have their export, disable their Authentik account.",
        False,
    )


async def restore_person(app, given: dict) -> ToolResult:
    if not await app.state.access.restore_person(UUID(given["person_id"])):
        raise Refused(
            "There's nothing to undo: they're already back, or their data has been deleted."
        )
    return ToolResult(f"{given['display_name']} is back.", False)


def make_router(app) -> APIRouter:
    router = APIRouter()
    st = app.state
    Owner = Annotated[User, Depends(current_user)]
    owner_only = [Depends(require_owner)]
    base = "/v1/people/invites"

    async def open_invite(invite_id: UUID) -> dict:
        rows = await st.access.open_invites(st.clock())
        if found := next((r for r in rows if r["id"] == invite_id), None):
            return found
        raise HTTPException(404, CLOSED)

    @router.get(base, dependencies=owner_only)
    async def invites() -> list[InviteOut]:
        return [InviteOut(**r) for r in await st.access.open_invites(st.clock())]

    @router.post(base, dependencies=owner_only)
    async def invite(body: InviteIn, user: Owner) -> Asked:
        can = ", ".join(g.replace("_", " ") for g in body.grants)
        summary = f"Invite {body.display_name} as {body.role}"
        summary += f" (can approve: {can})" if can else ""
        given = body.model_dump() | {"user_id": str(user.id)}
        return await ask(app, user, "create_invite", summary, given)

    @router.delete(f"{base}/{{invite_id}}", dependencies=owner_only)
    async def cancel(invite_id: UUID, user: Owner) -> Asked:
        name = (await open_invite(invite_id))["display_name"]
        given = {"invite_id": str(invite_id), "display_name": name}
        return await ask(app, user, "cancel_invite", f"Cancel the invite for {name}", given)

    @router.post(f"{base}/{{invite_id}}/link", dependencies=owner_only)
    async def link(invite_id: UUID) -> InviteLink:
        token = secrets.token_urlsafe(32)
        if not await st.access.set_invite_token(invite_id, digest(token), st.clock()):
            raise HTTPException(404, CLOSED)
        # after `#`, so no server or proxy ever sees it
        url = f"{str(st.settings.yeti_web_url).rstrip('/')}/join#{token}"
        return InviteLink(url=url, qr=qr_of(url))

    @router.post("/v1/join")
    async def join(body: JoinIn, request: Request) -> Joined:
        """The invite link's token says who is joining; the Authentik access token says which
        account. Every refusal of a link reads the same. Never makes anyone the owner. Only the
        dev login may join with no account."""
        claims = None
        if "authorization" in request.headers or not st.settings.dev_login_enabled:
            claims = await token_claims(request)
            account = await st.users.by_sub(claims.sub)
            if account and account.removed_at:
                raise HTTPException(401, "Sign in first")
        got = await st.access.redeem_invite(
            digest(body.token),
            st.settings.yeti_personality_default,
            st.clock(),
            sub=claims.sub if claims else None,
            email=claims.email if claims and claims.email_verified else None,
        )
        if got is None:
            raise HTTPException(404, NO_LINK)
        return Joined(**got)

    return router
