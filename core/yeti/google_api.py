"""The Google Calendar routes: connect, pick calendars, disconnect.

`start`, `finish` and the rest are the signed-in person's own. `callback` is where Google sends the
browser back, with no sign-in header, so it links nothing: it hands `code` and `state` to a page of
the web app, which calls `finish` signed in (Q92).
"""

from typing import Annotated, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from yeti.auth import User
from yeti.connectors.base import ConnectorError
from yeti.connectors.google import BadState, NeedsReconnect, NotConfigured
from yeti.mornings_api import member


class StartOut(BaseModel):
    url: str


class CalendarOut(BaseModel):
    id: str
    summary: str
    ticked: bool


class ConnectionOut(BaseModel):
    configured: bool
    connected: bool
    needs_reconnect: bool
    unreachable: bool = False
    calendars: list[CalendarOut] = []


class FinishIn(BaseModel):
    state: str = Field(max_length=200)
    code: str = Field(max_length=2000)


class TicksIn(BaseModel):
    ids: list[str] = Field(max_length=250)


def make_router(app) -> APIRouter:
    r = APIRouter()
    st = app.state

    def google():
        if not st.google.configured():
            raise HTTPException(404, "Google Calendar isn't set up on this server")
        return st.google

    @r.get("/v1/connect/google")
    async def connection(user: Annotated[User, Depends(member)]) -> ConnectionOut:
        status = await st.google.status(user.id)
        out = ConnectionOut(**status)
        if out.connected:
            try:
                out.calendars = [CalendarOut(**c) for c in await st.google.calendars(user.id)]
            except NeedsReconnect:
                out.connected, out.needs_reconnect = False, True
            except ConnectorError:
                out.unreachable = True
        return out

    @r.get("/v1/connect/google/start")
    async def start(
        user: Annotated[User, Depends(member)], surface: Literal["web", "app"] = "web"
    ) -> StartOut:
        return StartOut(url=await google().start(user.id, surface))

    @r.get("/v1/connect/google/callback", include_in_schema=False)
    async def callback(
        state: Annotated[str, Query()] = "",
        code: Annotated[str, Query()] = "",
        error: Annotated[str, Query()] = "",
    ) -> RedirectResponse:
        """Links nothing: whoever's browser this is has not signed in here. It passes `code` and
        `state` to a page of the web app, after the `#` so no server logs them."""
        web = st.settings.webauthn_origin.rstrip("/")
        if error or not code:  # the person pressed Cancel at Google
            to = await st.google.surface_of(state)  # read before the state is used up
            await st.google.bus.take(f"google:state:{state}")
            if to == "app":  # this browser has no way back by itself: the page offers one
                return RedirectResponse(f"{web}/connect/google#cancelled=1&to=app", status_code=303)
            return RedirectResponse(f"{web}/?google=cancelled", status_code=303)
        rest = {"state": state, "code": code, "to": await st.google.surface_of(state)}
        return RedirectResponse(f"{web}/connect/google#{urlencode(rest)}", status_code=303)

    @r.post("/v1/connect/google/finish", status_code=204)
    async def finish(body: FinishIn, user: Annotated[User, Depends(member)]) -> Response:
        """Only the person who pressed Connect can finish it. The state is used up either way."""
        try:
            await google().finish(body.code, body.state, signed_in=user.id)
        except (BadState, NeedsReconnect) as err:
            raise HTTPException(400, str(err)) from None
        except NotConfigured:
            raise HTTPException(404, "Google Calendar isn't set up on this server") from None
        except ConnectorError as err:
            raise HTTPException(502, str(err)) from None
        return Response(status_code=204)

    @r.patch("/v1/connect/google/calendars")
    async def tick(body: TicksIn, user: Annotated[User, Depends(member)]) -> list[CalendarOut]:
        try:
            return [CalendarOut(**c) for c in await google().tick(user.id, body.ids)]
        except NeedsReconnect:
            raise HTTPException(409, "Google Calendar needs reconnecting") from None
        except ConnectorError as err:
            raise HTTPException(502, str(err)) from None

    @r.delete("/v1/connect/google", status_code=204)
    async def disconnect(user: Annotated[User, Depends(member)]) -> Response:
        try:
            await st.google.disconnect(user.id)
        except ConnectorError as err:
            raise HTTPException(502, str(err)) from None
        return Response(status_code=204)

    return r
