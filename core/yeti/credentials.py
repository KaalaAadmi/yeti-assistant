"""Service credentials, read from the Vaultwarden YETI collection.

Nothing else in YETI reads a service token from the environment. YETI never writes to the vault.
No secret leaves this module in readable form: `Credential` prints masked, errors carry no secret.
"""

import asyncio
import base64
import contextlib
import json
import logging
import os
import sys
from asyncio.subprocess import DEVNULL, PIPE
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Protocol
from urllib.parse import urlparse

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from yeti.settings import Settings

log = logging.getLogger(__name__)

# Item names are the keys. Anything else in the collection is ignored.
ITEM_NAMES = frozenset(
    {
        "home-assistant",
        "kan",
        "mealie",
        "jellyfin",
        "music-assistant",
        "miniflux",
        "n8n",
        "uptime-kuma",
        "speedtest-tracker",
        "sherpa",
        "litellm",
        "tfi",
        "email",
        "firefly-proxy",
        "authentik-oidc",
        "google-oauth",
        "wardrobe",
        "github",
        "scrutiny",
        "prometheus",
    }
)
BW_DATA_DIR = Path("~/.cache/yeti/bw").expanduser()  # never Arnav's own `bw` login
BW_TIMEOUT_SECONDS = 60
REFRESH_SECONDS = 6 * 3600


def mask(value: str) -> str:
    """`sk-…a1b2` for a long value, a bare ellipsis for a short one (a prefix gives too much)."""
    return f"{value[:3]}…{value[-4:]}" if len(value) >= 16 else "…"


@dataclass(frozen=True, repr=False)
class Credential:
    name: str
    username: str | None
    secret: str
    base_url: str | None

    def __repr__(self) -> str:
        return f"Credential({self.name!r}, secret={mask(self.secret)})"


class CredentialsUnavailable(Exception):
    """Vaultwarden could not be read. The message never contains a secret."""


# --- Bitwarden CLI ---------------------------------------------------------------------------

Runner = Callable[[list[str], dict[str, str]], Awaitable[str]]
_SECRET_ENV = ("BW_CLIENTSECRET", "BW_PASSWORD", "BW_SESSION")


def _scrub(text: str, env: dict[str, str]) -> str:
    for key in _SECRET_ENV:
        if env.get(key):
            text = text.replace(env[key], "***")
    return text


async def run_bw(args: list[str], env: dict[str, str]) -> str:
    try:
        proc = await asyncio.create_subprocess_exec(
            "bw", *args, env=env, stdin=DEVNULL, stdout=PIPE, stderr=PIPE
        )
    except FileNotFoundError:
        raise CredentialsUnavailable(
            "Bitwarden CLI not found (brew install bitwarden-cli)"
        ) from None
    try:
        out, err = await asyncio.wait_for(proc.communicate(), BW_TIMEOUT_SECONDS)
    except TimeoutError:
        with contextlib.suppress(ProcessLookupError):  # it ended just as we gave up on it
            proc.kill()
        raise CredentialsUnavailable(f"bw {args[0]} timed out") from None
    if proc.returncode != 0:
        first_line = (err.decode(errors="replace").strip().splitlines() or [""])[0][:200]
        raise CredentialsUnavailable(f"bw {args[0]} failed: {_scrub(first_line, env)}")
    return out.decode()


def parse_items(items: list[dict]) -> list[Credential]:
    """One Login item per service: name = key, username, password = secret, first URI = base URL."""
    found: dict[str, Credential] = {}
    for item in items:
        name, login = item.get("name"), item.get("login")
        if name not in ITEM_NAMES or name in found or not login or not login.get("password"):
            continue
        uris = [u["uri"] for u in login.get("uris") or [] if u.get("uri")]
        found[name] = Credential(
            name, login.get("username") or None, login["password"], uris[0] if uris else None
        )
    return list(found.values())


async def fetch_items(settings: Settings, run: Runner) -> list[Credential]:
    """Secrets go through the environment, never as arguments."""
    BW_DATA_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", ""),
        "BITWARDENCLI_APPDATA_DIR": str(BW_DATA_DIR),
        "BW_NOINTERACTION": "true",
        "BW_CLIENTID": settings.bw_clientid or "",
        "BW_CLIENTSECRET": settings.bw_clientsecret or "",
        "BW_PASSWORD": settings.bw_password or "",
    }
    if settings.bw_ca_cert:  # trust the test vault's CA, never turn certificate checks off
        env["NODE_EXTRA_CA_CERTS"] = settings.bw_ca_cert

    async def logout() -> None:
        try:
            await run(["logout"], env)
        except CredentialsUnavailable:
            pass  # not logged in

    await logout()  # `bw config server` refuses while logged in, e.g. after a crashed run
    try:
        await run(["config", "server", settings.bw_server or ""], env)
        await run(["login", "--apikey"], env)
        env["BW_SESSION"] = (
            await run(["unlock", "--passwordenv", "BW_PASSWORD", "--raw"], env)
        ).strip()
        await run(["sync"], env)
        try:
            collections = json.loads(await run(["list", "collections"], env))
            collection_id = next(
                (c["id"] for c in collections if c["name"] == settings.bw_collection), None
            )
            if collection_id is None:
                raise CredentialsUnavailable(f"collection {settings.bw_collection!r} not found")
            items = json.loads(await run(["list", "items", "--collectionid", collection_id], env))
        except (ValueError, KeyError, TypeError):
            raise CredentialsUnavailable("unexpected output from bw") from None
        return parse_items(items)
    finally:
        env.pop("BW_SESSION", None)
        await logout()  # leave nothing behind in the data folder


