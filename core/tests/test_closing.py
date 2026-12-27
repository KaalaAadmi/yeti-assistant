"""Closing idle conversations: summary written, facts kept for the right person only."""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from tests.conftest import MemoryUsers
from tests.test_chat import FLATMATE, GUEST, OWNER, PARTNER
from yeti.closing import Closer, MemoryClosing, keep
from yeti.memory import FakeBackend, Memory
from yeti.models import FAST, PRIVATE
from yeti.prompts import default_prompts

NOW = datetime(2026, 11, 20, 18, 0, tzinfo=UTC)


class Models:
    """The summariser runs once, not streamed: a model that answers with `payload`."""

    def __init__(self, payload):
        self.payload, self.roles = payload, []

    def model(self, role):
        self.roles.append(role)
        payload = self.payload
        if isinstance(payload, Exception):

            async def boom(messages, info):
                raise payload

            return FunctionModel(boom)
        text = payload if isinstance(payload, str) else json.dumps(payload)
        return FunctionModel(lambda messages, info: ModelResponse(parts=[TextPart(text)]))


def setup(reply, *, models=True):
    users = MemoryUsers()
    users.users = {u.id: u for u in (OWNER, PARTNER, FLATMATE, GUEST)}
    store, backend = MemoryClosing(), FakeBackend()
    src = Models(reply)
    closer = Closer(
        store, users, Memory(backend), default_prompts(), lambda: src if models else None
    )
    return closer, store, backend, src


def turns(*pairs, data_class="personal"):
    return [dict(input_text=a, reply_text=b, data_class=data_class) for a, b in pairs]


def facts(*items, tag="personal"):
    return {
        "title": "Tea",
        "summary": "Talked about tea.",
        "facts": [dict(fact=f, kind="new", tag=tag) for f in items],
    }


async def test_a_routines_own_turns_are_never_summarised_into_memory():
    closer, store, backend, _ = setup(facts("Likes a dim bedroom"))
    cid = uuid4()
    store.add(cid, PARTNER.id, "routine", NOW - timedelta(days=1), turns(("routine: x", "Done")))
    assert await closer.run_once(NOW) == 0 and not store.convs[cid]["closed"]


async def test_an_idle_text_conversation_is_closed_summarised_and_its_facts_kept():
    closer, store, backend, _ = setup(facts("Prefers the Luas when it rains"))
    cid = uuid4()
    store.add(
        cid, PARTNER.id, "web", NOW - timedelta(hours=7), turns(("I hate the bus in rain", "Noted"))
    )
    assert await closer.run_once(NOW) == 1
    conv = store.convs[cid]
    assert conv["closed"] and conv["title"] == "Tea" and conv["summary"] == "Talked about tea."
    assert list(backend.banks[f"person-{PARTNER.id}"].values()) == [
        "Prefers the Luas when it rains"
    ]


async def test_voice_closes_after_five_minutes_and_text_waits_six_hours():
    closer, store, _, _ = setup(facts())
    voice, text = uuid4(), uuid4()
    store.add(voice, PARTNER.id, "voice", NOW - timedelta(minutes=6), turns(("hi", "hello")))
    store.add(text, PARTNER.id, "web", NOW - timedelta(hours=1), turns(("hi", "hello")))
    assert await closer.run_once(NOW) == 1
    assert store.convs[voice]["closed"] and not store.convs[text]["closed"]


async def test_facts_are_filed_only_in_the_speakers_own_bank():
    closer, store, backend, _ = setup(facts("Likes tea", "Marco is allergic to nuts"))
    store.add(uuid4(), PARTNER.id, "web", NOW - timedelta(hours=7), turns(("about Marco", "ok")))
    await closer.run_once(NOW)
    assert [k for k, v in backend.banks.items() if v] == [f"person-{PARTNER.id}"]
    assert list(backend.banks[f"person-{PARTNER.id}"].values()) == ["Likes tea"]  # Marco's dropped


async def test_a_health_fact_is_kept_only_when_the_person_said_remember():
    closer, store, backend, _ = setup(facts("Takes medication for blood pressure"))
    store.add(uuid4(), PARTNER.id, "web", NOW - timedelta(hours=7), turns(("my meds", "ok")))
    await closer.run_once(NOW)
    assert backend.banks.get(f"person-{PARTNER.id}", {}) == {}
    store.add(
        uuid4(),
        PARTNER.id,
        "web",
        NOW - timedelta(hours=7),
        turns(("remember I take medication", "ok")),
    )
    await closer.run_once(NOW)
    assert len(backend.banks[f"person-{PARTNER.id}"]) == 1


