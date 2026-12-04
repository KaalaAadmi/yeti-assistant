"""The contract against the real Sherpa. Skipped unless SHERPA_TEST_URL and SHERPA_TEST_TOKEN are
set (a Sherpa you don't mind testing against). It only reads: it never files a request."""

import os

import httpx2
import pytest

URL, TOKEN = os.environ.get("SHERPA_TEST_URL"), os.environ.get("SHERPA_TEST_TOKEN")
pytestmark = pytest.mark.skipif(
    not (URL and TOKEN), reason="set SHERPA_TEST_URL and SHERPA_TEST_TOKEN to run"
)

ROW_FIELDS = {
    "id", "kind", "title", "year", "app", "app_ref", "details", "requested_by",
    "requested_by_name", "yeti_user_id", "source", "status", "size_bytes", "requested_at",
    "available_at", "announced_at", "deleted_at", "last_checked_at", "already_tracked",
}  # fmt: skip
RESULT_FIELDS = {
    "kind",
    "ref",
    "title",
    "year",
    "subtitle",
    "overview",
    "image",
    "in_library",
    "display",
}


@pytest.fixture
async def http():
    async with httpx2.AsyncClient(base_url=URL, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        yield c


async def test_health_needs_no_token():
    async with httpx2.AsyncClient(base_url=URL) as bare:
        assert (await bare.get("/health")).json() == {"ok": True}


async def test_a_missing_token_is_unauthorised():
    async with httpx2.AsyncClient(base_url=URL) as bare:
        res = await bare.get("/v1/downloads")
    assert res.status_code == 401 and res.json() == {"error": "unauthorised"}


async def test_search_results_have_the_contract_fields(http):
    res = await http.get("/v1/search", params={"kind": "movie", "q": "matrix"})
    assert res.status_code == 200
    results = res.json()["results"]
    assert results and RESULT_FIELDS <= set(results[0])


async def test_a_bad_kind_is_a_400(http):
    res = await http.get("/v1/search", params={"kind": "nonsense", "q": "x"})
    assert res.status_code == 400 and res.json()["error"].startswith("bad request")


async def test_a_request_without_a_name_is_a_400_not_arnavs(http):
    res = await http.post(
        "/v1/request", json={"kind": "movie", "ref": "movie:603", "for": {"yeti_user_id": "x"}}
    )
    assert res.status_code == 400


async def test_requests_downloads_and_space_have_their_shapes(http):
    rows = (await http.get("/v1/requests", params={"limit": 3})).json()["requests"]
    assert all(ROW_FIELDS <= set(r) for r in rows)
    assert "downloads" in (await http.get("/v1/downloads")).json()
    assert {"total_bytes", "used_bytes", "free_bytes", "people", "delete_first"} <= set(
        (await http.get("/v1/space")).json()
    )


async def test_delete_is_405(http):
    assert (await http.delete("/v1/request")).status_code == 405


async def test_yeti_user_id_filters_the_list_so_the_patch_is_applied(http):
    """A Sherpa without the patch ignores `yeti_user_id` and returns everyone's. A made-up id must
    return nothing."""
    rows = (
        await http.get(
            "/v1/requests", params={"yeti_user_id": "00000000-0000-0000-0000-000000000000"}
        )
    ).json()["requests"]
    assert rows == []
