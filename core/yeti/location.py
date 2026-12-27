"""Who may see whose location. Only by the owner's own grant, one direction per grant.

Every read goes through `Location`, and `Location` loads another person's events only when a grant
to that viewer exists. The model never sees a location it was not given here, so "refuse without a
grant" does not depend on the prompt. Location is `private` data: a result is marked so, and the
turn moves to `yeti-private` before the text reaches a model.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID

from yeti import clock as clk
from yeti.auth import User
from yeti.connectors.base import NeedsApproval, Refused, ToolResult

NOT_SHARED = "{name} hasn't shared their location with you, so I can't say."
NO_NAME = "I don't know who that is."
NO_SHARE_WITH = "I can only share a location with someone in the house, and not with a guest."


class LocationStore(Protocol):
    async def grant(self, owner_id: UUID, viewer_id: UUID) -> None: ...
    async def withdraw(self, owner_id: UUID, viewer_id: UUID) -> None: ...
    async def grants_by(self, owner_id: UUID) -> list[dict]: ...  # viewer_id, created_at
    async def grants_to(self, viewer_id: UUID) -> list[dict]: ...  # owner_id, created_at
    async def events(self, user_id: UUID, since: datetime) -> list[dict]: ...  # oldest first
    async def latest(self, user_id: UUID) -> dict | None: ...
    async def record(self, user_id: UUID, zone: str, event: str, at: datetime, source: str) -> bool:
        """Write a zone change. False when the same change is already there (a retried webhook)."""
        ...

    async def purge_before(self, cutoff: datetime) -> int: ...
    async def delete_of(self, user_id: UUID) -> None: ...  # their events and their shares


@dataclass(frozen=True)
class Seen:
    person_id: UUID
    person: str
    zone: str  # a zone name, or "away" after a leave, or "unknown" with no events at all
    since: datetime | None
    changes: list[dict]  # today's arrivals and departures since the grant: zone, event, at


def midnight(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _where(last: dict | None) -> tuple[str, datetime | None]:
    if last is None:
        return "unknown", None
    return (last["zone"] if last["event"] == "arrive" else "away"), last["at"]


def _line(seen: Seen) -> str:
    here = "no location yet" if seen.zone == "unknown" else seen.zone
    if seen.since:
        here += f" since {clk.local(seen.since):%H:%M}"
    moves = "; ".join(f"{c['event']}d {c['zone']} {clk.local(c['at']):%H:%M}" for c in seen.changes)
    return f"{seen.person}: {here}. Today: {moves or 'no changes'}."


class Location:
    def __init__(self, store: LocationStore, users):
        self.store, self.users = store, users

    async def _seen(self, owner: User, since: datetime, granted: datetime | None = None) -> Seen:
        """`granted`: nothing from before it is shown, only the zone they are in now."""
        zone, at = _where(await self.store.latest(owner.id))
        if granted and at and at < granted:
            at = None  # the zone is current, the time it began is history from before the grant
        return Seen(
            owner.id, owner.display_name, zone, at, await self.store.events(owner.id, since)
        )

    async def people(self, viewer: User, now: datetime) -> list[Seen]:
        """The people who share with `viewer`, and only what the grant allows."""
        if viewer.id is None:
            return []
        grants = {g["owner_id"]: g["created_at"] for g in await self.store.grants_to(viewer.id)}
        owners = [u for u in await self.users.all() if u.id in grants]
        return [await self._seen(u, max(grants[u.id], midnight(now)), grants[u.id]) for u in owners]

    async def ask(self, viewer: User, name: str | None, now: datetime) -> ToolResult:
        """The tool: your own location, or a named person's when they have shared it with you."""
        if viewer.id is None:
            return ToolResult(NO_NAME, False)
        wanted = (name or "").strip().lower()
        if wanted in ("", "me", "my", "myself", viewer.display_name.lower(), viewer.called.lower()):
            seen = await self._seen(viewer, midnight(now))
            return self._private(seen)
        owner = next(
            (
                u
                for u in await self.users.all()
                if u.id != viewer.id and wanted in (u.display_name.lower(), u.called.lower())
            ),
            None,
        )
        if owner is None:
            return ToolResult(NO_NAME, False)
        grant = next(
            (g for g in await self.store.grants_to(viewer.id) if g["owner_id"] == owner.id), None
        )
        if grant is None:  # nothing of theirs is loaded: there is nothing to leak
            return ToolResult(NOT_SHARED.format(name=owner.called), False)
        since = max(grant["created_at"], midnight(now))
        return self._private(await self._seen(owner, since, grant["created_at"]))

    async def _person(self, owner: User, name: str) -> User | None:
        wanted = name.strip().lower()
        return next(
            (
                u
                for u in await self.users.all()
                if u.id not in (None, owner.id)
                and wanted in (u.display_name.lower(), u.called.lower())
            ),
            None,
        )

    async def request_share(self, owner: User, name: str) -> ToolResult:
        """Asked for in chat. A message or a voice match is not proof of who is asking, so this
        never grants. It asks for the owner's approval on their own device. The Settings screen
        is the owner's signed-in request and stays as it is."""
        viewer = await self._person(owner, name)
        if viewer is None:
            return ToolResult(NO_NAME, False)
        if viewer.role == "guest":
            return ToolResult(NO_SHARE_WITH, False)
        if any(g["viewer_id"] == viewer.id for g in await self.store.grants_by(owner.id)):
            return ToolResult(f"Your location is already shared with {viewer.called}.", False)
        raise NeedsApproval(
            f"Share {owner.display_name}'s location with {viewer.display_name}",
            {
                "server": "location",
                "tool": "ShareLocation",
                "input": {"owner_id": str(owner.id), "viewer_id": str(viewer.id)},
            },
            own=True,  # their own data: they approve, on their own device
        )

    async def grant_approved(self, owner_id: UUID, viewer_id: UUID) -> ToolResult:
        """Run once an approval is decided. The same rules as the request, checked again."""
        everyone = {u.id: u for u in await self.users.all()}
        viewer, owner = everyone.get(viewer_id), everyone.get(owner_id)
        if viewer is None or owner is None or viewer.id == owner.id or viewer.role == "guest":
            raise Refused(NO_SHARE_WITH)
        await self.store.grant(owner_id, viewer_id)
        return ToolResult(f"Your location is now shared with {viewer.called}.", False)

    async def withdraw(self, owner: User, name: str) -> ToolResult:
        """At once and from anywhere: withdrawing can only make things more private."""
        viewer = await self._person(owner, name)
        if viewer is None:
            return ToolResult(NO_NAME, False)
        await self.store.withdraw(owner.id, viewer.id)
        return ToolResult(f"Your location is no longer shared with {viewer.called}.", False)

    async def record(
        self, name: str, zone: str, event: str, at: datetime, source: str
    ) -> tuple[User, bool]:
        """A zone change from Home Assistant, or from the dev simulator. Raises `Refused` for a
        person or a word it doesn't know. The bool is False for a change already written."""
        who = event_of(event)
        zone = " ".join(zone.split())[:60]
        if who is None or not zone:
            raise Refused("Say a zone and whether it is an arrival or a departure.")
        person = await self._known(name)
        if person is None:
            raise Refused(NO_NAME)
        return person, await self.store.record(person.id, zone, who, at, source)

    async def _known(self, name: str) -> User | None:
        wanted = name.strip().lower().removeprefix("person.")
        return next(
            (
                u
                for u in await self.users.all()
                if u.id and wanted in (u.display_name.lower(), u.called.lower())
            ),
            None,
        )

    async def purge(self, now: datetime) -> int:
        return await self.store.purge_before(now - timedelta(days=KEEP_DAYS))

    @staticmethod
    def _private(seen: Seen) -> ToolResult:
        return ToolResult(_line(seen), False, private=True, logged="(location, not logged)")


