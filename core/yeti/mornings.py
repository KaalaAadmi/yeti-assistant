"""What the phone and the person tell us in the morning, and where it goes.

A zone change from Home Assistant, a phone signal (charger, Sleep Focus, home Wi-Fi yes or no), "I'm
up" and the first message of the day all arrive here. They move the wake state and, for the office
zone, mark the day. Nothing here stores a time of arrival or a Wi-Fi name.
"""

from datetime import datetime
from uuid import UUID

from yeti import clock as clk
from yeti.auth import User
from yeti.wake import Wake, WakeService

HOME_ZONE = "home"
OFFICE_ZONE = "office"


class Mornings:
    def __init__(self, routines, office, wake: WakeService, clock: clk.Clock):
        self.routines, self.office, self.wake, self.clock = routines, office, wake, clock

    async def _cfg(self, user: User) -> dict:
        return (await self.routines.get(user, "morning"))["config"]

    async def phone(
        self, user: User, signal: str, now: datetime, wifi_home: bool | None
    ) -> Wake | None:
        return await self.wake.signal(user.id, signal, now, await self._cfg(user), wifi_home)

    async def said_up(self, user: User, now: datetime) -> Wake | None:
        return await self.phone(user, "im_up", now, None)

    async def first_message(self, user: User, now: datetime) -> Wake | None:
        """The first thing said today moves a sleeper to Up. Later messages change nothing."""
        return await self.phone(user, "first_message", now, None)

    async def zone(self, user: User, zone: str, event: str, now: datetime) -> None:
        """Leaving Home ends the morning at home. Arriving at the office makes it an office day."""
        name = " ".join(zone.split()).lower()
        if name == HOME_ZONE and event == "leave":
            await self.phone(user, "left_home", now, None)
        if name == OFFICE_ZONE and event == "arrive":
            await self.office.record(user.id, clk.today(now), "office")

    async def state_of(self, user_id: UUID, now: datetime) -> Wake:
        return await self.wake.state(user_id, now)
