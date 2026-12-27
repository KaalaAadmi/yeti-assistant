"""The real Hindsight keeps the contract `Memory` relies on. Skipped without HINDSIGHT_TEST_URL.

Run it against the dev compose service: HINDSIGHT_TEST_URL=http://127.0.0.1:8888
It uses throw-away banks named `contract-<random>` and deletes them at the end.
"""

import asyncio
import os
from uuid import uuid4

import pytest

from yeti.auth import User
from yeti.memory import HindsightBackend, Memory, bank_of

URL = os.environ.get("HINDSIGHT_TEST_URL")
KEY = os.environ.get("HINDSIGHT_TEST_API_KEY")
pytestmark = pytest.mark.skipif(not URL, reason="set HINDSIGHT_TEST_URL to run against Hindsight")


async def recalled(memory, user, query, want, tries=20):
    for _ in range(tries):  # retain is asynchronous inside Hindsight, so give it a moment
        got = await memory.recall(user, query)
        if bool(got) == want:
            return got
        await asyncio.sleep(3)
    return got


async def test_retain_recall_replace_forget_and_delete_bank():
    backend = HindsightBackend(URL, KEY)
    memory = Memory(backend)
    one, two = User(uuid4(), "Contract A", "partner"), User(uuid4(), "Contract B", "partner")
    try:
        doc = await memory.retain(
            one, "Contract A drinks oolong tea every morning.", tag="personal"
        )
        await memory.retain(two, "Contract B is learning the cello.", tag="personal")
        assert any("oolong" in t for t in await recalled(memory, one, "what tea", True))
        assert not any("cello" in t for t in await memory.recall(one, "cello instrument"))

        facts = await memory.list_for(one)
        assert [f.id for f in facts] == [doc] and "oolong" in facts[0].text

        await memory.retain(
            one, "Contract A now drinks only matcha.", document_id=doc, tag="personal"
        )
        assert len(await memory.list_for(one)) == 1  # replaced, not added

        await memory.forget(one, doc)
        assert await memory.list_for(one) == []
        assert not any(
            "oolong" in t or "matcha" in t for t in await recalled(memory, one, "tea", False)
        )
    finally:
        await memory.forget_person(one.id)
        await memory.forget_person(two.id)


async def test_tags_keep_a_private_fact_out_of_a_cloud_recall_and_untagged_counts_as_private():
    backend = HindsightBackend(URL, KEY)
    memory = Memory(backend)
    user = User(uuid4(), "Contract C", "partner")
    try:
        await memory.retain(user, "Contract C plays the oboe on Sundays.", tag="personal")
        await memory.retain(user, "Contract C takes sertraline each morning.", tag="private")
        await backend._client.aretain(  # a fact filed with no tag at all
            bank_of(user.id), "Contract C keeps a spare key with the neighbour.", document_id="x"
        )
        got = await recalled(memory, user, "oboe sertraline spare key", True)
        for _ in range(20):
            got = await memory.recall(user, "oboe sertraline spare key", private=True)
            if len(got) >= 3:
                break
            await asyncio.sleep(3)
        assert len(got) >= 3
        cloud = " ".join(await memory.recall(user, "oboe sertraline spare key"))
        assert "oboe" in cloud and "sertraline" not in cloud and "spare key" not in cloud
        assert {f.tag for f in await memory.list_for(user)} == {"personal", "private"}
    finally:
        await memory.forget_person(user.id)
