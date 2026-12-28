"""Keeping the bus and Luas timetable fresh: checked daily at 03:30 Dublin time, at once when the
commute's stops change or the owner asks, and hourly after a failure, six times. The NTA republishes
whenever a timetable changes, and the live feed only lines up with the file of the same version.

The worker looks every few seconds. A check is a conditional request, so an unchanged file costs one
small answer, and it is unpacked only when the file or the stops changed."""

import asyncio
import json
import logging
import tempfile
from datetime import date, datetime, time, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path

from yeti import clock as clk
from yeti.connectors import tfi
from yeti.connectors.base import ConnectorError
from yeti.connectors.registry import Mode

log = logging.getLogger("yeti.timetable")

AT = time(3, 30)  # Dublin, before any morning routine
RETRY = timedelta(hours=1)
RETRIES = 6
DAYS = 366  # an unchanged file is not unpacked again, so its days must last


async def selection(st) -> dict | None:
    """The stops and buses the timetable is cut down to: the owner's commute and anyone's saved one.
    None: there is nothing to load (not live, no owner)."""
    registry = await st.sources.registry()
    if registry.mode("tfi") not in (Mode.LIVE, Mode.LIVE_READ_ONLY):
        return None
    owner = await st.users.by_role("owner")
    if owner is None:
        return None
    mine = (await st.routines.get(owner, "morning"))["config"]["commute"]
    saved = await st.routines.store.all_enabled("morning", include_off=True)
    legs = [mine, *({**mine, **r["config"]["commute"]} for r in saved if "commute" in r["config"])]
    places = ("board", "change", "alight")
    own = {tfi.base_name(mine[key]) for key in places}
    return {
        "names": sorted({mine[key] for key in places}),
        # only other people's names are capped (`tfi.MOST_STOPS`): the owner's are never dropped
        "others": sorted(
            {c[key] for c in legs for key in places if tfi.base_name(c[key]) not in own}
        ),
        "buses": sorted({bus for c in legs for bus in c["buses"]}),
        "ids": sorted(st.settings.tfi_stop_ids),
    }


def due(state: tfi.CheckState, stops: str, now: datetime) -> str | None:
    """Why to check now, or None."""
    if state.requested_at:
        return "asked"
    if state.checked_at is None:
        return "new"
    if stops != state.tried:
        return "stops"
    today = clk.today(now)
    latest = clk.at_local(today, AT)
    if latest > now:
        latest = clk.at_local(today - timedelta(days=1), AT)
    if state.checked_at < latest:
        return "daily"
    if state.result == "failed" and state.failures <= RETRIES and now - state.checked_at >= RETRY:
        return "retry"
    return None


async def check(st, now: datetime) -> None:
    table = st.timetable
    wanted = await selection(st)
    if wanted is None:
        if (await table.state()).requested_at:  # tfi is off or unreachable: the press failed
            await table.save(requested_at=None, result="failed")
        return
    stops = json.dumps(wanted)
    async with table.lock() as ours:
        if not ours:
            return
        state = await table.state()
        if state.running_since:  # we hold the lock, so that run was killed
            await table.save(running_since=None, result="failed")
            state = await table.state()
        why = due(state, stops, now)
        if why is None:
            return
        # counted as a failure until it ends well: a killed run is retried hourly, not in a loop
        await table.save(
            requested_at=None, running_since=now, checked_at=now, tried=stops,
            failures=state.failures + 1 if why == "retry" else 1,
        )  # fmt: skip
        try:
            await _load(st, now, wanted, stops, state)
        except Exception:  # boundary: the old timetable stays, and this is tried again
            log.exception("Timetable load failed")
            await table.save(running_since=None, result="failed")


async def _load(st, now: datetime, wanted: dict, stops: str, state: tfi.CheckState) -> None:
    table = st.timetable
    # the last file's validators mean something only if it is in use, cut down to these stops
    same = state.loaded == stops and await table.loaded_at() is not None
    done = {"running_since": None, "failures": 0}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "gtfs.zip"
        got = await tfi.fetch_zip(
            st.settings.tfi_static_url,
            path,
            etag=state.etag if same else None,
            last_modified=state.last_modified if same else None,
        )
        if got is None:
            await table.save(result="current", **done)
            return
        file = {"etag": got.etag, "last_modified": got.last_modified, "sha256": got.sha256}
        if same and got.sha256 == state.sha256:
            await table.save(result="current", **file, **done)
            return
        days = [clk.today(now) + timedelta(days=i) for i in range(DAYS)]
        loaded = await asyncio.to_thread(  # minutes of parsing: the loop keeps going
            tfi.load_zip,
            path,
            wanted["names"],
            wanted["ids"],
            days,
            wanted["buses"],
            wanted["others"],
        )
    if not loaded.rows or not loaded.services:
        raise ConnectorError("The new timetable has no trips at these stops.")
    await table.replace(
        loaded, now, result="updated", loaded=stops, version=loaded.version,
        dated=_published(got.last_modified) or loaded.start, **file, **done,
    )  # fmt: skip
    log.info("Timetable loaded: %s stops kept", len(loaded.stops))


def _published(last_modified: str | None) -> date | None:
    try:
        return clk.today(parsedate_to_datetime(last_modified)) if last_modified else None
    except ValueError:
        return None
