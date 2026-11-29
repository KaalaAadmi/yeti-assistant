"""Print core's OpenAPI document: `uv run python -m yeti.openapi > ../apps/web/openapi.json`.
Needs no database and no `.env`: the settings are placeholders, because routes are not run."""

import json

from yeti.main import create_app
from yeti.settings import Settings

settings = Settings(
    _env_file=None,  # type: ignore[call-arg]
    yeti_secret_key="x" * 64,
    database_url="postgresql://x",
    valkey_url="redis://x",
    litellm_base_url="http://x",
    litellm_api_key="sk-x",
)
print(json.dumps(create_app(settings).openapi(), indent=2, sort_keys=True))
