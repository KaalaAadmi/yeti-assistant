"""The Sherpa connector against the fake Sherpa. The fake keeps to docs/sherpa-api.md, so these also
pin the contract. No network, no keys."""

from uuid import uuid4

import httpx2
import pytest

from yeti.auth import GUEST, User
from yeti.connectors.base import ConnectorError, Refused
from yeti.connectors.fake_sherpa import MEMORY_SECONDS, FakeSherpa
from yeti.connectors.sherpa import Sherpa

OWNER = User(uuid4(), "Arnav", "owner")
PRIYA = User(uuid4(), "Priya", "partner")  # no Discord
MARCO = User(uuid4(), "Marco", "flatmate", discord_id="333")
JESS = User(uuid4(), "Jess", "guest")


class Clock:
    now = 1_000.0

    def __call__(self) -> float:
        return self.now


def make(fake: FakeSherpa | None = None, **kw) -> tuple[Sherpa, FakeSherpa, list]:
    fake = fake or FakeSherpa("t0ken", Clock())
    sent: list = []

    async def spy(request: httpx2.Request) -> None:
        sent.append(request)

    def opener() -> httpx2.AsyncClient:
        return httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=fake.asgi),
            base_url="http://sherpa.fake",
            headers={"Authorization": "Bearer t0ken"},
            event_hooks={"request": [spy]},
        )

    return Sherpa(opener, fake=True, owner_discord_id="111", **kw), fake, sent


def body(request: httpx2.Request) -> dict:
    import json

    return json.loads(request.content)


# --- for ---------------------------------------------------------------------------------------


async def test_a_person_with_no_discord_is_filed_under_their_own_id_never_arnavs():
    sherpa, fake, sent = make()
    await sherpa.search(PRIYA, "movie", "matrix")
    row = await sherpa.request(PRIYA, "movie", "movie:603")
    assert body(sent[-1])["for"] == {"yeti_user_id": str(PRIYA.id), "name": "Priya"}
    assert row["yeti_user_id"] == str(PRIYA.id) and row["requested_by_name"] == "Priya"
    assert row["requested_by"] is None and row["status"] == "requested"


async def test_a_linked_person_also_sends_their_discord_id_as_a_number():
    sherpa, _, sent = make()
    await sherpa.search(MARCO, "movie", "matrix")
    row = await sherpa.request(MARCO, "movie", "movie:603")
    assert body(sent[-1])["for"] == {
        "yeti_user_id": str(MARCO.id),
        "name": "Marco",
        "discord_id": 333,
    }
    assert row["requested_by"] == 333


async def test_arnav_sends_his_discord_id_from_the_setting():
    sherpa, _, sent = make()
    await sherpa.search(OWNER, "movie", "arrival")
    await sherpa.request(OWNER, "movie", "movie:329865")
    assert body(sent[-1])["for"]["discord_id"] == 111
    assert body(sent[-1])["for"]["yeti_user_id"] == str(OWNER.id)


async def test_the_fake_rejects_a_request_with_no_name_as_the_contract_says():
    sherpa, fake, _ = make()
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=fake.asgi), base_url="http://x"
    ) as http:
        res = await http.post(
            "/v1/request",
            headers={"Authorization": "Bearer t0ken"},
            json={"kind": "movie", "ref": "movie:603", "for": {"yeti_user_id": "x"}},
        )
    assert res.status_code == 400 and res.json() == {"error": "bad request: for.name is required"}


# --- who may ask -------------------------------------------------------------------------------


@pytest.mark.parametrize("call", ["search", "mine", "downloads"])
async def test_a_guest_is_refused_everything(call):
    sherpa, _, sent = make()
    args = ("movie", "matrix") if call == "search" else ()
    with pytest.raises(Refused):
        await getattr(sherpa, call)(GUEST, *args)
    with pytest.raises(Refused):
        await getattr(sherpa, call)(JESS, *args)
    assert sent == []


async def test_a_guest_cannot_request():
    sherpa, _, sent = make()
    with pytest.raises(Refused):
        await sherpa.request(JESS, "movie", "movie:603")
    assert sent == []


@pytest.mark.parametrize("user", [PRIYA, MARCO, GUEST])
async def test_only_the_owner_gets_the_space_report(user):
    sherpa, _, sent = make()
    with pytest.raises(Refused):
        await sherpa.space(user)
    assert sent == []


@pytest.mark.usefixtures("from_tailscale")
async def test_the_owner_gets_the_space_report():
    sherpa, _, _ = make()
    report = await sherpa.space(OWNER)
    assert report["people"] and report["delete_first"][-1]["is_owner"] is True


# --- my requests -------------------------------------------------------------------------------


