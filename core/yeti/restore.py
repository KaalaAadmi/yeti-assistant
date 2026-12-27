"""Puts one night's folder back: `python -m yeti.restore <folder>`, through `deploy/restore.sh`.

Into empty databases and an empty vault folder only, and only if every file still matches the
manifest. It restores as each database's own owner, never a superuser, so row-level security and
the grants come back as they were. Timers that were already due are left out.
"""

# a one-off command with nothing else on its loop
# ruff: noqa: ASYNC240

import asyncio
import json
import os
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

import asyncpg

from yeti.backup import DumpFailed, run_pg, sha256, split_password
from yeti.timers import _load as load_timer


class Refused(Exception):
    """Why nothing, or only part, was restored."""


def verify(folder: Path) -> dict:
    try:
        manifest = json.loads((folder / "manifest.json").read_text())
        files = manifest["files"]
    except (OSError, ValueError, KeyError):
        raise Refused("no readable manifest.json in that folder") from None
    for name, expected in files.items():
        path = (folder / name).resolve()
        inside = path.is_relative_to(folder.resolve()) and not (folder / name).is_symlink()
        if not (
            inside
            and path.is_file()
            and path.stat().st_size == expected["size"]
            and sha256(path) == expected["sha256"]
        ):
            raise Refused(f"{name} is missing or not what the manifest says")
    # and nothing else: this runs as root with the owner passwords, and a link could name them
    for path in folder.rglob("*"):
        name = path.relative_to(folder).as_posix()
        if path.is_symlink() or (path.is_file() and name not in {*files, "manifest.json"}):
            raise Refused(f"{name} is not in the manifest")
    return manifest


async def empty(url: str) -> bool:
    conn = await asyncpg.connect(url)
    try:
        tables = await conn.fetch("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        names = {r["tablename"] for r in tables}
        if names - {"schema_migrations"}:
            return False
        return not names or not await conn.fetchval("SELECT count(*) FROM schema_migrations")
    finally:
        await conn.close()


# db-logins.sql's default privileges would add rights to each restored table that the dumped one
# had taken away. The dump brings its own grants, default ones included, so these go first.
NO_DEFAULTS = """
SELECT DISTINCT format('ALTER DEFAULT PRIVILEGES IN SCHEMA %I REVOKE ALL ON %s FROM %I', n.nspname,
  CASE d.defaclobjtype WHEN 'r' THEN 'TABLES' ELSE 'SEQUENCES' END, r.rolname)
FROM pg_default_acl d
JOIN pg_namespace n ON n.oid = d.defaclnamespace,
LATERAL aclexplode(d.defaclacl) a
JOIN pg_roles r ON r.oid = a.grantee
WHERE d.defaclrole = current_user::regrole AND d.defaclobjtype IN ('r', 'S')
"""


async def load_database(url: str, dump: Path) -> None:
    conn = await asyncpg.connect(url)
    try:  # db-logins.sql makes it, empty, and the dump brings its own
        await conn.execute("DROP TABLE IF EXISTS schema_migrations")
        for revoke in await conn.fetch(NO_DEFAULTS):
            await conn.execute(revoke[0])
    finally:
        await conn.close()
    bare, password = split_password(url)
    env = {"PATH": os.environ.get("PATH", ""), "PGPASSWORD": password}
    args = ["pg_restore", "--no-password", "--no-owner", "--no-comments", "--exit-on-error"]
    try:
        await run_pg([*args, "--single-transaction", "--dbname", bare, str(dump)], env)
    except DumpFailed:
        raise Refused(f"pg_restore failed on {dump.name}") from None


async def timers_from(folder: Path, timers, now: datetime) -> int:
    held = json.loads((folder / "timers.json").read_text())
    coming = [t for t in (load_timer(json.dumps(one)) for one in held) if t.due_at > now]
    for timer in coming:
        await timers.add(timer)
    return len(coming)


async def run(folder: Path, databases: dict[str, str], vault: Path, timers=None) -> None:
    """`timers` None: a drill, which leaves the running Valkey alone."""
    verify(folder)
    if vault.exists() and any(vault.iterdir()):
        raise Refused("the vault folder is not empty")
    for name, url in databases.items():
        if not await empty(url):
            raise Refused(f"the {name} database is not empty")
    for name in databases:  # a dump that can't even be read is found before anything is written
        try:
            await run_pg(["pg_restore", "--list", str(folder / f"{name}.dump")], dict(os.environ))
        except DumpFailed:
            raise Refused(f"{name}.dump is not a readable dump") from None
    try:
        await load(folder, databases, vault, timers)
    except Exception as why:  # boundary: half restored, and every retry would say "not empty"
        raise Refused(
            f"{why if isinstance(why, Refused) else type(why).__name__}. It is half restored:"
            " drop both databases, run db-logins.sql again, empty the vault folder, then retry."
        ) from None


async def load(folder: Path, databases: dict[str, str], vault: Path, timers) -> None:
    for name, url in databases.items():
        await load_database(url, folder / f"{name}.dump")
        print(f"ok    {name} restored")
    shutil.copytree(folder / "vault", vault, dirs_exist_ok=True, copy_function=shutil.copyfile)
    for path in (vault, *vault.rglob("*")):  # its owner writes, the backup reads by group
        path.chmod(0o750 if path.is_dir() else 0o640)
        if owner := os.environ.get("RESTORE_OWNER"):
            uid, gid = owner.split(":")
            os.chown(path, int(uid), int(gid))
    print("ok    vault restored")
    if timers is not None:
        print(f"ok    {await timers_from(folder, timers, datetime.now(UTC))} timer(s) restored")


async def main(args: list[str]) -> int:
    from yeti.timers import ValkeyTimers

    if len(args) != 1:
        print("usage: python -m yeti.restore <backup folder>")
        return 2
    databases = {
        "yeti": os.environ["RESTORE_DATABASE_URL"],
        "hindsight": os.environ["RESTORE_HINDSIGHT_DATABASE_URL"],
    }
    url = os.environ.get("RESTORE_VALKEY_URL")
    try:
        await run(Path(args[0]), databases, Path(os.environ["RESTORE_VAULT"]),
                  ValkeyTimers(url) if url else None)  # fmt: skip
    except Refused as why:
        print(f"REFUSED: {why}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1:])))
