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

from yeti import policy
from yeti.auth import User
from yeti.connectors.base import ConnectorError, NeedsApproval, Refused, ToolResult
from yeti.connectors.fake_home import AREAS as FAKE_AREAS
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


class MemoryRooms:
    def __init__(self):
        self.rooms: dict[UUID, Room] = {}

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
        return updated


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
        row = await self._pool.fetchrow(
            """
            UPDATE rooms SET private_to = $2 WHERE id = $1
            RETURNING id, ha_area_id, name, private_to
            """,
            room_id,
            private_to,
        )
        return self._row(row) if row else None


def format_area_name(area_id: str) -> str:
    """Format area ID into human-readable room name if not known."""
    if area_id in FAKE_AREAS:
        return FAKE_AREAS[area_id]
    return area_id.replace("_", " ").title()


class HomeService:
    def __init__(self, home: HomeAssistant | None, rooms: RoomStore):
        self._home = home
        self._rooms = rooms

    async def sync_rooms(self) -> list[Room]:
        """Discover areas from Home Assistant and sync into rooms store."""
        if not self._home:
            return await self._rooms.list_rooms()
        try:
            entities = await self._home.live_context()
        except Exception as err:
            log.warning("Could not fetch live context for room sync: %s", err)
            return await self._rooms.list_rooms()

        area_ids = {e.area for e in entities if e.area}
        for area_id in area_ids:
            name = format_area_name(area_id)
            await self._rooms.upsert_room(area_id, name)
        return await self._rooms.list_rooms()

    async def rooms_for(self, user: User) -> list[dict]:
        """List accessible rooms and their devices for a user."""
        if user.role == "guest" or not self._home:
            return []

        all_rooms = await self.sync_rooms()
        try:
            entities = await self._home.live_context()
        except Exception:
            return []

        room_map = {r.ha_area_id: r for r in all_rooms}
        out = []

        for r in all_rooms:
            # Check room privacy
            if r.private_to is not None and r.private_to != user.id:
                continue

            # Gather devices in this room
            room_entities = [e for e in entities if e.area == r.ha_area_id]
            visible_devices = []
            for e in room_entities:
                if self._can_control_entity(user, e, r):
                    visible_devices.append(
                        {
                            "name": e.name,
                            "domain": e.domain,
                            "state": e.state,
                            "area": r.name,
                            "ha_area_id": r.ha_area_id,
                        }
                    )

            out.append(
                {
                    "id": str(r.id),
                    "ha_area_id": r.ha_area_id,
                    "name": r.name,
                    "private_to": str(r.private_to) if r.private_to else None,
                    "devices": visible_devices,
                }
            )

        # Global entities (no area) if owner/partner
        if user.role in ("owner", "partner"):
            global_entities = [e for e in entities if not e.area]
            if global_entities:
                out.append(
                    {
                        "id": "global",
                        "ha_area_id": "global",
                        "name": "House",
                        "private_to": None,
                        "devices": [
                            {"name": e.name, "domain": e.domain, "state": e.state, "area": "House"}
                            for e in global_entities
                        ],
                    }
                )

        return out

    def _can_control_entity(self, user: User, entity: LiveEntity, room: Room | None) -> bool:
        if user.role == "guest":
            return False
        if room and room.private_to is not None and room.private_to != user.id:
            return False
        if user.role in ("owner", "partner"):
            return True
        if user.role == "flatmate":
            if entity.domain in ("lock", "alarm_control_panel", "cover"):
                return False
            if entity.domain == "script" and not entity.area:
                return False
            return entity.domain in ("light", "switch", "scene", "script")
        return False

    async def execute_action(
        self,
        user: User,
        action: str,
        name: str,
        *,
        brightness: int | None = None,
        approved: bool = False,
    ) -> ToolResult:
        """Run an action on a device via HomeAssistant MCP client."""
        if not self._home:
            raise ConnectorError("Home Assistant isn't connected.")

        # Map friendly actions to Home Assistant MCP tools
        tool = action
        arguments: dict = {"name": name}
        if action in ("on", "turn_on", "lights_on", "switch_on", "set_scene"):
            tool = "HassTurnOn"
        elif action in ("off", "turn_off", "lights_off", "switch_off"):
            tool = "HassTurnOff"
        elif action in ("set_brightness", "brightness", "HassLightSet"):
            tool = "HassLightSet"
            arguments["brightness"] = brightness if brightness is not None else 100
        elif action in ("arm", "HassAlarmArm"):
            tool = "HassAlarmArm"
        elif action in ("disarm", "HassAlarmDisarm"):
            tool = "HassAlarmDisarm"

        return await self._home.call(tool, arguments, user=user, approved=approved)
