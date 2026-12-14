"""`uv run python -m yeti.evals`: run every case against the gateway's roles in `.env`.

    --only main-agent   run one group, or one case id
    --delay 2           seconds between model calls (Groq's free tier)
    --compare           do not run: per prompt, compare the newest run with the latest earlier
                        run that scored that prompt on the same models

Exit codes: 0 fine, 1 a prompt's score dropped (`--compare`), 2 could not run.
"""

import argparse
import asyncio
import logging
import sys

import asyncpg

from yeti.credentials import Credentials, CredentialsUnavailable, litellm_api_key
from yeti.db import PgCacheStore
from yeti.evals.cases import CaseError, load_cases
from yeti.evals.runner import DELAY_SECONDS, gateway_roles, run_cases, table
from yeti.evals.store import PgEvalStore, compare
from yeti.models import Gateway
from yeti.settings import Settings, load_settings

log = logging.getLogger("yeti.evals")


async def api_key(settings: Settings, pool: asyncpg.Pool | None) -> str:
    """As in chat: the `.env` key in development, the vault's `litellm` item elsewhere."""
    creds = Credentials(settings, PgCacheStore(pool))  # type: ignore[arg-type]
    if not settings.is_dev:
        await creds.load()
    return litellm_api_key(settings, creds)


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m yeti.evals", description=__doc__)
    parser.add_argument("--only", help="a group name or a case id")
    parser.add_argument("--delay", type=float, default=DELAY_SECONDS)
    parser.add_argument("--compare", action="store_true")
    args = parser.parse_args(argv)
    settings = load_settings()
    try:
        pool = await asyncpg.create_pool(settings.asyncpg_dsn, min_size=1, max_size=1)
    except OSError as err:
        pool = None
        print(
            f"No database ({type(err).__name__}): the result will not be stored.", file=sys.stderr
        )
    store = PgEvalStore(pool) if pool else None
    try:
        if args.compare:
            if store is None:
                return 2
            ok, text = await compare(store)
            print(text)
            return 0 if ok else 1
        try:
            cases = load_cases()
        except CaseError as err:
            print(f"Bad eval case: {err}", file=sys.stderr)
            return 2
        if args.only:
            cases = [c for c in cases if args.only in (c.id, c.group, c.prompt)]
            if not cases:
                print(f"No case or prompt called {args.only!r}.", file=sys.stderr)
                return 2
        try:
            key = await api_key(settings, pool)
            roles = await gateway_roles(settings.litellm_base_url, key)
        except (CredentialsUnavailable, OSError, ValueError) as err:
            print(
                f"Can't reach the gateway at {settings.litellm_base_url}: {type(err).__name__}",
                file=sys.stderr,
            )
            return 2
        run = await run_cases(
            cases,
            Gateway(settings.litellm_base_url, key, timeouts=settings.model_timeouts),
            roles,
            delay=args.delay,
            progress=lambda r: print(f"{r.status:<8} {r.id}", flush=True),
        )
        print()
        print(table(run))
        if not run.storable:
            print(
                "\nNot stored: the model did not answer every case (a daily token limit or a "
                "rate limit), and a run with a gap would make --compare lie. Try again later, or "
                "run fewer groups at a time with --only.",
                file=sys.stderr,
            )
            return 2
        if store:
            await store.save(run)
            print("\nStored one row in eval_runs.")
        return 0
    finally:
        if pool:
            await pool.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("yeti.models").setLevel(logging.ERROR)  # a failed case is in the table
    raise SystemExit(asyncio.run(main()))
