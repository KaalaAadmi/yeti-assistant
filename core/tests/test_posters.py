"""Posters come through core, so the web app's image policy can name core alone."""

import asyncio

import httpx2
import pytest

from tests.memory import boot
from yeti.connectors.base import Refused
from yeti.posters import KEPT_BYTES, MAX_BYTES, Posters

ARNAV, JESS = {"X-Dev-User": "owner"}, {"X-Dev-User": "guest"}
URL = "https://image.tmdb.org/t/p/w500/a.jpg"
PUBLIC = "93.184.216.34"


def posters(answer=None, ips=None, hosts=("image.tmdb.org", "covers.test")):
    asked = []

    def handler(request):
        asked.append(str(request.url))
        if answer:
            return answer(request)
        return httpx2.Response(200, headers={"content-type": "image/jpeg"}, content=b"jpg")

    async def resolver(host, port):
        return (ips or {}).get(host, [PUBLIC])

    return Posters(
        hosts,
        open_for=lambda ip: httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        resolver=resolver,
    ), asked


def get(p, url):
    return asyncio.run(p.get(url))


def test_a_listed_poster_is_fetched_once_and_kept():
    p, asked = posters()

    async def twice():
        return await p.get(URL), await p.get(URL)

    assert asyncio.run(twice()) == ((b"jpg", "image/jpeg"),) * 2
    assert asked == [URL]


@pytest.mark.parametrize(
    "url",
    [
        "http://image.tmdb.org/a.jpg",
        "https://image.tmdb.org:8443/a.jpg",
        "https://user:pw@image.tmdb.org/a.jpg",
        "https://evil.example/a.jpg",
        "https://image.tmdb.org.evil.example/a.jpg",
        "https://127.0.0.1/a.jpg",
        "https://[::1]/a.jpg",
        "file:///etc/passwd",
        "https:///a.jpg",
        "https://image.tmdb.org:notaport/a.jpg",
    ],
)
def test_an_address_that_is_not_a_listed_https_host_is_never_asked(url):
    p, asked = posters()
    with pytest.raises(Refused):
        get(p, url)
    assert asked == []


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.5", "100.64.0.1", "172.20.0.2", "::1"])
def test_a_listed_name_that_points_inside_is_refused(ip):
    p, asked = posters(ips={"image.tmdb.org": [PUBLIC, ip]})
    with pytest.raises(Refused):
        get(p, URL)
    assert asked == []


@pytest.mark.parametrize("to", ["https://evil.example/x.jpg", "https://covers.test/x.jpg", "/x"])
def test_every_redirect_is_checked_again(to):
    """`covers.test` is listed and points inside; `/x` redirects for ever."""
    p, asked = posters(
        lambda r: httpx2.Response(302, headers={"location": to}), ips={"covers.test": ["10.0.0.5"]}
    )
    with pytest.raises(Refused):
        get(p, URL)
    assert all(u.startswith("https://image.tmdb.org/") for u in asked)


@pytest.mark.parametrize(
    "kind,body",
    [("image/svg+xml", b"<svg/>"), ("text/html", b"<p>"), ("image/png", b"x" * (MAX_BYTES + 1))],
    ids=["svg", "html", "too big"],
)
def test_only_a_small_raster_picture_is_passed_on(kind, body):
    p, _ = posters(lambda r: httpx2.Response(200, headers={"content-type": kind}, content=body))
    with pytest.raises(Refused):
        get(p, URL)


def test_the_route_serves_a_member_the_fake_poster_offline(make_settings, monkeypatch):
    client, *_ = boot(make_settings, monkeypatch)
    with client:
        found = client.get("/v1/media/search", params={"kind": "movie", "q": "dune"}, headers=ARNAV)
        url = found.json()["results"][0]["image"]
        got = client.get("/v1/media/poster", params={"url": url}, headers=ARNAV)
        assert (got.status_code, got.headers["content-type"]) == (200, "image/png")
        assert got.headers["cache-control"].startswith("private")
        assert got.headers["x-content-type-options"] == "nosniff"
        inside = {"url": "https://127.0.0.1/x.png"}
        assert client.get("/v1/media/poster", params=inside, headers=ARNAV).status_code == 400
        assert client.get("/v1/media/poster", params={"url": url}, headers=JESS).status_code == 403
        assert client.get("/v1/media/poster", params={"url": url}).status_code == 401


@pytest.mark.parametrize("bad", ["\x01", "\t", "\x7f"])
def test_an_address_with_a_control_character_is_refused_not_a_crash(bad):
    p, _ = posters()
    with pytest.raises(Refused):
        get(p, f"https://image.tmdb.org/a{bad}b")


def test_the_pictures_held_in_memory_are_limited_by_size():
    big = b"x" * MAX_BYTES
    p, asked = posters(
        lambda r: httpx2.Response(200, headers={"content-type": "image/jpeg"}, content=big)
    )

    async def many():
        for n in range(KEPT_BYTES // MAX_BYTES + 3):
            await p.get(f"{URL}?n={n}")
        await p.get(f"{URL}?n=0")  # pushed out, so fetched again

    asyncio.run(many())
    assert sum(len(body) for body, _ in p._kept.values()) <= KEPT_BYTES
    assert asked.count(f"{URL}?n=0") == 2
