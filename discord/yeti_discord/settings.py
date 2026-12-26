"""The bot's own settings, and no more. It is the part most exposed to outside text, so it has no
database, no vault and none of core's secrets: it talks to core's API with its service token."""

from typing import Literal

from pydantic import ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from yeti.settings import ENV_FILE, CsvList

REQUIRED = ("yeti_discord_service_token", "yeti_discord_bot_token", "discord_guild_id")


class BotSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_ignore_empty=True, extra="ignore", hide_input_in_errors=True
    )

    yeti_env: Literal["development", "production"] = "development"
    yeti_core_url: str = "http://127.0.0.1:8000"
    yeti_discord_service_token: str | None = None  # what core knows the bot by
    yeti_discord_bot_token: str | None = None  # what Discord knows it by
    discord_guild_id: str | None = None
    discord_owner_id: str | None = None
    discord_allowed_channel_ids: CsvList = []
    discord_always_answer_channel_ids: CsvList = []
    discord_allow_dms: bool = True

    @field_validator(
        "discord_allowed_channel_ids", "discord_always_answer_channel_ids", mode="before"
    )
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value


def load_settings(env_file=ENV_FILE) -> BotSettings:
    """Exit with one line naming what is wrong, never its value."""
    try:
        settings = BotSettings(_env_file=env_file)  # type: ignore[call-arg]
    except ValidationError as err:
        raise SystemExit(f"Invalid setting: {str(err.errors()[0]['loc'][0]).upper()}") from None
    if missing := [name.upper() for name in REQUIRED if not getattr(settings, name)]:
        raise SystemExit(f"Missing required setting: {', '.join(missing)}")
    return settings
