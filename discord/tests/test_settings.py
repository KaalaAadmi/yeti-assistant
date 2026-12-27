"""The bot reads every message it can see, so it holds as little as it can: core's address, its two
tokens and its channel rules. No database, no secret key, no vault."""

from pathlib import Path

import pytest

from yeti_discord.settings import BotSettings, load_settings

SRC = Path(__file__).parents[1] / "yeti_discord"
ENOUGH = {"yeti_discord_service_token": "s" * 32, "yeti_discord_bot_token": "b" * 32}


def test_these_are_all_the_settings_the_bot_has():
    assert set(BotSettings.model_fields) == {
        "yeti_env",
        "yeti_core_url",
        "yeti_discord_service_token",
        "yeti_discord_bot_token",
        "discord_guild_id",
        "discord_owner_id",
        "discord_allowed_channel_ids",
        "discord_always_answer_channel_ids",
        "discord_allow_dms",
    }


def test_it_starts_with_nothing_of_cores(monkeypatch):
    for name in ("DATABASE_URL", "YETI_SECRET_KEY", "VALKEY_URL", "LITELLM_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DISCORD_ALLOWED_CHANNEL_IDS", "1, 2,")
    got = BotSettings(_env_file=None, **ENOUGH)
    assert got.discord_allowed_channel_ids == ["1", "2"]
    assert got.yeti_core_url == "http://127.0.0.1:8000"


@pytest.mark.parametrize(
    "name", ["YETI_DISCORD_SERVICE_TOKEN", "YETI_DISCORD_BOT_TOKEN", "DISCORD_GUILD_ID"]
)
def test_a_missing_setting_stops_it_and_is_named(monkeypatch, name):
    values = {**{k.upper(): v for k, v in ENOUGH.items()}, "DISCORD_GUILD_ID": "1"}
    for key, value in (values | {name: ""}).items():
        monkeypatch.setenv(key, value)
    with pytest.raises(SystemExit, match=name):
        load_settings(env_file=None)


def test_a_bad_setting_is_named_and_never_echoed(monkeypatch):
    monkeypatch.setenv("YETI_ENV", "secret-looking-value")
    with pytest.raises(SystemExit) as stopped:
        load_settings(env_file=None)
    assert "YETI_ENV" in str(stopped.value) and "secret-looking" not in str(stopped.value)


def test_it_never_reaches_for_the_database_or_the_vault():
    for file in SRC.glob("*.py"):
        text = file.read_text()
        for never in ("yeti.db", "yeti.credentials", "asyncpg", "valkey"):
            assert never not in text, f"{file.name}: {never}"
