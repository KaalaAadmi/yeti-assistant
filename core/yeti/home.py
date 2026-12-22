"""Home control, rooms and device permissions.

Home Assistant is accessed only via its Device control URL (/api/mcp/assist).
This module owns:
1. `rooms` table store (MemoryRooms and PgRooms) linking HA areas to private owners.
2. `HomeService` which synchronizes areas, filters devices by user role and room privacy,
   and exposes high-level room and device operations.
"""

import logging
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID, uuid4

import asyncpg

from yeti.auth import User
from yeti.connectors.base import ConnectorError, ToolResult
from yeti.connectors.home_assistant import HomeAssistant, LiveEntity

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Room:
    id: UUID
    ha_area_id: str
    name: str
    private_to: UUID | None = None


class RoomStore(Protocol):
    async def list_rooms(self) -> list[Room]: ...
    async def get_room(self, room_id: UUID) -> Room | None: ...
    async def get_by_area_id(self, ha_area_id: str) -> Room | None: ...
    async def upsert_room(self, ha_area_id: str, name: str) -> Room: ...
    async def set_privacy(self, room_id: UUID, private_to: UUID | None) -> Room | None: ...
    async def access_of(self, room_id: UUID) -> list[UUID]: ...
    async def add_access(self, room_id: UUID, user_id: UUID) -> None: ...
    async def remove_access(self, room_id: UUID, user_id: UUID) -> None: ...
    async def allows(self, room: Room, user_id: UUID | None) -> bool: ...


def may_enter(room: Room, user_id: UUID | None, listed: list[UUID]) -> bool:
    """A shared room is everyone's. A private one is its person's, and whoever they listed."""
    return room.private_to is None or user_id == room.private_to or user_id in listed


class MemoryRooms:
    def __init__(self):
        self.rooms: dict[UUID, Room] = {}
        self.access: dict[UUID, set[UUID]] = {}

    async def list_rooms(self) -> list[Room]:
        return sorted(self.rooms.values(), key=lambda r: r.name)

    async def get_room(self, room_id: UUID) -> Room | None:
        return self.rooms.get(room_id)

    async def get_by_area_id(self, ha_area_id: str) -> Room | None:
        return next((r for r in self.rooms.values() if r.ha_area_id == ha_area_id), None)

    async def upsert_room(self, ha_area_id: str, name: str) -> Room:
        existing = await self.get_by_area_id(ha_area_id)
        if existing:
            if existing.name != name:
                updated = Room(existing.id, ha_area_id, name, existing.private_to)
                self.rooms[existing.id] = updated
                return updated
            return existing
        room = Room(uuid4(), ha_area_id, name, None)
        self.rooms[room.id] = room
        return room

    async def set_privacy(self, room_id: UUID, private_to: UUID | None) -> Room | None:
        existing = self.rooms.get(room_id)
        if not existing:
            return None
        updated = Room(existing.id, existing.ha_area_id, existing.name, private_to)
        self.rooms[room_id] = updated
        if private_to != existing.private_to:
            self.access.pop(room_id, None)  # a new person starts with a clean list
        return updated

    async def access_of(self, room_id: UUID) -> list[UUID]:
        return sorted(self.access.get(room_id, set()), key=str)

    async def add_access(self, room_id: UUID, user_id: UUID) -> None:
        self.access.setdefault(room_id, set()).add(user_id)

    async def remove_access(self, room_id: UUID, user_id: UUID) -> None:
        self.access.get(room_id, set()).discard(user_id)

    async def allows(self, room: Room, user_id: UUID | None) -> bool:
        return may_enter(room, user_id, await self.access_of(room.id))


class PgRooms:
    def __init__(self, pool: asyncpg.Pool):
        self._pool = pool

    @staticmethod
    def _row(row) -> Room:
        return Room(row["id"], row["ha_area_id"], row["name"], row["private_to"])

    async def list_rooms(self) -> list[Room]:
        rows = await self._pool.fetch(
            "SELECT id, ha_area_id, name, private_to FROM rooms ORDER BY name"
        )
        return [self._row(r) for r in rows]

    async def get_room(self, room_id: UUID) -> Room | None:
        row = await self._pool.fetchrow(
            "SELECT id, ha_area_id, name, private_to FROM rooms WHERE id = $1", room_id
        )
        return self._row(row) if row else None

    async def get_by_area_id(self, ha_area_id: str) -> Room | None:
        row = await self._pool.fetchrow(
            "SELECT id, ha_area_id, name, private_to FROM rooms WHERE ha_area_id = $1", ha_area_id
        )
        return self._row(row) if row else None

    async def upsert_room(self, ha_area_id: str, name: str) -> Room:
        row = await self._pool.fetchrow(
            """
            INSERT INTO rooms (id, ha_area_id, name, private_to)
            VALUES ($1, $2, $3, NULL)
            ON CONFLICT (ha_area_id) DO UPDATE SET name = $3
            RETURNING id, ha_area_id, name, private_to
            """,
            uuid4(),
            ha_area_id,
            name,
        )
        return self._row(row)

    async def set_privacy(self, room_id: UUID, private_to: UUID | None) -> Room | None:
        async with self._pool.acquire() as conn, conn.transaction():
            before = await conn.fetchval("SELECT private_to FROM rooms WHERE id = $1", room_id)
            row = await conn.fetchrow(
                """
                UPDATE rooms SET private_to = $2 WHERE id = $1
                RETURNING id, ha_area_id, name, private_to
                """,
                room_id,
                private_to,
            )
            if row and before != private_to:
                await conn.execute("DELETE FROM room_access WHERE room_id = $1", room_id)
        return self._row(row) if row else None

    async def access_of(self, room_id: UUID) -> list[UUID]:
        rows = await self._pool.fetch("SELECT user_id FROM room_access WHERE room_id = $1", room_id)
        return [r["user_id"] for r in rows]

    async def add_access(self, room_id: UUID, user_id: UUID) -> None:
        await self._pool.execute(
            "INSERT INTO room_access (room_id, user_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
            room_id,
            user_id,
        )

    async def remove_access(self, room_id: UUID, user_id: UUID) -> None:
        await self._pool.execute(
            "DELETE FROM room_access WHERE room_id = $1 AND user_id = $2", room_id, user_id
        )

    async def allows(self, room: Room, user_id: UUID | None) -> bool:
        return may_enter(room, user_id, await self.access_of(room.id))