def test_keep_rules():
    assert keep("Likes tea", others=["Marco"], said_remember=False)
    assert not keep("marco likes tea", others=["Marco"], said_remember=False)
    assert keep("Marcos", others=["Marco"], said_remember=False)  # a whole word only
    assert not keep("Has a diagnosis of asthma", others=[], said_remember=False)
    assert keep("Has a diagnosis of asthma", others=[], said_remember=True)


async def test_a_private_conversation_is_summarised_on_yeti_private():
    closer, store, _, src = setup(facts())
    store.add(
        uuid4(),
        PARTNER.id,
        "web",
        NOW - timedelta(hours=7),
        turns(("x", "y"), data_class="private"),
    )
    await closer.run_once(NOW)
    assert src.roles == [PRIVATE]
    store.add(uuid4(), PARTNER.id, "web", NOW - timedelta(hours=7), turns(("x", "y")))
    await closer.run_once(NOW)
    assert src.roles[-1] == FAST


async def test_a_retry_replaces_a_fact_and_never_doubles_it():
    closer, store, backend, _ = setup(facts("Likes tea"))
    cid = uuid4()
    store.add(cid, PARTNER.id, "web", NOW - timedelta(hours=7), turns(("tea please", "ok")))
    await closer.run_once(NOW)
    store.convs[cid]["closed"] = False  # as if the close was lost after the facts were filed
    await closer.run_once(NOW)
    assert len(backend.banks[f"person-{PARTNER.id}"]) == 1


async def test_an_update_replaces_the_old_fact_by_its_text():
    closer, store, backend, _ = setup(
        {
            "title": "t",
            "summary": "s",
            "facts": [dict(fact="Likes coffee now", kind="update", replaces="Likes tea")],
        }
    )
    await closer.memory.retain(PARTNER, "Likes tea")
    store.add(uuid4(), PARTNER.id, "web", NOW - timedelta(hours=7), turns(("coffee now", "ok")))
    await closer.run_once(NOW)
    assert list(backend.banks[f"person-{PARTNER.id}"].values()) == ["Likes coffee now"]


async def test_a_guest_conversation_is_closed_with_nothing_filed():
    closer, store, backend, src = setup(facts("Likes tea"))
    store.add(uuid4(), GUEST.id, "web", NOW - timedelta(hours=7), turns(("hi", "hello")))
    await closer.run_once(NOW)
    assert not any(backend.banks.values()) and src.roles == []


async def test_a_model_that_is_not_json_closes_with_no_facts_and_a_failure_is_retried_later():
    closer, store, backend, _ = setup("sorry, no idea")
    cid = uuid4()
    store.add(cid, PARTNER.id, "web", NOW - timedelta(hours=7), turns(("hi", "hello")))
    await closer.run_once(NOW)
    assert store.convs[cid]["closed"] and not any(backend.banks.values())

    failing, store2, _, _ = setup("x")
    failing.models = lambda: Models(RuntimeError("gateway down"))
    cid2 = uuid4()
    store2.add(cid2, PARTNER.id, "web", NOW - timedelta(hours=7), turns(("hi", "hello")))
    assert await failing.run_once(NOW) == 0 and not store2.convs[cid2]["closed"]
    assert await failing.run_once(NOW + timedelta(minutes=1)) == 0  # waits before trying again
    failing.models = lambda: Models(facts())
    assert await failing.run_once(NOW + timedelta(minutes=11)) == 1


async def test_nothing_runs_while_models_are_not_set_up():
    closer, store, _, _ = setup(facts(), models=False)
    store.add(uuid4(), PARTNER.id, "web", NOW - timedelta(hours=7), turns(("hi", "hello")))
    assert await closer.run_once(NOW) == 0


