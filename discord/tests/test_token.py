import json

import pytest
from yeti.credentials import Credentials
from yeti.settings import Settings

from yeti_discord.token import bot_token


class NoCache:
    async def load(self):
        return []

    async def replace(self, rows):
        pass


async def fake_bw(args, env):
    match args:
        case ["unlock", *_]:
            return "session"
        case ["list", "collections"]:
            return json.dumps([{"id": "c1", "name": "YETI"}])
        case ["list", "items", *_]:
            return json.dumps(
                [{"name": "discord", "login": {"password": "discord-bot-token-0123456789"}}]
            )
        case _:
            return ""


def settings(**overrides) -> Settings:
    values = {
        "yeti_secret_key": "k" * 64,
        "database_url": "x",
        "valkey_url": "x",
        "litellm_base_url": "x",
        "litellm_api_key": "x",
        "bw_server": "https://vault.example",
        "bw_clientid": "c",
        "bw_clientsecret": "c" * 20,
        "bw_password": "p" * 20,
    }
    return Settings(_env_file=None, **{**values, **overrides})


async def test_the_token_comes_from_the_discord_item():
    creds = Credentials(settings(), NoCache(), run=fake_bw)
    await creds.load()
    assert bot_token(creds) == "discord-bot-token-0123456789"


async def test_no_discord_item_means_the_bot_does_not_start():
    creds = Credentials(settings(bw_server=None), NoCache(), run=fake_bw)
    await creds.load()
    with pytest.raises(SystemExit, match="discord"):
        bot_token(creds)


def test_the_token_is_not_a_setting():
    assert not any("token" in f and "service" not in f for f in Settings.model_fields)
