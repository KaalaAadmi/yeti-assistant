"""`/v1/home/routines`. (`/v1/routines` is the morning, night and evening settings.)"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from yeti.connectors.base import ConnectorError, Refused
from yeti.db import User
from yeti.home_routines import RoutineDef, describe
from yeti.mornings_api import member


class HomeRoutineOut(BaseModel):
    id: UUID
    definition: RoutineDef
    summary: str
    scope: str
    enabled: bool


class RoutineWaiting(BaseModel):
    approval_id: UUID
    routine_id: UUID
    summary: str
    expires_at: datetime


class HomeRoutinesOut(BaseModel):
    routines: list[HomeRoutineOut]
    waiting: list[RoutineWaiting]


class RoutineProposal(BaseModel):
    definition: RoutineDef
    routine_id: UUID | None = None  # set when changing one; the old version runs until approved


class RoutineAsked(BaseModel):
    approval_id: UUID
    own: bool  # the asker signs it now; else it waits for someone else
    expires_at: datetime


class RoutineRan(BaseModel):
    demo: bool  # it ran on the fake house


class RoutineSwitch(BaseModel):
    enabled: bool


def _out(r) -> HomeRoutineOut:
    d = RoutineDef.model_validate(r.definition)
    return HomeRoutineOut(
        id=r.id, definition=d, summary=describe(d), scope=r.scope, enabled=r.enabled
    )


def make_router(app) -> APIRouter:
    router = APIRouter()
    st = app.state

    async def mine(user: User, routine_id: UUID):
        r = await st.home_routines.mine(user, routine_id)
        if r is None:
            raise HTTPException(404, "No such routine")
        return r

    @router.get("/v1/home/routines")
    async def listing(user: Annotated[User, Depends(member)]) -> HomeRoutinesOut:
        waiting = await st.home_routines.waiting(user)
        return HomeRoutinesOut(
            routines=[_out(r) for r in await st.home_routines.store.of(user.id)],
            waiting=[
                RoutineWaiting(
                    approval_id=a.id,
                    routine_id=a.action["input"]["routine_id"],
                    summary=a.summary,
                    expires_at=a.expires_at,
                )
                for a in waiting
            ],
        )

    @router.post("/v1/home/routines", status_code=201)
    async def propose(
        body: RoutineProposal, user: Annotated[User, Depends(member)]
    ) -> RoutineAsked:
        if body.routine_id and not await st.home_routines.known(user, body.routine_id):
            raise HTTPException(404, "No such routine")
        try:
            approval, own = await st.home_routines.propose(user, body.definition, body.routine_id)
        except (Refused, ConnectorError) as err:
            raise HTTPException(400, str(err)) from err
        return RoutineAsked(approval_id=approval.id, own=own, expires_at=approval.expires_at)

    @router.patch("/v1/home/routines/{routine_id}")
    async def switch(
        routine_id: UUID, body: RoutineSwitch, user: Annotated[User, Depends(member)]
    ) -> HomeRoutineOut:
        r = await mine(user, routine_id)
        return _out(await st.home_routines.set_enabled(r, body.enabled))

    @router.delete("/v1/home/routines/{routine_id}", status_code=204)
    async def delete(routine_id: UUID, user: Annotated[User, Depends(member)]) -> None:
        await st.home_routines.delete(await mine(user, routine_id))

    @router.post("/v1/home/routines/{routine_id}/run")
    async def run(routine_id: UUID, user: Annotated[User, Depends(member)]) -> RoutineRan:
        r = await mine(user, routine_id)
        try:
            return RoutineRan(demo=await st.home_routines.run_now(r))
        except (Refused, ConnectorError) as err:
            raise HTTPException(400, str(err)) from err

    return router