async def test_my_requests_never_shows_anyone_elses():
    sherpa, _, _ = make()
    await sherpa.search(PRIYA, "movie", "matrix")
    await sherpa.request(PRIYA, "movie", "movie:603")
    await sherpa.search(MARCO, "movie", "arrival")
    await sherpa.request(MARCO, "movie", "movie:329865")
    assert [r["title"] for r in await sherpa.mine(PRIYA)] == ["The Matrix"]
    # Marco is linked, so his earlier Discord request (Arcane) is in the same history
    assert [r["title"] for r in await sherpa.mine(MARCO)] == ["Arrival", "Arcane"]


async def test_my_requests_is_safe_against_a_sherpa_that_ignores_yeti_user_id():
    """A Sherpa without the patch answers with everyone's 25 most recent."""
    fake = FakeSherpa("t0ken", Clock())
    original = fake._requests

    async def unpatched(request):
        request.scope["query_string"] = b""  # drop the filter, as an old Sherpa would
        return await original(request)

    fake.asgi.router.routes[3].endpoint = unpatched
    sherpa, _, _ = make(fake)
    await sherpa.search(PRIYA, "movie", "matrix")
    await sherpa.request(PRIYA, "movie", "movie:603")
    rows = await sherpa.mine(PRIYA)
    assert [r["title"] for r in rows] == ["The Matrix"]
    assert [r["title"] for r in await sherpa.mine(OWNER)] == ["Severance"]  # his Discord one only


# --- requesting --------------------------------------------------------------------------------


async def test_a_book_without_a_format_asks_instead_of_sending():
    sherpa, _, sent = make()
    with pytest.raises(Refused, match="ebook or the audiobook"):
        await sherpa.request(PRIYA, "book", "book:hail-mary")
    assert sent == []


async def test_a_book_sends_its_format():
    sherpa, _, sent = make()
    await sherpa.search(PRIYA, "book", "hail")
    row = await sherpa.request(PRIYA, "book", "book:hail-mary", format="audiobook")
    assert body(sent[-1])["format"] == "audiobook" and row["kind"] == "book"


async def test_a_repeat_is_relayed_in_sherpas_own_words():
    sherpa, _, _ = make()
    await sherpa.search(PRIYA, "movie", "inception")
    with pytest.raises(ConnectorError, match=r"Inception \(2010\) was already requested by Priya"):
        await sherpa.request(MARCO, "movie", "movie:27205")


async def test_a_forgotten_ref_needs_the_query_and_works_with_it():
    clock = Clock()
    sherpa, fake, _ = make(FakeSherpa("t0ken", clock))
    await sherpa.search(PRIYA, "movie", "matrix")
    clock.now += MEMORY_SECONDS + 1
    with pytest.raises(ConnectorError, match="Search first"):
        await sherpa.request(PRIYA, "movie", "movie:603")
    row = await sherpa.request(PRIYA, "movie", "movie:603", query="matrix")
    assert row["title"] == "The Matrix"


async def test_requests_are_refused_when_the_connector_is_read_only():
    sherpa, _, sent = make(can_request=False)
    with pytest.raises(Refused, match="read-only"):
        await sherpa.request(PRIYA, "movie", "movie:603")
    assert sent == []


# --- errors ------------------------------------------------------------------------------------


async def test_a_wrong_token_is_a_safe_sentence_with_no_token_in_it():
    fake = FakeSherpa("right", Clock())
    sherpa, _, _ = make(fake)  # the client sends "t0ken"
    with pytest.raises(ConnectorError) as err:
        await sherpa.search(PRIYA, "movie", "matrix")
    assert "token" in str(err.value) and "t0ken" not in str(err.value)


async def test_an_unreachable_sherpa_is_a_safe_sentence():
    def opener() -> httpx2.AsyncClient:
        def refuse(request):
            raise httpx2.ConnectError("boom http://secret-host/", request=request)

        return httpx2.AsyncClient(transport=httpx2.MockTransport(refuse), base_url="http://x")

    with pytest.raises(ConnectorError) as err:
        await Sherpa(opener, fake=False).search(PRIYA, "movie", "matrix")
    assert str(err.value) == "I couldn't reach Sherpa."


async def test_the_contract_paths_and_codes_hold():
    fake = FakeSherpa("t0ken", Clock())
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=fake.asgi), base_url="http://x"
    ) as http:
        assert (await http.get("/health")).json() == {"ok": True}
        res = await http.get("/v1/search", params={"kind": "movie", "q": "dune"})
        assert res.status_code == 401 and res.json() == {"error": "unauthorised"}
        auth = {"Authorization": "Bearer t0ken"}
        assert (await http.delete("/v1/requests/1", headers=auth)).status_code in (404, 405)
        assert (await http.delete("/v1/request", headers=auth)).status_code == 405
        assert (
            await http.get("/v1/search", params={"kind": "tv", "q": "x"}, headers=auth)
        ).status_code == 400
        results = (
            await http.get("/v1/search", params={"kind": "movie", "q": "dune"}, headers=auth)
        ).json()["results"]
        assert len(results) == 2 and set(results[0]) == {
            "kind",
            "ref",
            "title",
            "year",
            "subtitle",
            "overview",
            "image",
            "in_library",
            "display",
        }
