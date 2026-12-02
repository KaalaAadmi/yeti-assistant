"""The real Hindsight keeps the contract `Memory` relies on. Skipped without HINDSIGHT_TEST_URL.

Run it against the dev compose service: HINDSIGHT_TEST_URL=http://127.0.0.1:8888
It uses throw-away banks named `contract-<random>` and deletes them at the end.
"""

import asyncio
import os
from uuid import uuid4

import pytest

from yeti.auth import User
from yeti.memory import HindsightBackend, Memory

URL = os.environ.get("HINDSIGHT_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set HINDSIGHT_TEST_URL to run against Hindsight")


async def recalled(memory, user, query, want, tries=20):
    for _ in range(tries):  # retain is asynchronous inside Hindsight, so give it a moment
        got = await memory.recall(user, query)
        if bool(got) == want:
            return got
        await asyncio.sleep(3)
    return got


async def test_retain_recall_replace_forget_and_delete_bank():
    backend = HindsightBackend(URL)
    memory = Memory(backend)
    one, two = User(uuid4(), "Contract A", "partner"), User(uuid4(), "Contract B", "partner")
    try:
        doc = await memory.retain(one, "Contract A drinks oolong tea every morning.")
        await memory.retain(two, "Contract B is learning the cello.")
        assert any("oolong" in t for t in await recalled(memory, one, "what tea", True))
        assert not any("cello" in t for t in await memory.recall(one, "cello instrument"))

        facts = await memory.list_for(one)
        assert [f.id for f in facts] == [doc] and "oolong" in facts[0].text

        await memory.retain(one, "Contract A now drinks only matcha.", document_id=doc)
        assert len(await memory.list_for(one)) == 1  # replaced, not added

        await memory.forget(one, doc)
        assert await memory.list_for(one) == []
        assert not any(
            "oolong" in t or "matcha" in t for t in await recalled(memory, one, "tea", False)
        )
    finally:
        await memory.forget_person(one.id)
        await memory.forget_person(two.id)