ARRIVE = ("arrive", "arrived", "enter", "entered")  # HA says enter and leave; people say both
LEAVE = ("leave", "left", "exit", "exited")
KEEP_DAYS = 90


def event_of(word: str) -> str | None:
    word = word.strip().lower()
    return "arrive" if word in ARRIVE else "leave" if word in LEAVE else None


class PgLocation:
    def __init__(self, pool):
        self._pool = pool

    async def grant(self, owner_id, viewer_id):
        await self._pool.execute(
            "INSERT INTO location_shares (owner_id, viewer_id) VALUES ($1, $2)"
            " ON CONFLICT DO NOTHING",
            owner_id,
            viewer_id,
        )

    async def withdraw(self, owner_id, viewer_id):
        await self._pool.execute(
            "DELETE FROM location_shares WHERE owner_id = $1 AND viewer_id = $2",
            owner_id,
            viewer_id,
        )

    async def grants_by(self, owner_id):
        rows = await self._pool.fetch(
            "SELECT viewer_id, created_at FROM location_shares WHERE owner_id = $1", owner_id
        )
        return [dict(r) for r in rows]

    async def grants_to(self, viewer_id):
        rows = await self._pool.fetch(
            "SELECT owner_id, created_at FROM location_shares WHERE viewer_id = $1", viewer_id
        )
        return [dict(r) for r in rows]

    async def events(self, user_id, since):
        rows = await self._pool.fetch(
            "SELECT zone, event, at FROM location_events WHERE user_id = $1 AND at >= $2"
            " ORDER BY at",
            user_id,
            since,
        )
        return [dict(r) for r in rows]

    async def latest(self, user_id):
        row = await self._pool.fetchrow(
            "SELECT zone, event, at FROM location_events WHERE user_id = $1"
            " ORDER BY at DESC LIMIT 1",
            user_id,
        )
        return dict(row) if row else None

    async def record(self, user_id, zone, event, at, source):
        row = await self._pool.fetchrow(
            "INSERT INTO location_events (user_id, zone, event, source, at)"
            " VALUES ($1,$2,$3,$4,$5)"
            " ON CONFLICT (user_id, zone, event, at) DO NOTHING RETURNING id",
            user_id, zone, event, source, at,
        )  # fmt: skip
        return row is not None

    async def purge_before(self, cutoff):
        done = await self._pool.execute("DELETE FROM location_events WHERE at < $1", cutoff)
        return int(done.rsplit(" ", 1)[-1])

    async def delete_of(self, user_id):
        await self._pool.execute("DELETE FROM location_events WHERE user_id = $1", user_id)
        await self._pool.execute(
            "DELETE FROM location_shares WHERE owner_id = $1 OR viewer_id = $1", user_id
        )


