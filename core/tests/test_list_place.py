"""A list shows the place it reminds at (Q88 c), and only from reminders this person may see."""

from uuid import UUID

from tests.test_day import ARNAV, MARCO, world  # noqa: F401 (the fixture)


def places(c, who):
    return {x["name"]: x["place"] for x in c.get("/v1/lists", headers=who).json()}


def test_a_list_shows_the_place_of_your_own_shop_reminder(world):  # noqa: F811
    c, st, tape, owner, run = world
    shared = c.get("/v1/lists", headers=ARNAV).json()[0]
    assert shared["place"] is None
    run(
        lambda: st.reminders.create(
            owner, "Shopping", zone="Tesco", event="arrive", list_id=UUID(shared["id"])
        )
    )
    assert places(c, ARNAV)[shared["name"]] == "Tesco"
    assert places(c, MARCO)[shared["name"]] is None  # Arnav's own reminder, not the house's
