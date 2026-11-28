"""YETI's own settings, loaded from `.env` in the repo root whatever the working folder."""

from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlparse

from pydantic import ValidationError, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = REPO_ROOT / ".env"

CsvList = Annotated[list[str], NoDecode]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, env_ignore_empty=True, extra="ignore")

    # A typo such as "prod" fails start-up instead of silently enabling fake connectors.
    yeti_env: Literal["development", "production"] = "development"
    yeti_host: str = "127.0.0.1"
    yeti_port: int = 8000
    yeti_secret_key: str
    yeti_allowed_origins: CsvList = []
    yeti_dev_login: bool = False

    database_url: str
    valkey_url: str

    bw_server: str | None = None
    bw_clientid: str | None = None
    bw_clientsecret: str | None = None
    bw_password: str | None = None
    bw_collection: str = "YETI"

    connectors_live: CsvList = []
    dev_email_to: str | None = None

    litellm_base_url: str
    litellm_api_key: str

    oidc_issuer_url: str | None = None
    oidc_client_id: str | None = None

    webauthn_rp_id: str = "localhost"
    webauthn_rp_name: str = "YETI"
    webauthn_origin: str = "http://localhost:3000"

    yeti_discord_service_token: str | None = None
    yeti_core_url: str = "http://127.0.0.1:8000"
    discord_guild_id: str | None = None
    discord_owner_id: str | None = None
    discord_allowed_channel_ids: CsvList = []
    discord_always_answer_channel_ids: CsvList = []
    discord_allow_dms: bool = True

    searxng_url: str | None = None
    met_eireann_forecast_url: str | None = None
    home_lat: float = 53.3498
    home_lon: float = -6.2603
    tfi_stop_ids: CsvList = []

    obsidian_vault_path: str = "./dev-data/vault"

    @field_validator(
        "yeti_allowed_origins",
        "connectors_live",
        "discord_allowed_channel_ids",
        "discord_always_answer_channel_ids",
        "tfi_stop_ids",
        mode="before",
    )
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @field_validator("bw_server")
    @classmethod
    def _bw_server_is_https_unless_local(cls, value: str | None) -> str | None:
        """Plain http carries the API key and master password: allowed for this machine only."""
        if value and not value.startswith("https://"):
            local = urlparse(value)
            if local.scheme != "http" or local.hostname not in ("localhost", "127.0.0.1"):
                raise ValueError("BW_SERVER must be https, or http on localhost")
        return value

    @property
    def is_dev(self) -> bool:
        return self.yeti_env == "development"

    @property
    def dev_login_enabled(self) -> bool:
        return self.is_dev and self.yeti_dev_login

    @property
    def bw_configured(self) -> bool:
        return all((self.bw_server, self.bw_clientid, self.bw_clientsecret, self.bw_password))

    @property
    def asyncpg_dsn(self) -> str:
        return self.database_url.replace("postgresql+asyncpg://", "postgresql://", 1)


def load_settings(env_file: Path | None = ENV_FILE) -> Settings:
    """Exit with one line naming what is missing, instead of a pydantic traceback."""
    try:
        return Settings(_env_file=env_file)  # type: ignore[call-arg]
    except ValidationError as err:
        missing = [e["loc"][0].upper() for e in err.errors() if e["type"] == "missing"]
        if missing:
            raise SystemExit(f"Missing required setting: {', '.join(missing)}") from None
        raise SystemExit(f"Invalid setting: {err.errors()[0]['loc'][0].upper()}") from None
