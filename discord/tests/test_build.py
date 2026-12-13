"""The discord.py glue is only checked against the real bot (README), but it must at least build:
both slash commands exist and are for the configured server only."""

from types import SimpleNamespace

from yeti_discord import bot as glue
from yeti_discord.links import menu_id, menu_owner


async def test_the_bot_builds_with_link_and_unlink_for_the_configured_guild_only():
    rules = SimpleNamespace(config=SimpleNamespace(guild_id="123"))
    client = glue.build(SimpleNamespace(core=None), rules)
    tree = client._connection._command_tree
    assert {c.name for c in tree.get_commands(guild=glue.discord.Object(id=123))} == {
        "link",
        "unlink",
    }
    assert tree.get_commands() == []  # nothing global: other servers never see them


async def test_the_menu_carries_who_asked_for_it_and_caps_the_names():
    members = [{"id": str(i), "display_name": f"P{i}"} for i in range(30)]
    view = glue.link_menu("42", members)
    [menu] = view.children
    assert menu_owner(menu.custom_id) == "42" and menu.custom_id == menu_id("42")
    assert len(menu.options) == 25  # Discord's limit
