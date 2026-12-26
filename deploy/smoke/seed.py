"""Puts a made-up `litellm` credential in the encrypted cache, as a reachable vault would have:
the smoke run has no vault, and core starts from the cache when it can't reach one."""

import asyncio

from yeti.credentials import Credential, Credentials
from yeti.db import PgCacheStore, connect
from yeti.settings import load_settings


async def main() -> None:
    settings = load_settings()
    pool = await connect(settings)
    cache = Credentials(settings, PgCacheStore(pool))
    await cache._write_cache([Credential("litellm", None, "smoke-key", None)])
    await pool.close()


asyncio.run(main())
