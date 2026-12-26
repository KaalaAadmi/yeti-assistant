"""The nightly backup, and the check that one happened. `python -m yeti.backup` in the `yeti-backup`
container: one dump of each database through a login that can only read, the vault, the running
timers and a manifest, in one folder per night that Backrest picks up. `now` runs one and exits.

It reads its own few settings and nothing of core's: no secret key, no vault login. What is left out
on purpose: the cached Vaultwarden credentials (`credential_cache`), and everything else in Valkey
(request states, one-use tickets, rate counts, wake states: all short-lived or rebuilt, and a wake
state from last night would be worse than none). `yeti.restore` puts a folder back.
"""

import asyncio
import fcntl
import hashlib
import json
import logging
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urlsplit, urlunsplit
from uuid import uuid4

import asyncpg

from yeti import clock as clk
from yeti import heartbeat
from yeti.timers import _dump as dump_timer

log = logging.getLogger("yeti.backup")

KEEP = 7
AT = "02:30"  # Dublin
STAMP = re.compile(r"\d{8}T\d{6}Z")
LOCK = Path(tempfile.gettempdir()) / "yeti-backup.lock"  # one at a time: `now` and the night's
STATUS = "backup:last"  # in Valkey: what the worker reads
STATUS_TTL = 30 * 24 * 3600
STALE = timedelta(hours=26)
STEPS = ("database yeti", "database hindsight", "vault", "timers", "manifest", "schedule")
NO_DATA = {"yeti": ["public.credential_cache"]}  # Vaultwarden data never leaves in a backup
DUMP_TIMEOUT = 1800


class DumpFailed(Exception):
    pass


@dataclass(frozen=True)
class Config:
    databases: dict[str, str]  # name -> a read-only login's URL
    vault: Path
    folder: Path


def split_password(url: str) -> tuple[str, str]:
    """The URL without its password, and the password: it goes in the environment, never in argv."""
    parts = urlsplit(url)
    host = parts.netloc.rsplit("@", 1)[-1]
    netloc = f"{parts.username}@{host}" if parts.username else host
    return urlunsplit(parts._replace(netloc=netloc)), unquote(parts.password or "")


async def run_pg(args: list[str], env: dict[str, str]) -> None:
    """A Postgres client. What it prints is dropped: it can hold row data."""
    proc = await asyncio.create_subprocess_exec(
        *args, env=env, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
    )
    try:
        if await asyncio.wait_for(proc.wait(), DUMP_TIMEOUT):
            raise DumpFailed
    except TimeoutError:
        proc.kill()
        raise DumpFailed from None


async def migration_of(url: str) -> str:
    conn = await asyncpg.connect(url)
    try:
        return await conn.fetchval("SELECT max(version) FROM schema_migrations")
    finally:
        await conn.close()


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def copy_vault(vault: Path, to: Path) -> None:
    """Plain files and folders only. A link is never followed: one to `/proc/self/environ` would
    put this process's passwords in the backup."""

    def skip(folder: str, names: list[str]) -> list[str]:
        def plain(path: str) -> bool:  # no link, pipe or socket
            return not os.path.islink(path) and (os.path.isfile(path) or os.path.isdir(path))

        return [n for n in names if not plain(os.path.join(folder, n))]

    shutil.copytree(vault, to, ignore=skip, copy_function=shutil.copyfile)


def close_up(folder: Path) -> None:
    """Folders 0700, files 0600: `copytree` keeps the vault's own folder modes."""
    for path in (folder, *folder.rglob("*")):
        path.chmod(0o700 if path.is_dir() else 0o600)


def copies(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.is_dir() and STAMP.fullmatch(p.name))


def made_at(copy: Path) -> datetime:
    return datetime.strptime(copy.name, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)


def prune(folder: Path) -> None:
    """Keeps the newest of each of the last KEEP days that have one, so copies made by hand don't
    push earlier nights out, and everything from the last two days, so one made after something
    went wrong doesn't replace the good one from that night."""
    found = copies(folder)
    nights = {p.name[:8]: p for p in found}  # sorted, so a day's last one wins
    keep = set(list(nights.values())[-KEEP:])
    for old in found:
        if old not in keep and made_at(found[-1]) - made_at(old) > timedelta(hours=48):
            try:
                shutil.rmtree(old)
            except OSError as err:  # someone else's folder in here must not stop the backups
                log.error("An old backup could not be removed: %s (%s)", old.name,
                          type(err).__name__)  # fmt: skip


def overdue(folder: Path, now: datetime) -> bool:
    newest = copies(folder)[-1:] if folder.is_dir() else []
    if not newest:
        return True
    return now - made_at(newest[0]) > timedelta(hours=24)


def next_run(now: datetime) -> datetime:
    day = clk.today(now)
    at = clk.at_local(day, clk.parse_time(AT))
    return at if at > now else clk.at_local(day + timedelta(days=1), clk.parse_time(AT))


async def status(bus, now: datetime, step: str | None) -> None:
    """For the worker. Valkey being down must not end the job: a restart would dump again, over
    and over. The worker notices a status that stopped moving."""
    try:
        await write_status(bus, now, step)
    except Exception as err:  # boundary
        log.error("The backup's status could not be written: %s", type(err).__name__)


