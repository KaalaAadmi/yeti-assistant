"""Services, System and Usage: Arnav's alone, read only, and honest about what they can't know."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import httpx2
import pytest
from fastapi.testclient import TestClient

from tests.memory import boot, with_sign_in
from tests.test_permissions import ARNAV, JESS, MARCO, PRIYA
from yeti import backup, house_api
from yeti.clock import FixedClock
from yeti.connectors.registry import ConnectorStatus, Mode, Registry

PATHS = ["/v1/services", "/v1/system", "/v1/usage"]
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


@pytest.fixture
def house(make_settings, monkeypatch):
    async def up(*_):
        return None

    async def none(*_):
        return None, None

    monkeypatch.setattr(house_api, "ping_valkey", up)
    monkeypatch.setattr(house_api, "ping_litellm", up)
    monkeypatch.setattr(house_api, "spend_of", none)
    client, _, access = boot(make_settings, monkeypatch)
    with client:
        client.app.state.clock = FixedClock(NOW)
        yield client, access, monkeypatch


@pytest.mark.parametrize("headers", [PRIYA, MARCO, JESS, {}])
@pytest.mark.parametrize("path", PATHS + ["/v1/services/x", "/v1/system/restart"])
def test_to_anyone_else_these_paths_do_not_exist(house, headers, path):
    client, *_ = house
    unknown = client.get("/v1/no-such-thing", headers=headers)
    for method in ("get", "post"):
        got = client.request(method, path, headers=headers)
        assert (got.status_code, got.json()) == (unknown.status_code, unknown.json()), path


def test_services_lists_connectors_and_marks_the_made_up_scan(house):
    client, *_ = house
    got = client.get("/v1/services", headers=ARNAV).json()
    wardrobe = next(c for c in got["connectors"] if c["name"] == "wardrobe")
    assert wardrobe["connected"] is False and wardrobe["state"] == "fake"
    assert got["scan_available"] and got["demo"] and got["found"]
    assert not {"secret", "base_url", "token"} & set(wardrobe)


def test_no_scan_is_offered_outside_development(house):
    client, *_ = house
    client.app.state.settings = client.app.state.settings.model_copy(
        update={"connectors_live": ["wardrobe"]}
    )
    got = client.get("/v1/services", headers=ARNAV).json()
    assert got["scan_available"] is False and got["found"] == []


def test_one_dead_service_is_a_down_row_that_says_nothing_about_why(house):
    client, _, monkeypatch = house

    async def broken(*_):
        raise RuntimeError("redis://:hunter2@10.0.0.1 refused")

    monkeypatch.setattr(house_api, "ping_valkey", broken)
    got = client.get("/v1/system", headers=ARNAV)
    rows = {r["name"]: r["up"] for r in got.json()["checks"]}
    assert rows == {"Database": True, "Valkey": False, "Model gateway": True}
    assert "hunter2" not in got.text and "refused" not in got.text


@pytest.mark.parametrize(
    "held, want",
    [
        (None, None),
        ('{"at": "2026-12-22T02:30:00+00:00", "ok": true, "step": null,'
         ' "ok_at": "2026-12-22T02:30:00+00:00"}',
         {"ok": True, "step": None}),
        ('{"at": "2026-12-22T02:30:00+00:00", "ok": false, "step": "vault", "ok_at": null}',
         {"ok": False, "step": "vault"}),
        # only a step the job can name is passed on
        ('{"at": "2026-12-22T02:30:00+00:00", "ok": false, "step": "/srv/x", "ok_at": null}',
         {"ok": False, "step": "unknown"}),
        ("not json", None),
        # the job stopped reporting: an old good night is not a good backup (26 hours)
        ('{"at": "2026-12-20T02:30:00+00:00", "ok": true, "step": null, "ok_at": null}',
         {"ok": False, "step": "schedule"}),
    ],
)  # fmt: skip
def test_system_shows_the_last_backup_as_the_job_reported_it(house, held, want):
    client, *_ = house
    assert client.get("/v1/system", headers=ARNAV).json()["backup"] is None
    if held:
        asyncio.run(client.app.state.bus.set(backup.STATUS, held, 60))
    got = client.get("/v1/system", headers=ARNAV).json()["backup"]
    if want is None:
        assert got is None
    else:
        assert got["at"].startswith("2026-12-2") and want.items() <= got.items()


def turn(access, role, data_class, at, text="secret words"):
    access.turns[uuid4()] = dict(
        model_role=role, data_class=data_class, created_at=at, input_text=text, reply_text=text
    )


def test_usage_counts_this_dublin_month_and_never_shows_words(house):
    client, access, _ = house
    turn(access, "yeti-fast", "public", NOW)
    turn(access, "yeti-private", "private", NOW)
    turn(access, "yeti-fast", "public", datetime(2026, 11, 30, 23, 59, tzinfo=UTC))
    got = client.get("/v1/usage", headers=ARNAV)
    body = got.json()
    assert (body["month"], body["turns"], body["private_turns"]) == ("2026-12", 2, 1)
    assert body["roles"] == [
        {"role": "yeti-fast", "turns": 1},
        {"role": "yeti-private", "turns": 1},
    ]
    assert body["spend_usd"] is None and body["budget_usd"] is None  # unknown, never 0
    assert "secret" not in got.text


async def test_a_key_that_keeps_no_spend_is_unknown_not_zero(monkeypatch):
    real = httpx2.AsyncClient
    answer = httpx2.MockTransport(lambda _: httpx2.Response(200, json={"info": {}}))
    monkeypatch.setattr(house_api.httpx2, "AsyncClient", lambda **kw: real(transport=answer))
    monkeypatch.setattr(house_api, "litellm_api_key", lambda *_: "k")
    st = SimpleNamespace(settings=SimpleNamespace(litellm_base_url="http://gw"), credentials=None)
    assert await house_api.spend_of(st) == (None, None)


def test_usage_shows_litellms_own_figures(house):
    client, _, monkeypatch = house

    async def spent(*_):
        return 1.25, 20.0

    monkeypatch.setattr(house_api, "spend_of", spent)
    got = client.get("/v1/usage", headers=ARNAV).json()
    assert (got["spend_usd"], got["budget_usd"]) == (1.25, 20.0)


@pytest.mark.parametrize(
    "mode,connected", [(m, m in (Mode.LIVE, Mode.LIVE_READ_ONLY)) for m in Mode]
)
def test_only_live_connectors_count_as_connected(mode, connected):
    registry = Registry({"tfi": ConnectorStatus("tfi", mode, None)})
    assert house_api.rows(SimpleNamespace(registry=registry))[0].connected is connected


def test_a_path_prefix_in_front_of_core_opens_nothing(house):
    """Behind `--root-path /api` the request path starts with the prefix."""
    client, *_ = house
    users = client.app.state.users
    with with_sign_in(TestClient(client.app, root_path="/api"), users) as behind:
        behind.app.state.clock = FixedClock(NOW)
        for path in PATHS:
            assert behind.get(f"/api{path}", headers=MARCO).status_code == 404, path


REFRESH = "/v1/system/timetable/refresh"


@pytest.mark.parametrize("headers", [PRIYA, MARCO, JESS, {}])
def test_only_the_owner_can_refresh_the_timetable(house, headers):
    client, *_ = house
    unknown = client.post("/v1/no-such-thing", headers=headers)
    got = client.post(REFRESH, headers=headers)
    assert (got.status_code, got.json()) == (unknown.status_code, unknown.json())
    assert client.app.state.timetable._state.requested_at is None


def test_system_says_how_old_the_timetable_is_and_a_press_says_checking(house):
    client, *_ = house
    before = client.get("/v1/system", headers=ARNAV).json()["timetable"]
    assert before == {
        "mode": "demo", "checking": False, "result": None,
        "dated": None, "version": None, "checked_at": None,
    }  # fmt: skip
    pressed = client.post(REFRESH, headers=ARNAV)
    assert pressed.status_code == 200 and pressed.json()["checking"] is True
    assert client.get("/v1/system", headers=ARNAV).json()["timetable"]["checking"] is True


def test_a_timetable_that_cannot_be_read_leaves_the_rest_of_system(house):
    client, *_ = house

    async def broken():
        raise OSError("gone")

    client.app.state.timetable.state = broken
    got = client.get("/v1/system", headers=ARNAV)
    assert got.status_code == 200 and got.json()["timetable"] is None
