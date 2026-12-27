"""Q100: what the owner can do to other people's things works from Tailscale and nowhere else."""

# ruff: noqa: F811  (the imported `prod` and `clock` fixtures)

import ast
import asyncio
from collections import Counter
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from tests.test_limits import CADDY, CLOUDFLARED, clock, prod, signed  # noqa: F401  (fixtures)
from yeti import live, reach
from yeti.auth import User

TAILNET, OUTSIDE = "100.64.0.1", "203.0.113.7"


def tunnelled(app, idp, sub):
    client = signed(app, idp, sub, CLOUDFLARED)
    client.headers["cf-connecting-ip"] = OUTSIDE
    return client


def person(users, role):
    return next(u for u in users.users.values() if u.role == role)


def both(app, idp):
    """The owner from Tailscale, and the same owner down the tunnel."""
    return signed(app, idp, "arnav", TAILNET), tunnelled(app, idp, "arnav")


def test_another_persons_request_conversation_and_history(prod):
    app, users, idp = prod
    home, away = both(app, idp)
    priya = signed(app, idp, "priya")
    answer = priya.post("/v1/chat", json={"message": "hello there"})
    assert answer.status_code == 200
    who = person(users, "partner")
    (mine,) = priya.get("/v1/conversations").json()
    turns = priya.get(f"/v1/conversations/{mine['id']}").json()
    turn = turns[0]["id"]
    for path in (f"/v1/conversations/{mine['id']}", f"/v1/requests/{turn}"):
        assert home.get(path).status_code == 200, path
        assert away.get(path).status_code == 404, path
    path = f"/v1/history?person={who.id}"
    assert home.get(path).status_code == 200
    assert away.get(path).status_code == 403
    assert {t["user_id"] for t in home.get("/v1/history").json()} == {str(who.id)}
    assert away.get("/v1/history").json() == []  # arnav has none of their own


def test_me_says_whether_this_request_came_over_tailscale(prod):
    """The apps use it to say "turn on Tailscale" instead of failing. About the caller only."""
    app, _, idp = prod
    home, away = both(app, idp)
    priya, priya_away = signed(app, idp, "priya", TAILNET), tunnelled(app, idp, "priya")
    for client, want in ((home, True), (away, False), (priya, True), (priya_away, False)):
        assert client.get("/v1/me").json()["via_tailscale"] is want


def test_another_persons_phone_and_passkey(prod):
    app, users, idp = prod
    home, away = both(app, idp)
    who = person(users, "partner")
    access = app.state.access
    phone = asyncio.run(access.add_phone_key(who.id, "ios", "key"))
    listed = f"/v1/devices?person={who.id}"
    assert away.get(listed).status_code == 403
    assert away.get("/v1/devices").json() == []
    assert [p["id"] for p in home.get(listed).json()] == [str(phone)]
    token = f"/v1/devices/{phone}/push-token"
    assert away.put(token, json={"token": "ab" * 32}).status_code == 404
    assert away.delete(token).status_code == 404
    assert away.delete(f"/v1/devices/{phone}").status_code == 404
    assert home.put(token, json={"token": "ab" * 32}).status_code == 200
    assert home.delete(token).status_code == 204
    assert home.delete(f"/v1/devices/{phone}").status_code == 204


def test_another_persons_passkey_stays_through_the_tunnel(prod):
    app, users, idp = prod
    home, away = both(app, idp)
    who = person(users, "partner")
    access = app.state.access
    stored = '{"credential_id": "AAAA", "public_key": "AAAA", "sign_count": 0}'
    asyncio.run(access.add_passkey(who.id, stored))
    (key,) = asyncio.run(access.passkeys_of(who.id))
    path = f"/v1/passkeys/{key.device_id}"
    assert away.delete(path).status_code == 404
    assert home.delete(path).status_code == 204


def test_any_rooms_access_list(prod):
    app, users, idp = prod
    home, away = both(app, idp)
    rooms = app.state.rooms

    async def private_room():
        room = await rooms.upsert_room(str(uuid4()), "Study")
        return await rooms.set_privacy(room.id, person(users, "partner").id)

    room = asyncio.run(private_room())
    marco = person(users, "flatmate")
    body = {"user_id": str(marco.id)}
    assert away.put(f"/v1/home/rooms/{room.id}/access", json=body).status_code == 403
    assert home.put(f"/v1/home/rooms/{room.id}/access", json=body).status_code == 200
    assert away.delete(f"/v1/home/rooms/{room.id}/access/{marco.id}").status_code == 403
    assert home.delete(f"/v1/home/rooms/{room.id}/access/{marco.id}").status_code == 200


def test_a_house_reminder_and_a_shared_note_someone_else_made(prod):
    app, _, idp = prod
    home, away = both(app, idp)
    priya = signed(app, idp, "priya")
    due = (app.state.clock() + timedelta(days=2)).isoformat()
    made = priya.post("/v1/reminders", json={"text": "bins", "when": due, "person": "house"})
    assert made.status_code in (200, 201), made.text
    path = f"/v1/reminders/{made.json()['id']}"
    assert away.delete(path).status_code == 400
    assert home.delete(path).status_code in (200, 204)
    note = priya.post("/v1/notes", json={"title": "Bins", "body": "Tuesday", "scope": "shared"})
    assert note.status_code in (200, 201), note.text
    seen = {c: c.get("/v1/notes").json()[0]["can_delete"] for c in (home, away)}
    assert seen == {home: True, away: False}