# --- Encrypted cache -------------------------------------------------------------------------


@dataclass(frozen=True)
class CachedRow:
    item_name: str
    username: str | None
    secret_enc: bytes
    base_url: str | None
    fetched_at: datetime


class CacheStore(Protocol):
    async def load(self) -> list[CachedRow]: ...
    async def replace(self, rows: list[CachedRow]) -> None: ...


def _fernet(secret_key: str, info: bytes = b"yeti-credential-cache") -> Fernet:
    """One key per purpose: the same secret with a different `info` gives an unrelated key."""
    key = HKDF(hashes.SHA256(), 32, salt=None, info=info).derive(secret_key.encode())
    return Fernet(base64.urlsafe_b64encode(key))


# --- The loader ------------------------------------------------------------------------------


class Credentials:
    def __init__(self, settings: Settings, cache: CacheStore, run: Runner = run_bw):
        self._settings = settings
        self._cache = cache
        self._run = run
        self._fernet = _fernet(settings.yeti_secret_key)
        self._items: dict[str, Credential] = {}
        self._lock = asyncio.Lock()  # one `bw` at a time: they share a data folder
        self.source: Literal["vaultwarden", "cache", "none"] = "none"

    def get(self, name: str) -> Credential | None:
        return self._items.get(name)

    @property
    def names(self) -> list[str]:
        return sorted(self._items)

    async def load(self) -> None:
        """Start-up, every 6 hours, and on reload. Never raises for an unreachable vault."""
        async with self._lock:
            if not self._settings.bw_configured:
                self._items, self.source = (
                    {},
                    "none",
                )  # no BW_* settings: every connector fake or off
                return
            try:
                fresh = await fetch_items(self._settings, self._run)
            except CredentialsUnavailable as err:
                log.warning("Vaultwarden unavailable (%s); using the cached credentials", err)
                if not self._items:  # a failed refresh keeps what we already hold
                    self._items = await self._read_cache()
                    self.source = "cache" if self._items else "none"
                return
            self._items, self.source = {c.name: c for c in fresh}, "vaultwarden"
            await self._write_cache(fresh)

    async def _write_cache(self, creds: list[Credential]) -> None:
        now = datetime.now(UTC)
        rows = [
            CachedRow(c.name, c.username, self._fernet.encrypt(c.secret.encode()), c.base_url, now)
            for c in creds
        ]
        try:
            await self._cache.replace(rows)
        except Exception as err:  # boundary: the database may be down
            log.warning("Could not update the credential cache (%s)", type(err).__name__)

    async def _read_cache(self) -> dict[str, Credential]:
        try:
            rows = await self._cache.load()
        except Exception as err:  # boundary: the database may be down
            log.warning("Could not read the credential cache (%s)", type(err).__name__)
            return {}
        out: dict[str, Credential] = {}
        for row in rows:
            try:
                secret = self._fernet.decrypt(row.secret_enc).decode()
            except InvalidToken:
                log.warning(
                    "Cached credential %s unreadable (YETI_SECRET_KEY changed?)", row.item_name
                )
                continue
            out[row.item_name] = Credential(row.item_name, row.username, secret, row.base_url)
        return out


def litellm_api_key(settings: Settings, creds: Credentials) -> str:
    """Development uses the yeti-dev key from `.env`; anywhere else it is the `litellm` item."""
    if settings.is_dev:
        return settings.litellm_api_key or ""  # development settings require it
    item = creds.get("litellm")
    if item is None:
        raise CredentialsUnavailable("no litellm credential")
    return item.secret


# --- First run against the real vault: `uv run python -m yeti.credentials --check` -----------


async def check(settings: Settings, run: Runner = run_bw) -> int:
    """Run the real `bw` flow once and print what was found. Secrets only ever print masked."""
    if not settings.bw_configured:
        print("BW_SERVER, BW_CLIENTID, BW_CLIENTSECRET and BW_PASSWORD must all be set in .env")
        return 1
    try:
        found = await fetch_items(settings, run)
    except CredentialsUnavailable as err:
        print(f"Vaultwarden not readable: {err}")
        return 1
    print(f"Collection {settings.bw_collection!r}: {len(found)} known item(s)")
    for c in sorted(found, key=lambda c: c.name):
        host = urlparse(c.base_url).hostname if c.base_url else None
        user = c.username or "-"
        print(f"  {c.name:<18} user={user:<24} secret={mask(c.secret)}  host={host or '-'}")
    missing = sorted(ITEM_NAMES - {c.name for c in found})
    print(f"Missing: {', '.join(missing) if missing else 'none'}")
    return 0


if __name__ == "__main__":
    from yeti.settings import load_settings

    if "--check" not in sys.argv[1:]:
        raise SystemExit("usage: python -m yeti.credentials --check")
    raise SystemExit(asyncio.run(check(load_settings())))
