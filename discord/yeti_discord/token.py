"""The bot's token comes from the `discord` Vaultwarden item, through core's loader. Never `.env`."""

from yeti.credentials import Credentials


def bot_token(creds: Credentials) -> str:
    item = creds.get("discord")
    if item is None:
        raise SystemExit(
            "No `discord` item in the Vaultwarden YETI collection: the bot can't start."
        )
    return item.secret
