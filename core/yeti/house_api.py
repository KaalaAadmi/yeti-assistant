"""Services, System and Usage: Arnav's, and read only but for checking the timetable again. Anyone
else gets a 404 before a route is reached (`owner_only`).

Health comes from what core already talks to. No Docker socket, Portainer or box meters, and no
restart: there is no ops proxy yet. Keys stay in Vaultwarden, so none is typed in here."""

import asyncio
import logging
from collections import Counter
from datetime import date, datetime
from typing import Literal

import httpx2
import valkey.asyncio as valkey
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from yeti import clock as clk
from yeti.auth import require_owner
from yeti.backup import STALE, STATUS, STEPS
from yeti.connectors.registry import Mode
from yeti.credentials import litellm_api_key

log = logging.getLogger("yeti.house")

TIMEOUT = 3.0
LIVE = (Mode.LIVE.value, Mode.LIVE_READ_ONLY.value)
# What a real scan of the boxes might find. Made up, and shown only while nothing is live.
FOUND = (("Firefly III", "K8 Plus", 1212), ("Mealie", "K8 Plus", 9925))


class ServiceRow(BaseModel):
    name: str
    state: str
    host: str | None
    connected: bool


class Found(BaseModel):
    name: str
    box: str
    port: int


class Services(BaseModel):
    connectors: list[ServiceRow]
    found: list[Found]
    scan_available: bool
    demo: bool


class Check(BaseModel):
    name: str
    up: bool


class LastBackup(BaseModel):
    at: datetime
    ok: bool
    step: str | None  # the one that failed
    ok_at: datetime | None  # the last one that worked


class TimetableStatus(BaseModel):
    mode: Literal["live", "demo", "off"]
    checking: bool
    result: Literal["updated", "current", "failed"] | None  # of the last check
    dated: date | None  # when the NTA published the file in use
    version: str | None  # the feed's own, when it says
    checked_at: datetime | None


class System(BaseModel):
    timetable: TimetableStatus | None  # null: it couldn't be read
    checks: list[Check]
    connectors: list[ServiceRow]
    backup: LastBackup | None  # null: none reported yet, or it couldn't be read


class RoleTurns(BaseModel):
    role: str
    turns: int


class Usage(BaseModel):
    month: str  # "2026-12", Dublin time
    turns: int
    private_turns: int  # these never left the house
    roles: list[RoleTurns]
    spend_usd: float | None  # LiteLLM's own figure for core's key; None when it keeps none
    budget_usd: float | None


async def ping_database(st) -> None:
    await st.access.ping()


async def ping_valkey(st) -> None:
    client = valkey.from_url(st.settings.valkey_url)
    try:
        await client.ping()
    finally:
        await client.aclose()


async def ping_litellm(st) -> None:
    async with httpx2.AsyncClient(timeout=TIMEOUT, trust_env=False) as http:
        url = f"{st.settings.litellm_base_url.rstrip('/')}/health/liveliness"
        (await http.get(url)).raise_for_status()


async def spend_of(st) -> tuple[float | None, float | None]:
    """(spend, budget) of core's own key."""
    key = litellm_api_key(st.settings, st.credentials)
    async with httpx2.AsyncClient(timeout=TIMEOUT, trust_env=False) as http:
        res = await http.get(
            f"{st.settings.litellm_base_url.rstrip('/')}/key/info",
            headers={"Authorization": f"Bearer {key}"},
        )
        res.raise_for_status()
        info = res.json().get("info") or {}
    return info.get("spend"), info.get("max_budget")


async def _up(name: str, check, st) -> Check:
    try:
        await asyncio.wait_for(check(st), TIMEOUT)
    except Exception as err:  # boundary: a dead service is a row, and its message stays here
        log.warning("%s check failed: %s", name, type(err).__name__)
        return Check(name=name, up=False)
    return Check(name=name, up=True)


async def last_backup(st) -> LastBackup | None:
    """What the backup job last reported (`yeti.backup.status`)."""
    try:
        got = LastBackup.model_validate_json(await asyncio.wait_for(st.bus.get(STATUS), TIMEOUT))
    except Exception:  # boundary: none yet, or Valkey down
        return None
    if got.step and got.step not in STEPS:
        got.step = "unknown"
    if got.ok and st.clock() - got.at > STALE:  # the job stopped reporting; an old night is not OK
        got.ok, got.step = False, "schedule"
    return got


async def timetable_status(st) -> TimetableStatus:
    state = await st.timetable.state()
    mode = st.registry.mode("tfi")
    return TimetableStatus(
        mode="live" if mode.value in LIVE else "demo" if mode is Mode.FAKE else "off",
        checking=state.checking(st.clock()),
        result=state.result,
        dated=state.dated,
        version=state.version,
        checked_at=state.checked_at,
    )


async def timetable_row(st) -> TimetableStatus | None:
    try:
        return await asyncio.wait_for(timetable_status(st), TIMEOUT)
    except Exception as err:  # boundary: the rest of the screen still says what is down
        log.warning("timetable not read: %s", type(err).__name__)
        return None


def rows(st) -> list[ServiceRow]:
    return [ServiceRow(**c, connected=c["state"] in LIVE) for c in st.registry.public()]


def make_router(app) -> APIRouter:
    router = APIRouter(dependencies=[Depends(require_owner)])  # `owner_only` answers 404 first
    st = app.state

    @router.get("/v1/services")
    async def services() -> Services:
        fake = st.settings.is_dev and not st.settings.connectors_live
        found = [Found(name=n, box=b, port=p) for n, b, p in FOUND] if fake else []
        return Services(connectors=rows(st), found=found, scan_available=fake, demo=fake)

    @router.get("/v1/system")
    async def system() -> System:
        named = (
            ("Database", ping_database),
            ("Valkey", ping_valkey),
            ("Model gateway", ping_litellm),
        )
        checks = await asyncio.gather(*(_up(name, check, st) for name, check in named))
        return System(
            checks=checks, connectors=rows(st), backup=await last_backup(st),
            timetable=await timetable_row(st),
        )  # fmt: skip

    @router.post("/v1/system/timetable/refresh")
    async def refresh_timetable() -> TimetableStatus:
        """Asks the worker to check now. While one is waiting or running, this shows that one."""
        await st.timetable.press(st.clock())
        return await timetable_status(st)

    @router.get("/v1/usage")
    async def usage() -> Usage:
        start = clk.local(st.clock()).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        counted = await st.access.turn_counts(start)
        roles: Counter[str] = Counter()
        for role, _, n in counted:
            roles[role or "none"] += n
        try:
            spend, budget = await asyncio.wait_for(spend_of(st), TIMEOUT)
        except Exception as err:  # boundary
            log.warning("no spend figures: %s", type(err).__name__)
            spend = budget = None
        return Usage(
            month=f"{start:%Y-%m}",
            turns=sum(roles.values()),
            private_turns=sum(n for _, data_class, n in counted if data_class == "private"),
            roles=[RoleTurns(role=r, turns=n) for r, n in sorted(roles.items())],
            spend_usd=spend,
            budget_usd=budget,
        )

    return router
