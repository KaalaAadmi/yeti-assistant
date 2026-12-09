"""The Google Calendar routes: connect, pick calendars, disconnect.

`start` and the rest are the signed-in person's own. `callback` is where Google sends the browser
back, so it has no sign-in header: the single-use `state` says whose sign-in it finishes. It never
shows a code or a token, it only sends the browser back to the web app with a word in the address.
"""

from typing import Annotated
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
    async def start(user: Annotated[User, Depends(member)]) -> StartOut:
        return StartOut(url=await google().start(user.id))

    @r.get("/v1/connect/google/callback", include_in_schema=False)
    async def callback(
        state: Annotated[str, Query()] = "",
        code: Annotated[str, Query()] = "",
        error: Annotated[str, Query()] = "",
    ) -> RedirectResponse:
        word = "connected"
        try:
            if error or not code:  # the person pressed Cancel at Google
                await st.google.bus.take(f"google:state:{state}")
                word = "cancelled"
            else:
                await google().finish(code, state)
        except (BadState, NotConfigured, NeedsReconnect, ConnectorError):
            word = "failed"
        back = st.settings.webauthn_origin.rstrip("/") + "/?" + urlencode({"google": word})
        return RedirectResponse(back, status_code=303)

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
