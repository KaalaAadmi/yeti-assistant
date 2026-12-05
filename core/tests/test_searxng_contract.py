"""The contract against a real SearXNG instance. Skipped unless SEARXNG_TEST_URL is set."""

import os

import httpx2
import pytest

from yeti.connectors.web import Web

URL = os.environ.get("SEARXNG_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="set SEARXNG_TEST_URL to run")


async def test_searxng_live_search():
    web = Web(lambda: httpx2.AsyncClient(), searxng_url=URL, fake=False)
    res = await web.search("Dublin Ireland news", limit=3)
    assert res.fake is False
    assert "<search_results" in res.text
    assert "<result title=" in res.text
    assert "</search_results>" in res.text
