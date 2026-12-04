"""Media over the web API and from Discord: every request says who it is for."""

from dataclasses import replace

from tests.memory import boot
from tests.test_chat import Models, calls_tool, events
from tests.test_discord_entry import TOKEN, bot

ARNAV = {"X-Dev-User": "owner"}
PRIYA = {"X-Dev-User": "partner"}
MARCO = {"X-Dev-User": "flatmate"}
JESS = {"X-Dev-User": "guest"}
MATRIX = {"kind": "movie", "ref": "movie:603", "query": "matrix"}


def test_an_api_request_is_filed_under_the_person_with_their_own_id_never_arnavs(
    make_settings, monkeypatch
):
    client, users, _ = boot(make_settings, monkeypatch)
    with client:
        me = client.get("/v1/me", headers=PRIYA).json()
        res = client.post("/v1/media/requests", json=MATRIX, headers=PRIYA)
        assert res.status_code == 201
        row = res.json()["request"]
        assert row["yeti_user_id"] == me["id"] and row["requested_by_name"] == "Priya"
        assert row["requested_by"] is None  # no Discord, so not Arnav's id either
        mine = client.get("/v1/media/requests", headers=PRIYA).json()["requests"]
        assert [r["title"] for r in mine] == ["The Matrix"]
        assert client.get("/v1/media/requests", headers=ARNAV).json()["requests"] == []


def test_search_downloads_and_my_requests_work_and_a_repeat_is_a_422_in_sherpas_words(
    make_settings, monkeypatch
):
    client, *_ = boot(make_settings, monkeypatch)
    with client:
        found = client.get("/v1/media/search", params={"kind": "movie", "q": "dune"}, headers=MARCO)
        assert [r["year"] for r in found.json()["results"]] == [2021, 1984]
        assert client.get("/v1/media/downloads", headers=MARCO).json()["downloads"][0]["title"]
        again = client.post(
            "/v1/media/requests",
            json={"kind": "movie", "ref": "movie:27205", "query": "inception"},
            headers=MARCO,
        )
        assert again.status_code == 422 and "already requested by Priya" in again.json()["detail"]


def test_a_book_needs_its_format(make_settings, monkeypatch):
    client, *_ = boot(make_settings, monkeypatch)
    with client:
        body = {"kind": "book", "ref": "book:hail-mary", "query": "hail"}
        no = client.post("/v1/media/requests", json=body, headers=PRIYA)
        assert no.status_code == 400 and "ebook or the audiobook" in no.json()["detail"]
        yes = client.post("/v1/media/requests", json={**body, "format": "ebook"}, headers=PRIYA)
        assert yes.status_code == 201


def test_only_arnav_gets_the_space_report_and_a_guest_gets_nothing(make_settings, monkeypatch):
    client, *_ = boot(make_settings, monkeypatch)
    with client:
        assert client.get("/v1/media/space", headers=ARNAV).json()["delete_first"]
        for who in (PRIYA, MARCO, JESS):
            assert client.get("/v1/media/space", headers=who).status_code == 403
        for path in ("/v1/media/requests", "/v1/media/downloads"):
            assert client.get(path, headers=JESS).status_code == 403
        assert client.post("/v1/media/requests", json=MATRIX, headers=JESS).status_code == 403


def test_a_request_is_in_the_command_log(make_settings, monkeypatch):
    client, _, access = boot(make_settings, monkeypatch)
    with client:
        client.post("/v1/media/requests", json=MATRIX, headers=PRIYA)
    assert [(c["server"], c["tool"]) for c in access.calls] == [("media", "RequestMedia")]


def test_a_discord_request_carries_the_linked_persons_discord_id(make_settings, monkeypatch):
    ask = calls_tool("request_media", {**MATRIX}, "Requested.")
    client, users, _ = boot(
        make_settings,
        monkeypatch,
        models=Models(ask),
        yeti_discord_service_token=TOKEN,
        discord_owner_id="111",
    )
    with client:
        marco = next(u for u in users.users.values() if u.role == "flatmate")
        users.linked = {"333": replace(marco, discord_id="333")}
        res = client.post("/v1/chat", json={"message": "get the matrix"}, headers=bot("333"))
        assert events(res.text)[-1][0] == "done"
        row = client.app.state.fake_sherpa.rows[-1]
        assert row["requested_by"] == 333 and row["yeti_user_id"] == str(marco.id)


def test_arnav_on_discord_sends_his_id_and_an_unlinked_account_cannot_request(
    make_settings, monkeypatch
):
    ask = calls_tool("request_media", {**MATRIX}, "Requested.")
    client, users, _ = boot(
        make_settings,
        monkeypatch,
        models=Models(ask),
        yeti_discord_service_token=TOKEN,
        discord_owner_id="111",
    )
    with client:
        sherpa = client.app.state.fake_sherpa
        before = len(sherpa.rows)
        client.post("/v1/chat", json={"message": "get the matrix"}, headers=bot("999"))
        assert len(sherpa.rows) == before  # a guest has no media tool
        client.post("/v1/chat", json={"message": "get the matrix"}, headers=bot("111"))
        owner = next(u for u in users.users.values() if u.role == "owner")
        row = sherpa.rows[-1]
        assert row["requested_by"] == 111 and row["yeti_user_id"] == str(owner.id)