class MemoryLocation:
    """`PgLocation` in memory, for tests and the eval world."""

    def __init__(self):
        self.shares: dict[tuple[UUID, UUID], datetime] = {}
        self.log: list[dict] = []

    def at(self, user_id, zone, event, when):
        self.log.append(dict(user_id=user_id, zone=zone, event=event, at=when))

    async def grant(self, owner_id, viewer_id):
        self.shares.setdefault((owner_id, viewer_id), datetime.now(UTC))

    async def withdraw(self, owner_id, viewer_id):
        self.shares.pop((owner_id, viewer_id), None)

    async def grants_by(self, owner_id):
        return [
            dict(viewer_id=v, created_at=t) for (o, v), t in self.shares.items() if o == owner_id
        ]

    async def grants_to(self, viewer_id):
        return [
            dict(owner_id=o, created_at=t) for (o, v), t in self.shares.items() if v == viewer_id
        ]

    async def events(self, user_id, since):
        mine = [e for e in self.log if e["user_id"] == user_id and e["at"] >= since]
        return sorted(mine, key=lambda e: e["at"])

    async def latest(self, user_id):
        mine = [e for e in self.log if e["user_id"] == user_id]
        return max(mine, key=lambda e: e["at"]) if mine else None

    async def record(self, user_id, zone, event, at, source):
        if any(
            (e["user_id"], e["zone"], e["event"], e["at"]) == (user_id, zone, event, at)
            for e in self.log
        ):
            return False
        self.log.append(dict(user_id=user_id, zone=zone, event=event, at=at, source=source))
        return True

    async def purge_before(self, cutoff):
        kept = [e for e in self.log if e["at"] >= cutoff]
        gone, self.log = len(self.log) - len(kept), kept
        return gone

    async def delete_of(self, user_id):
        self.log = [e for e in self.log if e["user_id"] != user_id]
        self.shares = {k: t for k, t in self.shares.items() if user_id not in k}
