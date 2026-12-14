"""`/link` and `/unlink`: the words and the checks, with no discord.py in here (tested on fakes).

`/link` shows the household's names to the person who typed it, privately. Picking a name only
asks. The person picked approves in their own app, and the bot says the result by DM. Nothing here
names who somebody linked to in a channel: every answer is ephemeral or a DM.
"""

import logging

import httpx2

log = logging.getLogger(__name__)

NOBODY = "There is nobody to pick yet. Ask Arnav to add you to the household first."
PICK = "Which of these are you? They'll be asked to approve it in the YETI app."
ASKED = "Asked. They have an hour to approve it in the YETI app. I'll message you here."
UNLINKED = "Unlinked. You're a guest again until you link."
DOWN = "I can't reach YETI's core right now. Try again in a minute."
REFUSED = "That didn't work."
NOT_FOR_YOU = "That menu isn't yours. Type /link to get your own."
MENU_PREFIX = "link"


def menu_id(discord_user_id: str) -> str:
    """The menu belongs to who asked for it: only they can use it (`link:<their id>`)."""
    return f"{MENU_PREFIX}:{discord_user_id}"


def menu_owner(custom_id: str) -> str | None:
    head, _, owner = custom_id.partition(":")
    return owner if head == MENU_PREFIX and owner else None


async def choices(core, discord_user_id: str) -> tuple[str, list[dict]]:
    """The words and the names for the menu. No names (core down, or an empty household) means no
    menu, only words."""
    try:
        members = await core.members(discord_user_id)
    except httpx2.HTTPError:
        return DOWN, []
    return (PICK, members) if members else (NOBODY, [])


async def pick(
    core, clicker_id: str, custom_id: str, person_id: str, discord_name: str
) -> str | None:
    """A name was picked in a menu. Only the person it was made for counts: for anyone else the
    answer is None (ignore it) and core hears nothing."""
    if menu_owner(custom_id) != clicker_id:
        return None
    try:
        made, words = await core.link(clicker_id, person_id, discord_name)
    except httpx2.HTTPError:
        return DOWN
    return ASKED if made else (words or REFUSED)


async def unlink(core, discord_user_id: str) -> str:
    try:
        done, words = await core.unlink(discord_user_id)
    except httpx2.HTTPError:
        return DOWN
    return UNLINKED if done else (words or REFUSED)
