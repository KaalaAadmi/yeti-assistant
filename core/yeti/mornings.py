"""What the phone and the person tell us in the morning, and where it goes.

A zone change from Home Assistant, a phone signal (charger, Sleep Focus, home Wi-Fi yes or no), "I'm
up" and the first message of the day all arrive here. Phone signals and messages move the wake
state. A zone change is a location fact: it never moves the wake state, and the office zone marks
the day. Nothing here stores a time of arrival or a Wi-Fi name.
"""

from datetime import datetime
from uuid import UUID

from yeti import clock as clk
from yeti.auth import User
from yeti.wake import Wake, WakeService

OFFICE_ZONE = "office"


WIFI_SECONDS = 12 * 3600  # how long "on the home Wi-Fi: yes or no" is believed


class Mornings:
    def __init__(self, routines, office, wake: WakeService, clock: clk.Clock):
        self.routines, self.office, self.wake, self.clock = routines, office, wake, clock
        self.on_up = None  # async (user, now): set by `build_daily`, so Up starts the brief

    async def _moved(self, user: User, got: Wake | None, now: datetime) -> Wake | None:
        if got and got.state == "up" and self.on_up:
            await self.on_up(user, now)
        return got

    async def _cfg(self, user: User) -> dict:
        return (await self.routines.get(user, "morning"))["config"]

    async def phone(
        self, user: User, signal: str, now: datetime, wifi_home: bool | None
    ) -> Wake | None:
        if wifi_home is not None:  # a yes or no, never the network's name
            await self.wake.held.set(f"wifi:{user.id}", "1" if wifi_home else "0", WIFI_SECONDS)
        got = await self.wake.signal(user.id, signal, now, await self._cfg(user))
        return await self._moved(user, got, now)

    async def rewake_due(self, user: User, now: datetime) -> Wake | None:
        """An office day and not up by leave-by minus the re-wake minutes."""
        return await self.phone(user, "rewake_due", now, None)

    async def tick(self, user: User, now: datetime) -> Wake | None:
        """Time alone: Stirring becomes Up after the quiet minutes."""
        return await self._moved(
            user, await self.wake.tick(user.id, now, await self._cfg(user)), now
        )

    async def on_home_wifi(self, user_id: UUID) -> bool:
        return await self.wake.held.get(f"wifi:{user_id}") == "1"

    async def wifi_known(self, user_id: UUID) -> bool | None:
        """Yes or no from the last phone signal, or None if it never said."""
        got = await self.wake.held.get(f"wifi:{user_id}")
        return None if got is None else got == "1"

    async def said_up(self, user: User, now: datetime) -> Wake | None:
        return await self.phone(user, "im_up", now, None)

    async def first_message(self, user: User, now: datetime) -> Wake | None:
        """The first thing said today moves a sleeper to Up. Later messages change nothing."""
        return await self.phone(user, "first_message", now, None)

    async def zone(self, user: User, zone: str, event: str, now: datetime) -> None:
        """Arriving at the office makes it an office day. Leaving Home is a location fact only (the
        route has recorded it): the wake state does not change."""
        name = " ".join(zone.split()).lower()
        if name == OFFICE_ZONE and event == "arrive":
            await self.office.record(user.id, clk.today(now), "office")

    async def state_of(self, user_id: UUID, now: datetime) -> Wake:
        return await self.wake.state(user_id, now)
