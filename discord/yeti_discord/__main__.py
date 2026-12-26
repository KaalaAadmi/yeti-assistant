import asyncio
import logging

from yeti import heartbeat
from yeti.credentials import Credentials
from yeti.db import PgCacheStore, connect
from yeti.logs import redact_logs
from yeti.settings import load_settings

from yeti_discord.bot import build
from yeti_discord.client import CoreClient
from yeti_discord.handler import Handler
from yeti_discord.rules import Config, Rules
from yeti_discord.token import bot_token

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


async def keep_beating(bot, pause: float = 15) -> None:
    """For the container's healthcheck: beats only while connected to Discord."""
    while True:
        if bot.connected and bot.is_ready() and not bot.is_closed():
            heartbeat.beat()
        await asyncio.sleep(pause)


async def main() -> None:
    redact_logs()
    settings = load_settings()
    if not settings.yeti_discord_service_token:
        raise SystemExit("YETI_DISCORD_SERVICE_TOKEN is empty: the bot can't talk to core.")
    if not settings.discord_guild_id:
        raise SystemExit("DISCORD_GUILD_ID is empty: the bot would have no server to serve.")
    pool = await connect(settings)
    try:
        creds = Credentials(settings, PgCacheStore(pool))
        await creds.load()
    finally:
        await pool.close()
    token = bot_token(creds)
    core = CoreClient(settings.yeti_core_url, settings.yeti_discord_service_token)
    rules = Rules(Config.from_settings(settings), core.linked)
    bot = build(Handler(rules, core), rules)
    beating = asyncio.create_task(keep_beating(bot))
    try:
        await bot.start(token)
    finally:
        beating.cancel()


if __name__ == "__main__":
    asyncio.run(main())
