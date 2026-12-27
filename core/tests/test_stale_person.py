"""A change to someone's role or grants names the version of them it was made from."""

from tests.memory import boot, set_person

ARNAV = {"X-Dev-User": "owner"}


def marco(client):
    return next(
        p for p in client.get("/v1/people", headers=ARNAV).json() if p["role"] == "flatmate"
    )


def patch(client, person, **body):
    return client.patch(f"/v1/people/{person['id']}", json=body, headers=ARNAV)


def test_a_change_made_from_a_stale_page_is_refused_with_409(make_settings, monkeypatch):
    client, _, _ = boot(make_settings, monkeypatch)
    with client:
        seen = marco(client)
        set_person(client, seen["id"], grants=["shared_lists"])  # someone approved a grant since
        got = patch(client, seen, grants=[], version=seen["version"])
        assert got.status_code == 409
        assert got.json()["detail"] == (
            "Marco changed since this page was loaded, so nothing was asked. Check and try again."
        )
        assert client.get("/v1/approvals", headers=ARNAV).json() == []
        fresh = marco(client)
        assert fresh["version"] != seen["version"]
        assert patch(client, fresh, grants=[], version=fresh["version"]).status_code == 200


def test_a_role_change_since_the_page_loaded_is_refused_too(make_settings, monkeypatch):
    client, _, _ = boot(make_settings, monkeypatch)
    with client:
        seen = marco(client)
        set_person(client, seen["id"], fields={"role": "partner"})
        got = patch(client, seen, role="guest", version=seen["version"])
        assert got.status_code == 409


def test_a_role_or_grant_change_with_no_version_is_refused(make_settings, monkeypatch):
    client, _, _ = boot(make_settings, monkeypatch)
    with client:
        person = marco(client)
        assert patch(client, person, grants=["shared_lists"]).status_code == 409
        assert patch(client, person, role="partner").status_code == 409
        assert patch(client, person, email="m@example.test").status_code == 200
