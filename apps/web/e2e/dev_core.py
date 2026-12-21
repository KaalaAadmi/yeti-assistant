"""The real core for web screenshots: fake connectors, seeded dev data, and `.env` is never read.

    createdb a scratch database (with the pgvector extension), then from the repo root:
    SHOTS_DATABASE_URL=postgresql+asyncpg://yeti_dev@localhost:5544/yeti_shots \\
        core/.venv/bin/python apps/web/e2e/dev_core.py

It serves port 8000. The model gateway points at a closed port, so chat answers fail here.
Memory uses core's in-process fake, so it is re-seeded at every start. FAKE DATA ONLY.
"""

import asyncio
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[3]
DB = os.environ.get("SHOTS_DATABASE_URL", "postgresql+asyncpg://yeti_dev@localhost:5432/yeti_shots")
if urlsplit(DB).hostname != "localhost":
    sys.exit("SHOTS_DATABASE_URL must be on localhost")

# Nothing from the shell or `.env` may turn a connector live or point core anywhere else.
PREFIXES = ("YETI_", "BW_", "DATABASE_", "VALKEY_", "LITELLM_", "CONNECTORS_", "HINDSIGHT_", "DISCORD_")
for key in [k for k in os.environ if k.startswith(PREFIXES)]:
    del os.environ[key]
vault = Path(tempfile.mkdtemp(prefix="yeti-shots-vault-"))
shutil.copytree(ROOT / "dev-data/vault", vault, dirs_exist_ok=True)
os.environ.update(
    YETI_ENV="development",
    YETI_DEV_LOGIN="true",
    YETI_SECRET_KEY="dev-screenshots-only",
    YETI_ALLOWED_ORIGINS="http://localhost:3000",
    DATABASE_URL=DB,
    VALKEY_URL="redis://localhost:6379/9",
    LITELLM_BASE_URL="http://127.0.0.1:9",
    LITELLM_API_KEY="none",
    OBSIDIAN_VAULT_PATH=str(vault),
)

import yeti.settings  # noqa: E402

yeti.settings.load_settings.__defaults__ = (None,)  # no env file

import httpx2  # noqa: E402
import uvicorn  # noqa: E402
from yeti.main import create_app  # noqa: E402
from yeti.memory import FakeBackend, Memory  # noqa: E402


async def seed(app, http: httpx2.AsyncClient) -> None:
    async def call(role: str, method: str, path: str, **json):
        r = await http.request(method, path, headers={"X-Dev-User": role}, json=json or None)
        if r.is_error:
            sys.exit(f"seed: {role} {method} {path} -> {r.status_code} {r.text}")
        return r.json() if r.content else None

    users = app.state.users
    arnav = await users.by_role("owner")
    app.state.memory = memory = Memory(FakeBackend())
    for text, tag, source in (
        ("Arnav takes the oat milk.", "personal", "Kitchen plans"),
        ("The bins go out on Tuesday night.", "personal", "House rules"),
        ("Physio for the left knee on Fridays.", "private", "Morning plans"),
    ):
        await memory.retain(arnav, text, tag=tag, source=source, source_at="2026-12-03")

    if await call("owner", "GET", "/v1/reminders"):  # the rest lives in Postgres: seed once
        return
    rooms = await call("owner", "GET", "/v1/home/rooms")
    bedroom = next((r for r in rooms if "Bedroom" in r["name"]), rooms[0])
    await call("owner", "PATCH", f"/v1/home/rooms/{bedroom['id']}", private_to=str(arnav.id))
    partner = await users.by_role("partner")
    await call("owner", "PUT", f"/v1/home/rooms/{bedroom['id']}/access", user_id=str(partner.id))

    for row in await call("owner", "GET", "/v1/lists"):
        for text in ("Oat milk", "Coffee beans", "Washing-up liquid"):
            await call("owner", "POST", f"/v1/lists/{row['id']}/items", text=text)

    soon = datetime.now().replace(second=0, microsecond=0) + timedelta(hours=3)
    await call("owner", "POST", "/v1/reminders", text="Call the landlord", when=soon.isoformat())
    await call("owner", "POST", "/v1/reminders", text="Bins out", repeat="FREQ=WEEKLY;BYDAY=TU", when=soon.isoformat())
    await call("owner", "POST", "/v1/reminders", text="Buy coffee", place="shop", event="arrive")

    await call("owner", "POST", "/v1/notes", title="Gift ideas", body="A film camera.\nConcert tickets.")
    await call("owner", "POST", "/v1/notes", title="Wifi and bins", body="Bins go out Tuesday.", scope="shared")

    for row in (await call("owner", "GET", "/v1/media/search?kind=movie&q=dune"))["results"][:1]:
        await call("partner", "POST", "/v1/media/requests", kind=row["kind"], ref=row["ref"], query="dune")

    await app.state.vault.propose("Home/Heating.md", "Heating comes on at 07:00.\n", "You said the heating now starts at seven.")

    # Two approvals from a flatmate: one waiting, one past its time.
    lock = next(d["name"] for r in await call("flatmate", "GET", "/v1/home/rooms") for d in r["devices"] if d["domain"] == "lock")
    await call("flatmate", "POST", "/v1/home/actions", action="lock", name=lock)
    old = await call("flatmate", "POST", "/v1/home/actions", action="lock", name=lock)
    await app.state.pool.execute("UPDATE approvals SET expires_at = now() - interval '1 hour' WHERE id = $1", old["approval_id"])


async def main() -> None:
    app = create_app()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8000, log_level="warning"))
    serving = asyncio.create_task(server.serve())
    while not server.started:
        if serving.done():
            return await serving
        await asyncio.sleep(0.1)
    async with httpx2.AsyncClient(base_url="http://127.0.0.1:8000", trust_env=False) as http:
        await seed(app, http)
        if not (await http.get("/v1/history", headers={"X-Dev-User": "owner"})).json():
            await http.post("/v1/chat", headers={"X-Dev-User": "owner"}, json={"message": "What is on the shopping list?"}, timeout=60)
        # Timers live in Valkey and run out, so there is always a fresh one.
        await http.post("/v1/timers", headers={"X-Dev-User": "owner"}, json={"label": "Pasta timer", "minutes": 600})
    print("dev core ready on http://127.0.0.1:8000", flush=True)
    await serving


asyncio.run(main())
