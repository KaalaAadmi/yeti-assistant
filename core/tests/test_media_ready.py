"""The "it's ready" notice: sent once per request, to the person who made it."""

from uuid import uuid4

from tests.conftest import MemoryUsers
from tests.test_chat import FLATMATE, GUEST, OWNER, PARTNER
from tests.test_media import make
from tests.test_reminders import Tape
from yeti.media_ready import MemoryAnnounced, announce_ready


class Notes:
    def __init__(self):
        self.pushed: list[tuple] = []

    async def push(self, user_id, kind, ref):
        self.pushed.append((user_id, kind, ref))


def house():
    users = MemoryUsers()
    users.users = {u.id: u for u in (OWNER, PARTNER, FLATMATE, GUEST)}
    return users


async def test_a_finished_request_is_announced_once_across_two_runs():
    sherpa, fake, _ = make()
    await sherpa.search(PARTNER, "movie", "matrix")
    row = await sherpa.request(PARTNER, "movie", "movie:603")
    users, store, tape, notes = house(), MemoryAnnounced(), Tape(), Notes()

    assert await announce_ready(sherpa, users, store, tape, notes) == 0  # still downloading
    fake.make_available(row["id"])
    assert await announce_ready(sherpa, users, store, tape, notes) == 1
    assert await announce_ready(sherpa, users, store, tape, notes) == 0  # not again

    (event,) = tape.to(PARTNER, "media.available")
    assert event["title"] == "The Matrix" and event["request_id"] == row["id"]
    assert notes.pushed == [(PARTNER.id, "media.available", row["id"])]  # kind and id, no title
    assert tape.to(FLATMATE, "media.available") == [] and tape.to(OWNER, "media.available") == []


async def test_two_workers_cannot_both_send_it():
    sherpa, fake, _ = make()
    await sherpa.search(PARTNER, "movie", "matrix")
    row = await sherpa.request(PARTNER, "movie", "movie:603")
    fake.make_available(row["id"])
    users, store, tape = house(), MemoryAnnounced(), Tape()
    first = await announce_ready(sherpa, users, store, tape)
    second = await announce_ready(sherpa, users, store, tape)
    assert (first, second) == (1, 0) and len(tape.sent) == 1


async def test_a_download_that_was_already_there_is_not_announced_as_someone_elses():
    """Seeded requests have no yeti_user_id, so nobody gets a toast for them."""
    sherpa, _, _ = make()
    tape = Tape()
    assert await announce_ready(sherpa, house(), MemoryAnnounced(), tape) == 0 and tape.sent == []


async def test_sherpa_being_down_for_everyone_sends_nothing_and_does_not_raise():
    import httpx2

    from yeti.connectors.sherpa import Sherpa

    def opener():
        def boom(request):
            raise httpx2.ConnectError("down", request=request)

        return httpx2.AsyncClient(transport=httpx2.MockTransport(boom), base_url="http://x")

    tape = Tape()
    assert await announce_ready(Sherpa(opener, fake=False), house(), MemoryAnnounced(), tape) == 0
    assert tape.sent == [] and uuid4()
