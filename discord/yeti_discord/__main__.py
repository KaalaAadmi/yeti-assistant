import asyncio
import logging

from yeti import heartbeat
from yeti.logs import redact_logs

from yeti_discord.bot import build
from yeti_discord.client import CoreClient
from yeti_discord.handler import Handler
from yeti_discord.rules import Config, Rules
from yeti_discord.settings import load_settings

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
    core = CoreClient(settings.yeti_core_url, settings.yeti_discord_service_token)
    rules = Rules(Config.from_settings(settings), core.linked)
    bot = build(Handler(rules, core), rules)
    beating = asyncio.create_task(keep_beating(bot))
    try:
        await bot.start(settings.yeti_discord_bot_token)
    finally:
        beating.cancel()


if __name__ == "__main__":
    asyncio.run(main())
