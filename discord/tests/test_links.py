"""`/link` and `/unlink` on fakes: no Discord, no network."""

import json

import httpx2
import pytest

from yeti_discord import links
from yeti_discord.client import CoreClient

SAM = {"id": "p1", "display_name": "Sam"}


class Core:
    def __init__(self, members=(SAM,), link=(True, ""), unlink=(True, ""), down=False):
        self.calls, self._members, self._link, self._unlink = [], list(members), link, unlink
        self.down = down

    async def members(self, who):
        self.calls.append(("members", who))
        if self.down:
            raise httpx2.ConnectError("down")
        return self._members

    async def link(self, who, person_id, name):
        self.calls.append(("link", who, person_id, name))
        if self.down:
            raise httpx2.ConnectError("down")
        return self._link

    async def unlink(self, who):
        self.calls.append(("unlink", who))
        if self.down:
            raise httpx2.ConnectError("down")
        return self._unlink


async def test_the_menu_lists_the_household_and_belongs_to_who_asked():
    words, names = await links.choices(Core(), "42")
    assert words == links.PICK and names == [SAM]
    assert links.menu_owner(links.menu_id("42")) == "42"


async def test_an_empty_household_or_a_down_core_gives_words_and_no_menu():
    assert await links.choices(Core(members=()), "42") == (links.NOBODY, [])
    assert await links.choices(Core(down=True), "42") == (links.DOWN, [])


async def test_picking_a_name_asks_core_as_the_person_who_picked():
    core = Core()
    assert await links.pick(core, "42", links.menu_id("42"), "p1", "sam#1") == links.ASKED
    assert core.calls == [("link", "42", "p1", "sam#1")]


async def test_someone_elses_click_on_the_menu_is_ignored_and_core_hears_nothing():
    core = Core()
    assert await links.pick(core, "99", links.menu_id("42"), "p1", "eve") is None
    assert await links.pick(core, "42", "link", "p1", "x") is None  # a menu with no owner
    assert await links.pick(core, "42", "office:a:b:c", "p1", "x") is None
    assert core.calls == []


async def test_a_refusal_says_core_s_plain_reason_and_never_who_is_linked_to_whom():
    core = Core(link=(False, "That account is already linked."))
    said = await links.pick(core, "42", links.menu_id("42"), "p1", "sam")
    assert said == "That account is already linked."
    assert "Sam" not in said
    blank = Core(link=(False, ""))
    assert await links.pick(blank, "42", links.menu_id("42"), "p1", "sam") == links.REFUSED


async def test_a_down_core_says_so_on_pick_and_unlink():
    assert await links.pick(Core(down=True), "42", links.menu_id("42"), "p1", "s") == links.DOWN
    assert await links.unlink(Core(down=True), "42") == links.DOWN


async def test_unlink_says_done_or_core_s_reason():
    assert await links.unlink(Core(), "42") == links.UNLINKED
    assert await links.unlink(Core(unlink=(False, "That account isn't linked.")), "42") == (
        "That account isn't linked."
    )


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (201, {"id": "r"}, (True, "")),
        (409, {"detail": "Nope."}, (False, "Nope.")),
        (500, {}, (False, "")),
    ],
)
async def test_the_client_posts_a_link_as_the_account_and_reads_the_reason(status, body, expected):
    seen = {}

    def respond(request: httpx2.Request) -> httpx2.Response:
        seen.update(user=request.headers["x-discord-user-id"], body=json.loads(request.content))
        return httpx2.Response(status, json=body)

    http = httpx2.AsyncClient(base_url="http://core", transport=httpx2.MockTransport(respond))
    assert await CoreClient("http://core", "tok", http).link("42", "p1", "sam#1") == expected
    assert seen == {"user": "42", "body": {"person_id": "p1", "discord_name": "sam#1"}}


async def test_the_client_reads_the_members_and_unlinks_as_the_account():
    paths = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        paths.append((request.method, request.url.path, request.headers["x-discord-user-id"]))
        return httpx2.Response(200, json=[SAM]) if request.method == "GET" else httpx2.Response(204)

    http = httpx2.AsyncClient(base_url="http://core", transport=httpx2.MockTransport(respond))
    core = CoreClient("http://core", "tok", http)
    assert await core.members("42") == [SAM]
    assert await core.unlink("42") == (True, "")
    assert paths == [("GET", "/v1/discord/members", "42"), ("POST", "/v1/discord/unlink", "42")]