async def test_the_postgres_close_sets_closed_at_and_a_new_message_reopens_it():
    import pytest

    asyncpg = pytest.importorskip("asyncpg")
    from yeti.closing import PgClosing
    from yeti.settings import load_settings

    try:
        pool = await asyncpg.create_pool(load_settings().asyncpg_dsn, min_size=1, max_size=1)
    except (OSError, asyncpg.PostgresError, ValueError, SystemExit):  # or no .env
        pytest.skip("no development database")
    uid, cid = uuid4(), uuid4()
    try:
        if not await pool.fetchval(
            "SELECT 1 FROM information_schema.columns WHERE column_name = 'closed_at'"
        ):
            pytest.skip("closed_at is not migrated")
        if not await pool.fetchval(
            "SELECT 1 FROM information_schema.columns WHERE column_name = 'read_web'"
        ):
            pytest.skip("read_web is not migrated (run migration 16 on the dev database)")
        await pool.execute(
            "INSERT INTO users (id, display_name, role) VALUES ($1, 'Closer', 'flatmate')", uid
        )
        await pool.execute(
            "INSERT INTO conversations (id, user_id, channel, last_at)"
            " VALUES ($1, $2, 'web', now() - interval '7 hours')",
            cid,
            uid,
        )
        await pool.execute(
            "INSERT INTO turns (id, conversation_id, user_id, channel, input_text, reply_text,"
            " status) VALUES ($1, $2, $3, 'web', 'tea please', 'ok', 'ok')",
            uuid4(),
            cid,
            uid,
        )
        await pool.execute(
            "UPDATE conversations SET closed_at = now() WHERE closed_at IS NULL AND id <> $1", cid
        )
        store = PgClosing(pool)
        # the shared dev database may hold many open conversations: look at just ours
        mine = "SELECT 1 FROM conversations WHERE id = $1 AND closed_at IS NULL"
        assert await pool.fetchval(mine, cid)
        assert any(c.id == cid for c in await _all_idle(store, pool, uid))
        assert (await store.turns(cid))[0]["input_text"] == "tea please"
        await store.close(cid, "Tea", "Talked tea")
        assert not await pool.fetchval(mine, cid)
        row = await pool.fetchrow(
            "SELECT summary, rolling_summary, closed_at FROM conversations WHERE id = $1", cid
        )
        assert (row["summary"], row["rolling_summary"]) == ("Tea", "Talked tea") and row[
            "closed_at"
        ]
    finally:
        await pool.execute("DELETE FROM conversations WHERE id = $1", cid)
        await pool.execute("DELETE FROM users WHERE id = $1", uid)
        await pool.close()


async def _all_idle(store, pool, uid):
    """`PgClosing.idle` reads 20 at a time, so ask the same SQL for one user."""
    rows = await pool.fetch(
        "SELECT id, user_id, channel FROM conversations WHERE closed_at IS NULL AND user_id = $1"
        " AND channel <> 'voice' AND last_at < now() - interval '6 hours'",
        uid,
    )
    from yeti.closing import Idle

    return [Idle(r["id"], r["user_id"], r["channel"]) for r in rows]


async def tags_after(reply, said="tea please"):
    closer, store, backend, _ = setup(reply)
    store.add(uuid4(), PARTNER.id, "web", NOW - timedelta(hours=7), turns((said, "ok")))
    await closer.run_once(NOW)
    return list(backend.tags.values())


async def test_a_fact_remembers_the_conversation_it_came_from():
    closer, store, backend, _ = setup(facts("Likes tea"))
    store.add(uuid4(), PARTNER.id, "web", NOW - timedelta(hours=7), turns(("tea please", "ok")))
    await closer.run_once(NOW)
    [fact] = await closer.memory.list_for(PARTNER)
    assert (fact.source, fact.source_at) == ("Tea", NOW.date().isoformat())


async def test_a_fact_from_a_private_conversation_is_private_whatever_its_tag():
    closer, store, backend, _ = setup(facts("Wears the navy overshirt on dates", tag="personal"))
    spoken = turns(("what should I wear", "The navy one"), data_class="private")
    store.add(uuid4(), PARTNER.id, "web", NOW - timedelta(hours=7), spoken)
    await closer.run_once(NOW)
    assert list(backend.tags.values()) == ["private"]


async def test_the_summarisers_tag_is_stored_with_the_fact():
    assert await tags_after(facts("Likes tea")) == ["personal"]
    assert await tags_after(facts("Lives near the canal", tag="private")) == ["private"]


async def test_a_fact_with_no_or_an_odd_tag_is_stored_as_private():
    missing = {"title": "t", "summary": "s", "facts": [dict(fact="Likes tea", kind="new")]}
    assert await tags_after(missing) == ["private"]
    assert await tags_after(facts("Likes tea", tag="Personal ")) == ["private"]
    assert await tags_after(facts("Likes tea", tag=None)) == ["private"]


async def test_the_word_list_can_make_a_fact_more_private_but_never_less():
    said = "remember I take medication"
    assert await tags_after(facts("Takes medication daily"), said=said) == ["private"]
    assert await tags_after(facts("Takes medication daily", tag="private"), said=said) == [
        "private"
    ]