def test_owner_only_live_events(prod):
    """The socket carries what happened to other people: not down the tunnel."""
    owner = User(uuid4(), "Arnav", "owner")
    event = {"type": "presence.changed"}
    for tailnet, heard in ((True, True), (False, False)):
        token = reach.from_tailnet.set(tailnet)
        assert live.visible_to(owner, event) is heard
        reach.from_tailnet.reset(token)


def test_nothing_reaches_others_unless_a_request_said_so():
    assert reach.reaches_others(User(uuid4(), "Arnav", "owner")) is False


# Every place core compares someone's role with "owner", outside `reach.py`. None of these gives
# any reach over another person's things. A new one fails here: send it through `reaches_others`,
# or add it with why it needs no such thing.
NOT_REACH = {
    "auth.require_owner": "guards only Tailscale-only routes (test_network)",
    "owner_only.owner_only": "the same, by path",
    "policy.may_use": "which tools a role has",
    "connectors/home_assistant.role_may": "which devices a role may use",
    "connectors/sherpa.Sherpa.discord_id": "the owner's own Discord id",
    "wardrobe.Wardrobe.engine": "the owner's own wardrobe",
    "wardrobe.Wardrobe.due": "the owner's own wardrobe",
    "wardrobe_api.make_router.discord_buy_check": "the owner's own wardrobe",
    "main.create_app.chat": "the owner's own photos",
    "main.create_app.shares_notes": "what a role may write to the house's notes",
    "main.create_app.existing_person": "about the person named, not the caller",
    "home.make_private": "about the person named, not the caller",
    "home_routines.HomeRoutines.check": "labels the approval of the person who decides",
    "invites_api.changeable": "about the person named, not the caller",
    "routines.Routines.on_by_default": "the owner's own routines",
    "discord_links.DiscordLinks.unlink": "refuses the owner something",
    "mornings_api.make_router.shown": "the owner's own messages",
    "outbox.Outbox.dm_linked": "the owner's own messages",
    "outbox.Outbox.pending": "the owner's own messages",
    # fetching the owner: to tell them something, ask them, or know it is them speaking
    "auth.discord_caller": "the owner speaking through Discord, as themself",
    "backup.watch": "who is told",
    "timetable.selection": "the owner's own stops",
    "gate.Gate._ask": "who is asked to approve",
    "limits._person": "whose bucket a call counts in",
    "lists.Lists.delete_for_app": "who is told",
    "memory_import.main": "the owner's own notes, into their own bank",
    "main.build_brain.link_owner": "who is told",
    "main.build_brain.proposed": "whose vault it is",
    "main.create_app.post_home_action": "who is asked to approve",
}


MORE_THAN_ONCE = {"home_routines.HomeRoutines.check": 2}


def mentions_owner(node) -> bool:
    if isinstance(node, ast.Constant):
        return node.value == "owner"
    return isinstance(node, ast.Tuple | ast.List | ast.Set) and any(map(mentions_owner, node.elts))


def role_checks(tree, prefix):
    """One entry per check: comparing or matching a role with "owner", and fetching the owner."""

    def walk(node, names):
        for child in ast.iter_child_nodes(node):
            inner = names
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                inner = [*names, child.name]
            found = False
            if isinstance(child, ast.Compare):
                sides = [child.left, *child.comparators]
                role = any("role" in ast.unparse(s) for s in sides)
                found = role and any(map(mentions_owner, sides))
            elif isinstance(child, ast.Match) and "role" in ast.unparse(child.subject):
                found = any('"owner"' in ast.dump(c.pattern).replace("'", '"') for c in child.cases)
            elif isinstance(child, ast.Call) and getattr(child.func, "attr", "") == "by_role":
                found = any(map(mentions_owner, child.args))
            if found:
                yield f"{prefix}.{'.'.join(names)}"
            yield from walk(child, inner)

    yield from walk(tree, [])


@pytest.mark.parametrize(
    "source",
    [
        'user.role == "owner"',
        'user.role in ("owner", "partner")',
        'match user.role:\n case "owner":\n  pass',
        'users.by_role("owner")',
    ],
)
def test_the_guard_sees_each_way_of_asking(source):
    assert list(role_checks(ast.parse(source), "x")) == ["x."]


def test_the_owners_role_is_checked_for_reach_only_in_reach():
    root = Path(__file__).parents[1] / "yeti"
    found = Counter()
    for file in root.rglob("*.py"):
        name = file.relative_to(root).with_suffix("").as_posix()
        if name != "reach" and not name.startswith("evals/"):
            found.update(role_checks(ast.parse(file.read_text()), name))
    assert found == Counter({name: 1 for name in NOT_REACH} | MORE_THAN_ONCE)
