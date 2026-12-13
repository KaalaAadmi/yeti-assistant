"""The discord.py glue: turns Discord events into `Incoming`, and a message into a `Sender`.

The decisions live in rules.py and handler.py, which are tested without Discord. This file stays
thin on purpose. It is checked against the real YETI Dev bot (see the README), not in unit tests.
"""

import asyncio
import logging
from contextlib import AbstractAsyncContextManager

import discord

from yeti_discord.handler import (
    DmClosed,
    Handler,
    Undeliverable,
    button_id,
    deliver_outbox,
    press,
)
from yeti_discord.rules import MUTE_REACTION, Incoming, Rules, Seen

log = logging.getLogger(__name__)
DM_CLOSED_CODE = 50007


def intents() -> discord.Intents:
    i = discord.Intents.none()
    i.guilds = i.guild_messages = i.dm_messages = i.guild_reactions = True
    i.message_content = True  # the portal switch is in the README
    return i


class PostedMessage:
    def __init__(self, message: discord.Message):
        self.message = message

    async def edit(self, text: str) -> None:
        await self.message.edit(content=text, allowed_mentions=discord.AllowedMentions.none())

    async def delete(self) -> None:
        await self.message.delete()


class MessageSender:
    def __init__(self, message: discord.Message, bot: discord.Client):
        self.message, self.bot = message, bot

    async def reply(self, text: str) -> None:
        # Mentions off: an echoed "@everyone" in a model's answer must not ping anyone.
        await self.message.channel.send(text, allowed_mentions=discord.AllowedMentions.none())

    async def post(self, text: str) -> PostedMessage:
        sent = await self.message.channel.send(
            text, allowed_mentions=discord.AllowedMentions.none()
        )
        return PostedMessage(sent)

    async def dm(self, text: str) -> None:
        try:
            await self.message.author.send(text, allowed_mentions=discord.AllowedMentions.none())
        except discord.Forbidden as exc:
            if exc.code == DM_CLOSED_CODE:
                raise DmClosed from exc
            raise

    async def leave_guild(self) -> None:
        if self.message.guild:
            await self.message.guild.leave()

    def typing(self) -> AbstractAsyncContextManager:
        return self.message.channel.typing()


def incoming(message: discord.Message, bot_user: discord.abc.User) -> Incoming:
    channel = message.channel
    thread_id = None
    if isinstance(channel, discord.Thread):  # a thread is judged by its parent channel
        thread_id, channel_id = str(channel.id), str(channel.parent_id)
    else:
        channel_id = str(channel.id)
    ref = message.reference.resolved if message.reference else None

    async def history() -> list[Seen]:
        try:
            newest_first = [m async for m in channel.history(limit=10, before=message)]
        except discord.HTTPException:  # no history is a worse triage, not a failure
            return []
        return [
            Seen(str(m.author.id), m.author.display_name, m.content, mine=m.author == bot_user)
            for m in reversed(newest_first)
            if m.content
        ]

    return Incoming(
        author_id=str(message.author.id),
        author_is_bot=message.author.bot,
        text=message.content,
        guild_id=str(message.guild.id) if message.guild else None,
        channel_id=channel_id,
        thread_id=thread_id,
        mentioned=bot_user in message.mentions,
        replied_to_bot=isinstance(ref, discord.Message) and ref.author == bot_user,
        channel_name=getattr(channel, "name", None) or "unknown",
        message_id=str(message.id),
        history=history if message.guild else None,
    )


def button_view(buttons: dict | None) -> discord.ui.View | None:
    """The choices under a DM. No callbacks here: a press is an interaction that the bot reads in
    `on_interaction`, so it still works after a restart (the custom id carries everything)."""
    if not buttons:
        return None
    view = discord.ui.View(timeout=None)
    for option in buttons["options"][:5]:
        view.add_item(
            discord.ui.Button(
                label=option["label"],
                custom_id=button_id(buttons["says"], buttons["day"], option["value"]),
            )
        )
    return view


OUTBOX_RETRY_SECONDS = 5  # only after an error; core's long poll already waits when idle


async def poll_outbox(bot: discord.Client, core) -> None:
    """Send core's queued direct messages (the morning brief, the night-before question)."""

    async def send_dm(discord_id: str, body: str, buttons: dict | None = None) -> None:
        try:
            person = await bot.fetch_user(int(discord_id))
            await person.send(
                body, view=button_view(buttons), allowed_mentions=discord.AllowedMentions.none()
            )
        except (discord.Forbidden, discord.NotFound) as exc:
            raise DmClosed from exc

    async def send_reply(channel_id: str, message_id: str, body: str) -> None:
        try:
            channel = bot.get_channel(int(channel_id)) or await bot.fetch_channel(int(channel_id))
            message = await channel.fetch_message(int(message_id))
            await message.reply(
                body, mention_author=False, allowed_mentions=discord.AllowedMentions.none()
            )
        except (discord.Forbidden, discord.NotFound) as exc:
            raise Undeliverable from exc

    while True:
        try:
            await deliver_outbox(core, send_dm, send_reply)
        except Exception:  # boundary: core being down never stops the bot; the next round retries
            log.warning("Outbox poll failed", exc_info=True)
            await asyncio.sleep(OUTBOX_RETRY_SECONDS)


def build(handler: Handler, rules: Rules) -> discord.Client:
    bot = discord.Client(intents=intents())
    polling: list[asyncio.Task] = []

    @bot.event
    async def on_ready() -> None:
        log.info("Discord: logged in as %s", bot.user)
        for guild in bot.guilds:
            if str(guild.id) != rules.config.guild_id:
                log.warning("Leaving a guild that is not the configured one")
                await guild.leave()
        if not polling:  # on_ready runs again after a reconnect
            polling.append(asyncio.create_task(poll_outbox(bot, handler.core)))

    @bot.event
    async def on_guild_join(guild: discord.Guild) -> None:
        if str(guild.id) != rules.config.guild_id:
            await guild.leave()

    @bot.event
    async def on_message(message: discord.Message) -> None:
        if bot.user is None or message.author == bot.user:
            return
        await handler.handle(incoming(message, bot.user), MessageSender(message, bot))

    @bot.event
    async def on_interaction(interaction: discord.Interaction) -> None:
        if interaction.type is not discord.InteractionType.component:
            return
        me = str(interaction.user.id)
        # A DM has no guild, and only its two people can see it. Core acts as `me` either way.
        words = await press(
            handler.core,
            me,
            me if interaction.guild_id is None else None,
            interaction.data["custom_id"],
        )
        if words:
            await interaction.response.send_message(words, ephemeral=True)

    @bot.event
    async def on_raw_reaction_add(event: discord.RawReactionActionEvent) -> None:
        if str(event.emoji) != MUTE_REACTION or event.user_id == getattr(bot.user, "id", None):
            return
        if str(event.guild_id) == rules.config.guild_id:
            channel = bot.get_channel(event.channel_id)
            parent = getattr(channel, "parent_id", None)  # a thread mutes its parent channel
            rules.mute(str(parent or event.channel_id))

    return bot
