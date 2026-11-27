import asyncio
import logging

from yeti.credentials import Credentials, mask
from yeti.db import PgCacheStore, connect
from yeti.settings import load_settings

from yeti_discord.token import bot_token

logging.basicConfig(level=logging.INFO)


async def main() -> None:
    settings = load_settings()
    pool = await connect(settings)
    try:
        creds = Credentials(settings, PgCacheStore(pool))
        await creds.load()
    finally:
        await pool.close()
    token = bot_token(creds)
    # The bot itself (prompt 1) is not in this repo yet; it will log in with `token`.
    logging.getLogger("yeti_discord").info("Discord credential loaded (%s)", mask(token))


if __name__ == "__main__":
    asyncio.run(main())