def _device(e: LiveEntity, area: str) -> dict:
    return {
        "name": e.name,
        "domain": e.domain,
        "state": e.state,
        "area": area,
        "brightness": e.brightness,
    }


class HomeService:
    def __init__(self, home: HomeAssistant | None, rooms: RoomStore):
        self._home = home
        self._rooms = rooms

    async def sync_rooms(self) -> list[Room]:
        """Make `rooms` match Home Assistant's areas. Device control shows an area only by its
        name, so the name is the key (`ha_area_id`). A room Home Assistant no longer has stays, with
        its privacy: renaming an area in Home Assistant makes a new, shared room (Q36)."""
        if not self._home:
            return await self._rooms.list_rooms()
        try:
            entities = await self._home.live_context()
        except ConnectorError as err:
            log.warning("Could not fetch live context for room sync: %s", err)
            return await self._rooms.list_rooms()
        for area in sorted({e.area for e in entities if e.area}):
            await self._rooms.upsert_room(area, area)
        return await self._rooms.list_rooms()

    async def rooms_for(self, user: User) -> list[dict]:
        """The rooms this person may enter, with the devices they may control or read there."""
        if user.role == "guest" or not self._home:
            return []
        all_rooms = await self.sync_rooms()
        try:
            entities = await self._home.live_context()
        except ConnectorError:
            return []

        out = []
        for r in all_rooms:
            if not await self._rooms.allows(r, user.id):
                continue
            room_entities = [e for e in entities if e.area == r.ha_area_id]
            devices = [
                _device(e, r.name) for e in room_entities if await self._home.may_control(user, e)
            ]
            listed = await self._rooms.access_of(r.id)
            out.append(
                {
                    "id": str(r.id),
                    "ha_area_id": r.ha_area_id,
                    "name": r.name,
                    "private_to": str(r.private_to) if r.private_to else None,
                    "access": [str(u) for u in listed],
                    "devices": devices,
                }
            )

        loose = [
            _device(e, "House")
            for e in entities
            if not e.area and await self._home.may_control(user, e)
        ]
        if loose:
            out.append(
                {
                    "id": "global",
                    "ha_area_id": "global",
                    "name": "House",
                    "private_to": None,
                    "access": [],
                    "devices": loose,
                }
            )
        return out

    @staticmethod
    def tool_for(action: str, name: str, **light) -> tuple[str, dict]:
        """A friendly action as the Device control tool and arguments it stands for."""
        arguments: dict = {"name": name}
        if action in ("on", "turn_on", "lights_on", "switch_on", "set_scene", "lock", "arm"):
            return "intent__HassTurnOn", arguments
        if action in ("off", "turn_off", "lights_off", "switch_off", "unlock", "disarm"):
            return "intent__HassTurnOff", arguments
        if action in ("light_set", "set_brightness", "brightness"):
            return "light__HassLightSet", {**arguments, **light}
        raise ConnectorError("I don't know how to do that.")

    async def execute_action(
        self,
        user: User,
        action: str,
        name: str,
        *,
        approved: bool = False,
        **light,
    ) -> ToolResult:
        """Run an action on a device through Home Assistant's Device control."""
        if not self._home:
            raise ConnectorError("Home Assistant isn't connected.")
        tool, arguments = self.tool_for(action, name, **light)
        return await self._home.call(tool, arguments, user=user, approved=approved)


async def make_private(
    rooms: RoomStore, people, room_id: UUID, private_to: UUID | None
) -> Room | None:
    """Set a room's person. A room made private to Arnav lets his partner in by default; everyone
    else stays out until they are added."""
    room = await rooms.set_privacy(room_id, private_to)
    if room and private_to is not None:
        everyone = await people.all()
        person = next((u for u in everyone if u.id == private_to), None)
        partner = next((u for u in everyone if u.role == "partner"), None)
        if person and person.role == "owner" and partner:
            await rooms.add_access(room_id, partner.id)
    return room
