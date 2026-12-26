"""YETI's own settings, loaded from `.env` in the repo root whatever the working folder."""

import os
from ipaddress import IPv4Address, IPv6Address
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, PrivateAttr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from yeti.net import is_tailscale

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = REPO_ROOT / ".env"

CsvList = Annotated[list[str], NoDecode]
AddressList = Annotated[list[IPv4Address | IPv6Address], NoDecode]


class MissingSetting(ValueError):
    """A setting that is required only in some environments (so not a plain required field)."""


class BadSetting(ValueError):
    """A setting core refuses to run with. The message names it."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_ignore_empty=True, extra="ignore", hide_input_in_errors=True
    )

    # A typo such as "prod" fails start-up instead of silently enabling fake connectors.
    yeti_env: Literal["development", "production"] = "development"
    yeti_host: str = "127.0.0.1"
    yeti_port: int = 8000
    yeti_secret_key: str
    yeti_allowed_origins: CsvList = []
    # For invite links. Required in production; development falls back to localhost.
    yeti_web_url: str | None = None
    yeti_dev_login: bool = False
    yeti_personality_default: Literal["composed", "tired"] = "composed"  # the house style

    database_url: str
    valkey_url: str

    bw_server: str | None = None
    bw_clientid: str | None = None
    bw_clientsecret: str | None = None
    bw_password: str | None = None
    bw_collection: str = "YETI"
    bw_ca_cert: str | None = None  # work laptop: the mkcert CA for the test vault. Empty elsewhere.

    connectors_live: CsvList = []
    dev_email_to: str | None = None
    media_live_requests: bool = False  # dev only: a live Sherpa may take real requests
    fake_tool_delay_ms: Annotated[int, Field(ge=0)] = 0  # dev only: fake tools answer this slowly

    litellm_base_url: str
    litellm_api_key: str | None = None  # required in development; production reads the vault
    yeti_tts_voice: str = ""  # the spoken reply's voice; empty lets LiteLLM's mapping decide
    # Seconds each role may take before core gives up. Thinking roles need minutes.
    model_timeout_fast: Annotated[float, Field(gt=0)] = 30
    model_timeout_private: Annotated[float, Field(gt=0)] = 30
    model_timeout_deep: Annotated[float, Field(gt=0)] = 300
    model_timeout_coder: Annotated[float, Field(gt=0)] = 300
    model_timeout_writer: Annotated[float, Field(gt=0)] = 300
    model_timeout_vision: Annotated[float, Field(gt=0)] = 120

    oidc_issuer_url: str | None = None  # exactly as the token's `iss`, trailing slash and all
    oidc_client_id: str | None = None
    # Where core reads the signing keys, when not through the issuer's discovery (an inside name).
    oidc_jwks_url: str | None = None
    yeti_owner_email: str | None = None  # who becomes the first owner; unused once there is one
    # Caddy's one address. Only its X-Forwarded-For is believed.
    yeti_trusted_proxy: IPv4Address | IPv6Address | None = None
    # cloudflared's one address. Only from there is CF-Connecting-IP believed, for the rate limit.
    yeti_tunnel_address: IPv4Address | IPv6Address | None = None

    # Who else may call the box's routes, one address each: the bot, Prometheus, and the address the
    # host's own callers arrive from (Docker's gateway). Core's loopback always may.
    yeti_box_callers: AddressList = []

    webauthn_rp_id: str = "localhost"
    webauthn_rp_name: str = "YETI"
    webauthn_origin: str = "http://localhost:3000"

    yeti_discord_service_token: str | None = None
    ha_webhook_secret: str | None = (
        None  # off (404) until set; Home Assistant's rest_command sends it
    )
    yeti_core_url: str = "http://127.0.0.1:8000"
    google_redirect_uri: str = (
        "http://localhost:8000/v1/connect/google/callback"  # as in Google Cloud
    )
    # Push to iPhones, straight to Apple. These exist only at home (the .p8 key never leaves it).
    apns_key_path: str | None = None
    apns_key_id: str | None = None
    apns_team_id: str | None = None
    apns_bundle_id: str = "dev.yeti.assistant"
    apns_sandbox: bool = False  # true for a development build, whose tokens Apple's sandbox knows

    discord_guild_id: str | None = None
    discord_owner_id: str | None = None
    discord_allowed_channel_ids: CsvList = []
    discord_always_answer_channel_ids: CsvList = []
    discord_allow_dms: bool = True

    # Hosts core will fetch a media poster from. Only TMDB's is in Sherpa's own code; the others
    # are whatever the *arr apps hand back, and core logs each one it refuses.
    poster_hosts: CsvList = ["image.tmdb.org"]
    searxng_url: str | None = None
    # The page fetcher refuses these names and everything under them.
    web_fetch_blocked_domains: CsvList = ["arnavbhattacharya.com"]
    met_eireann_forecast_url: str | None = None
    met_eireann_warnings_url: str = "https://www.met.ie/Open_Data/json/warning_IRELAND.json"
    tfi_realtime_url: str = "https://api.nationaltransport.ie/gtfsr/v2/TripUpdates"
    tfi_static_url: str = "https://www.transportforireland.ie/transitData/Data/GTFS_Realtime.zip"
    home_lat: float = 53.3498
    home_lon: float = -6.2603
    tfi_stop_ids: CsvList = []

    obsidian_vault_path: str = "./dev-data/vault"

    # Memory (Hindsight). Unset means memory is off: chat works and recall says "none".
    hindsight_url: str | None = None
    hindsight_api_key: str | None = None
    # The role Hindsight's own model calls use, via the gateway. Production must be yeti-private.
    hindsight_llm_role: str | None = None

    @field_validator(
        "yeti_allowed_origins",
        "connectors_live",
        "discord_allowed_channel_ids",
        "discord_always_answer_channel_ids",
        "tfi_stop_ids",
        "web_fetch_blocked_domains",
        "poster_hosts",
        "yeti_box_callers",
        mode="before",
    )
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @field_validator("bw_server")
    @classmethod
    def _bw_server_is_https(cls, value: str | None) -> str | None:
        """The API key and master password cross this connection, and `bw` refuses http anyway."""
        if value and not value.startswith("https://"):
            raise ValueError("BW_SERVER must be https")
        return value

    _ignored_in_production: list[str] = PrivateAttr(default_factory=list)

    @model_validator(mode="after")
    def _environment_rules(self) -> "Settings":
        if not self.is_dev and self.hindsight_llm_role not in (None, "yeti-private"):
            raise ValueError("HINDSIGHT_LLM_ROLE must be yeti-private in production")
        if self.is_dev:
            if not self.litellm_api_key:
                raise MissingSetting("LITELLM_API_KEY")
            self.yeti_web_url = self.yeti_web_url or "http://localhost:3000"
            return self
        if os.geteuid() == 0:  # the compose file's user is Arnav's to fill in
            raise BadSetting("core must not run as root: YETI_UID is the vault owner's number")
        if self.yeti_dev_login:  # refused, not ignored: whoever set it expects it to work
            raise BadSetting("YETI_DEV_LOGIN must be off in production")
        for name, value in (
            ("YETI_WEB_URL", self.yeti_web_url),
            ("OIDC_ISSUER_URL", self.oidc_issuer_url),
            ("OIDC_CLIENT_ID", self.oidc_client_id),
            ("YETI_TRUSTED_PROXY", str(self.yeti_trusted_proxy or "")),
            ("YETI_TUNNEL_ADDRESS", str(self.yeti_tunnel_address or "")),
            ("YETI_BOX_CALLERS", " ".join(map(str, self.yeti_box_callers))),
        ):
            if not (value or "").strip():
                raise MissingSetting(name)
        # a box caller is trusted for what it is, so it is never anything that relays for others
        relays = {self.yeti_trusted_proxy, self.yeti_tunnel_address}
        for caller in (getattr(a, "ipv4_mapped", None) or a for a in self.yeti_box_callers):
            if caller in relays or is_tailscale(caller):
                raise BadSetting(
                    "YETI_BOX_CALLERS holds the proxy, the tunnel or a Tailscale address"
                )
        # the keys that check every sign-in are found through the issuer
        if not self.oidc_issuer_url.startswith("https://"):
            raise BadSetting("OIDC_ISSUER_URL must be an https address in production")
        # a passkey is tied to the name it was made on
        name_ = (self.webauthn_rp_id or "").lower()
        if "." not in name_ or name_.replace(".", "").isdigit():
            raise BadSetting("WEBAUTHN_RP_ID must be the house's own name in production")
        origin = urlsplit(self.webauthn_origin or "")
        host = origin.hostname or ""
        if origin.scheme != "https" or not (host == name_ or host.endswith(f".{name_}")):
            raise BadSetting("WEBAUTHN_ORIGIN must be https on WEBAUTHN_RP_ID in production")
        for name, is_set in (
            ("CONNECTORS_LIVE", bool(self.connectors_live)),
            ("DEV_EMAIL_TO", bool(self.dev_email_to)),
            ("FAKE_TOOL_DELAY_MS", bool(self.fake_tool_delay_ms)),
            ("MEDIA_LIVE_REQUESTS", self.media_live_requests),
        ):
            if is_set:
                self._ignored_in_production.append(name)
        self.connectors_live, self.dev_email_to = [], None
        self.fake_tool_delay_ms = 0
        self.media_live_requests = False
        return self

    @property
    def ignored_in_production(self) -> list[str]:
        """Development-only settings that were set but are ignored here. Core warns about them."""
        return list(self._ignored_in_production)

    @property
    def model_timeouts(self) -> dict[str, float]:
        return {
            role: getattr(self, f"model_timeout_{role.removeprefix('yeti-')}")
            for role in (
                "yeti-fast",
                "yeti-private",
                "yeti-deep",
                "yeti-coder",
                "yeti-writer",
                "yeti-vision",
            )
        }

    @property
    def hindsight_role(self) -> str:
        """Memory holds private facts, so production never uses anything but yeti-private."""
        return self.hindsight_llm_role or ("yeti-fast" if self.is_dev else "yeti-private")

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
        missing += [
            str(e["ctx"]["error"])
            for e in err.errors()
            if e["type"] == "value_error" and isinstance(e["ctx"]["error"], MissingSetting)
        ]
        if missing:
            raise SystemExit(f"Missing required setting: {', '.join(missing)}") from None
        for e in err.errors():
            if e["type"] == "value_error" and isinstance(e["ctx"]["error"], BadSetting):
                raise SystemExit(f"Invalid setting: {e['ctx']['error']}") from None
        name = err.errors()[0]["loc"]
        raise SystemExit(f"Invalid setting: {name[0].upper() if name else 'combination'}") from None