async def write_status(bus, now: datetime, step: str | None) -> None:
    old = json.loads(await bus.get(STATUS) or "{}")
    ok_at = now.isoformat() if step is None else old.get("ok_at")
    found = {"at": now.isoformat(), "ok": step is None, "step": step, "ok_at": ok_at}
    await bus.set(STATUS, json.dumps(found), STATUS_TTL)


async def run_once(*args, **kwargs) -> Path | None:
    """`one_backup`, in its turn: two at once would clear away each other's half-made folder."""
    with LOCK.open("w") as lock:
        await asyncio.to_thread(fcntl.flock, lock, fcntl.LOCK_EX)
        return await one_backup(*args, **kwargs)


async def one_backup(
    cfg: Config,
    now: datetime,
    timers,
    bus,
    dump: Callable[[list[str], dict[str, str]], Awaitable[None]] = run_pg,
    version: Callable[[str], Awaitable[str]] = migration_of,
) -> Path | None:
    """One night's folder, or None with the failed step in the status. It is written aside and
    renamed, so a half-made one is never picked up, and old ones go only after it is whole."""
    os.umask(0o077)
    step = "manifest"
    part = cfg.folder / f".partial-{uuid4().hex}"
    try:
        for stale in cfg.folder.glob(".partial-*"):
            shutil.rmtree(stale)
        part.mkdir(mode=0o700)
        for name, url in cfg.databases.items():
            step = f"database {name}"
            bare, password = split_password(url)
            out = [f"--exclude-table-data={t}" for t in NO_DATA.get(name, [])]
            args = ["pg_dump", "--format=custom", "--no-password", *out]
            env = {"PATH": os.environ.get("PATH", ""), "PGPASSWORD": password}
            await dump([*args, "--file", str(part / f"{name}.dump"), bare], env)
        step = "vault"
        copy_vault(cfg.vault, part / "vault")
        step = "timers"
        held = [json.loads(dump_timer(t)) for t in await timers.all()]
        (part / "timers.json").write_text(json.dumps(held))
        step = "manifest"
        manifest = {
            "made": now.isoformat(),
            "migration": await version(cfg.databases["yeti"]),
            "files": {
                p.relative_to(part).as_posix(): {"size": p.stat().st_size, "sha256": sha256(p)}
                for p in sorted(part.rglob("*"))
                if p.is_file()
            },
        }
        (part / "manifest.json").write_text(json.dumps(manifest, indent=1))
        close_up(part)
        made = part.rename(cfg.folder / f"{now.astimezone(UTC):%Y%m%dT%H%M%SZ}")
    except Exception as err:  # boundary: whatever it was, say which step and keep the old copies
        log.error("The backup failed at %s: %s", step, type(err).__name__)
        shutil.rmtree(part, ignore_errors=True)
        await status(bus, now, step)
        return None
    prune(cfg.folder)
    await status(bus, now, None)
    log.info("Backup written: %s", made.name)
    return made


async def watch(st, now: datetime) -> None:
    """The worker's job: one notice to Arnav for a failed backup, or none for 26 hours."""
    if st.settings.is_dev:
        return
    found = json.loads(await st.bus.get(STATUS) or "{}")
    since = found.get("ok_at")
    if since is None:  # never yet: count from the first time anyone looked
        since = await st.bus.get("backup:since")
        if since is None:
            since = now.isoformat()
            await st.bus.set("backup:since", since, STATUS_TTL)
    if found.get("ok") is False:
        step = found.get("step")
    elif now - datetime.fromisoformat(since) > STALE:
        step = "schedule"
    else:
        return
    step = step if step in STEPS else "unknown"
    owner = await st.users.by_role("owner")
    told = f"backup:told:{clk.today(now)}"
    if owner is None or await st.bus.get(told):
        return
    text = f"The backup failed at: {step}."
    await st.outbox.notify(owner.id, "backup_failed", uuid4(), text, queue_unlinked=True)
    await st.bus.set(told, "1", 36 * 3600)  # only once it went: a failed send is tried again


def from_env() -> Config:
    return Config(
        databases={
            "yeti": os.environ["BACKUP_DATABASE_URL"],
            "hindsight": os.environ["BACKUP_HINDSIGHT_DATABASE_URL"],
        },
        vault=Path(os.environ["BACKUP_VAULT"]),
        folder=Path(os.environ["BACKUP_FOLDER"]),
    )


async def beat() -> None:
    while True:
        heartbeat.beat()
        await asyncio.sleep(30)


async def main(once: bool) -> int:
    from yeti.live import ValkeyBus
    from yeti.logs import redact_logs
    from yeti.timers import ValkeyTimers

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    redact_logs()
    cfg = from_env()
    bus, timers = ValkeyBus(os.environ["VALKEY_URL"]), ValkeyTimers(os.environ["VALKEY_URL"])
    if once:
        return 0 if await run_once(cfg, datetime.now(UTC), timers, bus) else 1
    beating = asyncio.create_task(beat())
    try:
        if overdue(cfg.folder, datetime.now(UTC)):
            await run_once(cfg, datetime.now(UTC), timers, bus)
        while True:
            due = next_run(datetime.now(UTC))
            while (left := (due - datetime.now(UTC)).total_seconds()) > 0:  # noqa: ASYNC110
                await asyncio.sleep(min(left, 60))  # short naps: a changed clock is noticed
            await run_once(cfg, datetime.now(UTC), timers, bus)
    finally:
        beating.cancel()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1:] == ["now"])))
