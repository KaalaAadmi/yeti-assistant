import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException

from yeti.auth import require_owner
from yeti.connectors.registry import Registry, build_registry
from yeti.credentials import REFRESH_SECONDS, Credentials
from yeti.db import PgCacheStore, PgUserStore, connect, run_migrations
from yeti.dev_seed import seed_dev_users
from yeti.settings import Settings, load_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("yeti")


async def refresh(app: FastAPI) -> None:
    await app.state.credentials.load()
    app.state.registry = await build_registry(app.state.settings, app.state.credentials)


async def refresh_forever(app: FastAPI) -> None:
    import asyncio

    while True:
        await asyncio.sleep(REFRESH_SECONDS)
        try:
            await refresh(app)
        except Exception:  # keep the loop alive: the next tick tries again
            log.exception("Credential refresh failed")


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        import asyncio

        s = app.state.settings
        if s.ignored_in_production:
            log.warning("Ignored in production: %s", ", ".join(s.ignored_in_production))
        await run_migrations(s)
        pool = await connect(s)
        app.state.pool = pool
        app.state.users = PgUserStore(pool)
        await seed_dev_users(s, app.state.users)
        app.state.credentials = Credentials(s, PgCacheStore(pool))
        await refresh(app)
        task = None
        if s.bw_configured:
            task = asyncio.create_task(refresh_forever(app))
        else:
            what = "every connector is fake" if s.is_dev else "every connector is off"
            log.info("Credentials are off (no BW_* settings): %s", what)
        yield
        if task:
            task.cancel()
        await pool.close()

    app = FastAPI(title="YETI core", lifespan=lifespan)
    app.state.settings = settings or load_settings()
    app.state.registry = None

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/v1/dev/users")
    async def dev_users() -> list[dict[str, str]]:
        """The login picker's list. Does not exist unless development login is on."""
        if not app.state.settings.dev_login_enabled:
            raise HTTPException(404, "Not found")
        return [
            {"id": str(u.id), "display_name": u.display_name, "role": u.role}
            for u in await app.state.users.all()
        ]

    @app.get("/v1/health/connectors", dependencies=[Depends(require_owner)])
    async def connectors() -> list[dict[str, str | None]]:
        registry: Registry = app.state.registry
        return registry.public()

    @app.post("/v1/admin/credentials/reload", dependencies=[Depends(require_owner)])
    async def reload_credentials() -> dict[str, object]:
        await refresh(app)
        return {"source": app.state.credentials.source, "items": app.state.credentials.names}

    return app


def __getattr__(name: str) -> FastAPI:  # `uvicorn yeti.main:app`, built only when asked for
    if name == "app":
        return create_app()
    raise AttributeError(name)
