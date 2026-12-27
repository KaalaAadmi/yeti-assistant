"""The discord.py glue: turns Discord events into `Incoming`, and a message into a `Sender`.

The decisions live in rules.py and handler.py, which are tested without Discord. This file stays
thin on purpose. It is checked against the real YETI Dev bot (see the README), not in unit tests.
"""

import asyncio
import logging
from contextlib import AbstractAsyncContextManager

import discord

from yeti_discord import links
from yeti_discord.handler import (
    VERDICT_PREFIX,
    DmClosed,
    Handler,
    Undeliverable,
    button_id,
    decides,
    deliver_outbox,
    press,
    press_verdict,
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

    async def offer(self, text: str, options: list[tuple[str, str]]) -> None:
        """A DM with buttons, each `(custom id, label)`."""
        view = discord.ui.View(timeout=None)
        for custom_id, label in options:
            view.add_item(discord.ui.Button(label=label, custom_id=custom_id))
        try:
            await self.message.author.send(
                text, view=view, allowed_mentions=discord.AllowedMentions.none()
            )
        except discord.Forbidden as exc:
            raise DmClosed from exc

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
        images=tuple(
            a.url for a in message.attachments if (a.content_type or "").startswith("image/")
        )[:4],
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


def name_of(user: discord.abc.User) -> str:
    """How the person's account looks on the approval screen: `sam#1234`, or just `sam`."""
    return str(user)[:64]


def link_menu(owner_id: str, members: list[dict]) -> discord.ui.View:
    """The household's names as a select menu. It carries the id of the person who asked for it,
    so someone else's click on it does nothing."""
    menu = discord.ui.Select(
        custom_id=links.menu_id(owner_id),
        placeholder="Pick your name",
        options=[
            discord.SelectOption(label=m["display_name"][:100], value=m["id"]) for m in members[:25]
        ],
    )
    view = discord.ui.View(timeout=None)
    view.add_item(menu)
    return view


async def answer_verdict(interaction, core, me: str, custom_id: str) -> None:
    """A press on a verdict. Bought and Skipped go grey at once, so they are pressed once; if core
    didn't save it they come back."""
    once = decides(custom_id)
    if once:
        view = discord.ui.View.from_message(interaction.message)
        spent = [b for b in view.children if decides(b.custom_id)]
        for button in spent:
            button.disabled = True
        await interaction.response.edit_message(view=view)
    else:
        await interaction.response.defer(ephemeral=True, thinking=True)  # it takes a while
    words, done = await press_verdict(core, me, me, custom_id) or (links.NOT_FOR_YOU, False)
    if once and not done:
        for button in spent:
            button.disabled = False
        await interaction.message.edit(view=view)
    await interaction.followup.send(words, ephemeral=True)


def build(handler: Handler, rules: Rules) -> discord.Client:
    bot = discord.Client(intents=intents())
    tree = discord.app_commands.CommandTree(bot)
    guild = discord.Object(id=int(rules.config.guild_id))
    polling: list[asyncio.Task] = []
    bot.connected = False  # discord.py stays "ready" through a disconnect; the healthcheck asks this

    @tree.command(
        name="link", description="Link your Discord account to your YETI account", guild=guild
    )
    async def link_command(interaction: discord.Interaction) -> None:
        me = str(interaction.user.id)
        await interaction.response.defer(ephemeral=True)  # private: nobody else sees the names
        words, members = await links.choices(handler.core, me)
        view = link_menu(me, members) if members else discord.utils.MISSING
        await interaction.followup.send(words, view=view, ephemeral=True)

    @tree.command(name="unlink", description="Unlink your Discord account from YETI", guild=guild)
    async def unlink_command(interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        await interaction.followup.send(
            await links.unlink(handler.core, str(interaction.user.id)), ephemeral=True
        )

    @bot.event
    async def on_disconnect() -> None:
        bot.connected = False

    @bot.event
    async def on_resumed() -> None:
        bot.connected = True

    @bot.event
    async def on_ready() -> None:
        bot.connected = True
        log.info("Discord: logged in as %s", bot.user)
        for guild in bot.guilds:
            if str(guild.id) != rules.config.guild_id:
                log.warning("Leaving a guild that is not the configured one")
                await guild.leave()
        try:
            synced = await tree.sync(guild=guild)  # this server only, so it shows at once
            log.info("Discord: %d slash commands registered", len(synced))
        except discord.HTTPException:
            log.exception("Discord: could not register /link and /unlink (see the README)")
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
        custom_id = interaction.data["custom_id"]
        if links.menu_owner(custom_id) is not None:
            chosen = interaction.data.get("values") or [""]
            words = await links.pick(
                handler.core, me, custom_id, chosen[0], name_of(interaction.user)
            )
            await interaction.response.send_message(words or links.NOT_FOR_YOU, ephemeral=True)
            return
        # A DM has no guild, and only its two people can see it. Core acts as `me` either way.
        if custom_id.startswith(f"{VERDICT_PREFIX}:"):
            if interaction.guild_id is not None:
                return
            await answer_verdict(interaction, handler.core, me, custom_id)
            return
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
