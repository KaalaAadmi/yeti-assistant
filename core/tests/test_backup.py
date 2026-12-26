"""The nightly backup and the restore. The file rules run anywhere. The round trip needs a Postgres
superuser (`BACKUP_TEST_PG`, a throwaway server: it creates and drops databases) and, for timers,
`BACKUP_TEST_VALKEY`."""

# the round trip drives psql and dbmate by hand, with nothing else on the loop
# ruff: noqa: ASYNC221, ASYNC240, E501

import asyncio
import json
import os
import shutil
import stat
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from uuid import uuid4

import pytest

from yeti import backup, restore
from yeti.live import MemoryBus
from yeti.timers import MemoryTimers, Timer

ROOT = Path(__file__).parents[2]
NOW = datetime(2027, 1, 5, 2, 30, tzinfo=UTC)


def config(tmp_path, **over):
    vault = tmp_path / "vault"
    (vault / "YETI").mkdir(parents=True, exist_ok=True)
    (vault / "YETI" / "a.md").write_text("a note")
    values = {
        "databases": {
            "yeti": "postgresql://yeti_backup:pw@h/yeti",
            "hindsight": "postgresql://yeti_backup:pw@h/hindsight",
        },  # fmt: skip
        "vault": vault,
        "folder": tmp_path / "out",
    }
    values["folder"].mkdir(exist_ok=True)
    return backup.Config(**values | over)


class FakeDump:
    """pg_dump: records how it was called, writes a file, or fails for one database."""

    def __init__(self, broken=""):
        self.calls, self.broken = [], broken

    async def __call__(self, args, env):
        self.calls.append((args, env))
        if self.broken and args[-1].endswith("/" + self.broken):
            raise backup.DumpFailed
        Path(args[args.index("--file") + 1]).write_bytes(b"dump of " + args[-1].encode())


async def version(url):
    return "20250101000030"


async def run(cfg, dump=None, timers=None, bus=None, now=NOW):
    return await backup.run_once(
        cfg, now, timers or MemoryTimers(), bus or MemoryBus(), dump or FakeDump(), version
    )


def modes(folder: Path):
    return {stat.S_IMODE(p.stat().st_mode) for p in [folder, *folder.rglob("*")] if p.is_dir()}, {
        stat.S_IMODE(p.stat().st_mode) for p in folder.rglob("*") if p.is_file()
    }


async def test_a_backup_holds_the_dumps_the_vault_the_timers_and_a_manifest(tmp_path):
    cfg, dump, timers = config(tmp_path), FakeDump(), MemoryTimers()
    due = NOW + timedelta(hours=1)
    await timers.add(Timer(uuid4(), uuid4(), "egg", due, 3600))
    made = await run(cfg, dump, timers)
    assert made == cfg.folder / "20270105T023000Z"
    manifest = json.loads((made / "manifest.json").read_text())
    assert set(manifest["files"]) == {
        "yeti.dump", "hindsight.dump", "vault/YETI/a.md", "timers.json"
    }  # fmt: skip
    assert manifest["migration"] == "20250101000030"
    assert manifest["files"]["vault/YETI/a.md"]["size"] == len("a note")
    assert len(manifest["files"]["yeti.dump"]["sha256"]) == 64
    assert json.loads((made / "timers.json").read_text())[0]["label"] == "egg"
    assert modes(made) == ({0o700}, {0o600})


async def test_no_password_is_on_a_command_line_and_no_cached_secret_is_dumped(tmp_path):
    dump = FakeDump()
    await run(config(tmp_path), dump)
    for args, env in dump.calls:
        assert ":pw@" not in " ".join(args) and env["PGPASSWORD"] == "pw"
    by_db = {args[-1].rsplit("/", 1)[1]: args for args, _ in dump.calls}
    assert "--exclude-table-data=public.credential_cache" in by_db["yeti"]


async def test_links_in_the_vault_are_never_followed(tmp_path):
    """A link to /proc/self/environ would put the database passwords in the backup."""
    cfg = config(tmp_path)
    secret = tmp_path / "secret"
    secret.write_text("PGPASSWORD=hunter2")
    (cfg.vault / "file-link").symlink_to(secret)
    (cfg.vault / "dir-link").symlink_to(tmp_path)
    os.mkfifo(cfg.vault / "pipe")
    made = await run(cfg)
    assert [p.relative_to(made / "vault").as_posix() for p in (made / "vault").rglob("*")] == [
        "YETI", "YETI/a.md"
    ]  # fmt: skip


@pytest.mark.parametrize("broken,step", [("yeti", "database yeti"), ("hindsight", "database hindsight")])  # fmt: skip
async def test_a_failure_names_only_the_step_and_keeps_the_old_copies(tmp_path, broken, step):
    cfg, bus = config(tmp_path), MemoryBus()
    for day in range(8):
        await run(cfg, now=NOW + timedelta(days=day), bus=bus)
    kept = sorted(p.name for p in cfg.folder.iterdir())
    assert len(kept) == 7 and kept[0] == "20270106T023000Z"  # the eighth replaced the first
    assert await run(cfg, FakeDump(broken), bus=bus, now=NOW + timedelta(days=9)) is None
    assert sorted(p.name for p in cfg.folder.iterdir()) == kept  # nothing pruned, nothing half made
    status = json.loads(await bus.get(backup.STATUS))
    assert (status["ok"], status["step"]) == (False, step)
    assert status["ok_at"] == (NOW + timedelta(days=7)).isoformat()


async def test_seven_nights_are_kept_and_nothing_younger_than_two_days_goes(tmp_path):
    cfg = config(tmp_path)
    for day in range(8):
        await run(cfg, now=NOW + timedelta(days=day))
    by_hand = NOW + timedelta(days=7, hours=9)  # after something went wrong at nine
    await run(cfg, now=by_hand)
    names = [p.name for p in sorted(cfg.folder.iterdir())]
    assert "20270112T023000Z" in names  # last night's good copy is still there
    assert [n[:8] for n in names] == [f"202701{d:02}" for d in (6, 7, 8, 9, 10, 11, 12, 12)]


async def test_an_old_copy_that_cannot_be_removed_does_not_stop_the_job(tmp_path, monkeypatch):
    cfg, bus = config(tmp_path), MemoryBus()
    for day in range(7):
        await run(cfg, now=NOW + timedelta(days=day))
    real = shutil.rmtree

    def stuck(path, *a, **kw):
        if Path(path).name.startswith("20270105"):
            raise PermissionError
        real(path, *a, **kw)

    monkeypatch.setattr(backup.shutil, "rmtree", stuck)
    assert await run(cfg, bus=bus, now=NOW + timedelta(days=7))
    assert json.loads(await bus.get(backup.STATUS))["ok"]


async def test_a_second_backup_waits_and_does_not_eat_the_first_ones_folder(tmp_path):
    cfg = config(tmp_path)
    started, go = asyncio.Event(), asyncio.Event()

    class Slow(FakeDump):
        async def __call__(self, args, env):
            await super().__call__(args, env)
            started.set()
            await go.wait()

    first = asyncio.create_task(run(cfg, Slow()))
    await started.wait()
    second = asyncio.create_task(run(cfg, now=NOW + timedelta(minutes=1)))
    await asyncio.sleep(0.2)
    go.set()
    assert await first and await second


async def test_valkey_being_down_does_not_end_the_job(tmp_path):
    class Down(MemoryBus):
        async def set(self, key, value, ttl):
            raise ConnectionError

    assert await run(config(tmp_path), bus=Down())  # the folder is written all the same


async def test_a_vault_that_cannot_be_read_is_a_failure(tmp_path):
    cfg, bus = config(tmp_path, vault=tmp_path / "gone"), MemoryBus()
    shutil.rmtree(tmp_path / "gone", ignore_errors=True)
    assert await run(cfg, bus=bus) is None
    assert json.loads(await bus.get(backup.STATUS))["step"] == "vault"


def test_the_next_run_is_half_past_two_in_dublin():
    winter = datetime(2027, 1, 5, 1, 0, tzinfo=UTC)
    assert backup.next_run(winter) == datetime(2027, 1, 5, 2, 30, tzinfo=UTC)
    summer = datetime(2027, 7, 5, 3, 0, tzinfo=UTC)  # Dublin is an hour ahead
    assert backup.next_run(summer) == datetime(2027, 7, 6, 1, 30, tzinfo=UTC)


async def test_a_first_start_backs_up_at_once_and_a_recent_copy_does_not(tmp_path):
    cfg = config(tmp_path)
    assert backup.overdue(cfg.folder, NOW)
    await run(cfg)
    assert not backup.overdue(cfg.folder, NOW + timedelta(hours=23))
    assert backup.overdue(cfg.folder, NOW + timedelta(hours=25))


# --- the notice ------------------------------------------------------------------------------


def watched(dev=False):
    sent = []

    class Box:
        async def notify(self, user_id, kind, notice_id, summary, **kw):
            sent.append((user_id, kind, summary))

    async def by_role(role):
        return SimpleNamespace(id="arnav")

    st = SimpleNamespace(
        settings=SimpleNamespace(is_dev=dev), bus=MemoryBus(), outbox=Box(),
        users=SimpleNamespace(by_role=by_role),
    )  # fmt: skip
    return st, sent


async def put(st, **status):
    await st.bus.set(backup.STATUS, json.dumps(status), 3600)


async def test_a_failed_backup_tells_arnav_once_naming_only_the_step():
    st, sent = watched()
    await put(st, at=NOW.isoformat(), ok=False, step="vault", ok_at=NOW.isoformat())
    for minutes in (0, 10, 20):
        await backup.watch(st, NOW + timedelta(minutes=minutes))
    assert sent == [("arnav", "backup_failed", "The backup failed at: vault.")]


async def test_a_backup_that_stopped_happening_is_noticed():
    st, sent = watched()
    ok = dict(at=NOW.isoformat(), ok=True, step=None, ok_at=NOW.isoformat())
    await put(st, **ok)
    await backup.watch(st, NOW + timedelta(hours=25))
    assert sent == []
    await backup.watch(st, NOW + timedelta(hours=27))
    assert [s for *_, s in sent] == ["The backup failed at: schedule."]


async def test_a_backup_that_never_ran_is_noticed_after_a_day():
    st, sent = watched()
    await backup.watch(st, NOW)
    await backup.watch(st, NOW + timedelta(hours=25))
    assert sent == []
    await backup.watch(st, NOW + timedelta(hours=27))
    assert len(sent) == 1


async def test_a_notice_that_could_not_be_sent_is_tried_again():
    st, sent = watched()
    real = st.outbox.notify

    async def broken(*a, **kw):
        raise ConnectionError

    st.outbox.notify = broken
    await put(st, at=NOW.isoformat(), ok=False, step="vault", ok_at=NOW.isoformat())
    with pytest.raises(ConnectionError):
        await backup.watch(st, NOW)
    st.outbox.notify = real
    await backup.watch(st, NOW + timedelta(minutes=10))
    assert len(sent) == 1


async def test_a_step_from_valkey_is_never_passed_on_as_written():
    st, sent = watched()
    await put(st, at=NOW.isoformat(), ok=False, step="<@everyone> click", ok_at=None)
    await backup.watch(st, NOW)
    assert [s for *_, s in sent] == ["The backup failed at: unknown."]


async def test_development_has_no_backup_to_watch():
    st, sent = watched(dev=True)
    await backup.watch(st, NOW)
    await backup.watch(st, NOW + timedelta(days=3))
    assert sent == []


# --- the restore -----------------------------------------------------------------------------


async def test_a_changed_or_missing_file_is_refused_before_anything_is_touched(tmp_path):
    made = await run(config(tmp_path))
    assert set(restore.verify(made)["files"]) >= {"yeti.dump"}
    (made / "vault" / "YETI" / "a.md").write_text("another note")
    with pytest.raises(restore.Refused, match="vault/YETI/a.md"):
        restore.verify(made)
    (made / "vault" / "YETI" / "a.md").unlink()
    with pytest.raises(restore.Refused):
        restore.verify(made)


async def test_a_manifest_cannot_reach_outside_its_folder(tmp_path):
    made = await run(config(tmp_path))
    manifest = json.loads((made / "manifest.json").read_text())
    manifest["files"]["../../etc/passwd"] = {"size": 1, "sha256": "0" * 64}
    (made / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(restore.Refused):
        restore.verify(made)


@pytest.mark.parametrize("plant", ["link", "file", "dir-link"])
async def test_anything_the_manifest_does_not_list_is_refused(tmp_path, plant):
    """The restore runs as root with the owner passwords: a link to them must not reach the vault."""
    made = await run(config(tmp_path))
    where = made / "vault" / "planted"
    if plant == "file":
        where.write_text("x")
    else:
        where.symlink_to(made / "vault" / "YETI" / "a.md" if plant == "link" else tmp_path)
    with pytest.raises(restore.Refused, match="planted"):
        restore.verify(made)


async def test_timers_already_due_are_not_brought_back(tmp_path):
    old, timers = MemoryTimers(), MemoryTimers()
    for label, due in (("past", NOW - timedelta(minutes=1)), ("next", NOW + timedelta(hours=1))):
        await old.add(Timer(uuid4(), uuid4(), label, due, 60))
    made = await run(config(tmp_path), timers=old, now=NOW - timedelta(hours=1))
    assert await restore.timers_from(made, timers, NOW) == 1
    assert [t.label for t in await timers.all()] == ["next"]


# --- the round trip --------------------------------------------------------------------------

SUPER = os.environ.get("BACKUP_TEST_PG", "")
VALKEY = os.environ.get("BACKUP_TEST_VALKEY", "")


def test_ci_runs_the_round_trip():
    """A skipped restore test proves nothing, so CI must not skip it."""
    if os.environ.get("CI"):
        assert SUPER and VALKEY


def psql(url, *args, sql=None):
    return subprocess.run(
        ["psql", "-qtA", "-v", "ON_ERROR_STOP=1", "-d", url, *args],
        input=sql, check=True, capture_output=True, text=True,
    ).stdout.strip()  # fmt: skip


def at(user, database):
    parts = urlsplit(SUPER)
    return f"postgresql://{user}@{parts.hostname}:{parts.port}/{database}"


def logins(database):
    args = [f"-v{n}_password={n}pw" for n in ("owner", "app", "hindsight", "backup")]
    args += [f"-vyeti_db={database}", f"-vhindsight_db={database}_hindsight"]
    psql(SUPER, *args, "-f", str(ROOT / "deploy/db-logins.sql"))


def drop(database):
    for name in (database, f"{database}_hindsight"):
        psql(SUPER, "-c", f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


@pytest.mark.skipif(not (SUPER and VALKEY), reason="needs a throwaway Postgres and Valkey")
async def test_a_dump_and_restore_gives_the_same_rows(tmp_path):
    from yeti.timers import ValkeyTimers

    names = (f"bk_{uuid4().hex[:8]}", f"bk_{uuid4().hex[:8]}")
    source, target = names
    try:
        for database in names:
            logins(database)
        subprocess.run(
            ["dbmate", "--migrations-dir", str(ROOT / "core/migrations"), "--no-dump-schema",
             "migrate"],  # fmt: skip
            check=True, capture_output=True,
            env=os.environ | {"DATABASE_URL":
                              at("yeti:ownerpw", source).replace("postgresql", "postgres")
                              + "?sslmode=disable"},
        )  # fmt: skip
        me, other = uuid4(), uuid4()
        psql(
            at("yeti_app:apppw", source),
            sql=f"""
            INSERT INTO users (id, display_name, role) VALUES ('{me}', 'A', 'owner');
            INSERT INTO users (id, display_name, role) VALUES ('{other}', 'B', 'partner');
            BEGIN; SELECT set_config('yeti.user_id', '{other}', true);
            INSERT INTO household_notes (id, author_id, scope, title, body)
              VALUES ('{uuid4()}', '{other}', 'personal', 't', 'only mine');
            COMMIT;
            INSERT INTO credential_cache VALUES
              ('litellm', 'VAULT-MARKER-user', 'x', 'http://VAULT-MARKER', now());
        """,
        )
        hindsight = at("hindsight:hindsightpw", f"{source}_hindsight")
        psql(hindsight, "-c", "CREATE TABLE memory_units (id int, v vector(3))")
        psql(hindsight, "-c", "INSERT INTO memory_units VALUES (1, '[1,2,3]')")

        counts = "SELECT format('%s %s %s', (SELECT count(*) FROM users), " \
            "(SELECT count(*) FROM household_notes), (SELECT count(*) FROM schema_migrations))"  # fmt: skip
        superuser = lambda db: f"{SUPER.rsplit('/', 1)[0]}/{db}"  # noqa: E731  (sees every row)
        before = psql(superuser(source), "-c", counts)

        cfg = config(tmp_path, databases={
            "yeti": at("yeti_backup:backuppw", source),
            "hindsight": at("yeti_backup:backuppw", f"{source}_hindsight"),
        })  # fmt: skip
        timers = ValkeyTimers(VALKEY)
        timer = Timer(uuid4(), me, "egg", datetime.now(UTC) + timedelta(hours=1), 3600)
        await timers.add(timer)
        made = await backup.run_once(cfg, datetime.now(UTC), timers, MemoryBus())
        assert made, "the backup failed"
        sql = subprocess.run(
            ["pg_restore", "-f", "-", str(made / "yeti.dump")],
            check=True, capture_output=True, text=True,
        ).stdout  # fmt: skip
        assert "only mine" in sql and "VAULT-MARKER" not in sql

        with pytest.raises(subprocess.CalledProcessError):  # the backup login only reads
            psql(at("yeti_backup:backuppw", source), "-c", "DELETE FROM users")

        await timers.cancel(me, timer.id)
        into = tmp_path / "restored"
        into.mkdir()
        urls = {
            "yeti": at("yeti:ownerpw", target),
            "hindsight": at("hindsight:hindsightpw", f"{target}_hindsight"),
        }
        await restore.run(made, urls, into, timers)
        assert psql(superuser(target), "-c", counts) == before
        rights = """SELECT c.relname || ' ' || coalesce(a.attname, '') || ' ' || acl
            FROM pg_class c
            LEFT JOIN pg_attribute a ON a.attrelid = c.oid AND a.attacl IS NOT NULL,
            LATERAL (SELECT x::text AS acl FROM unnest(coalesce(a.attacl, c.relacl)) x) y
            WHERE c.relnamespace = 'public'::regnamespace ORDER BY 1"""
        assert psql(superuser(target), "-c", rights) == psql(superuser(source), "-c", rights)
        # and what the next migration's tables will get, or core couldn't read them
        later = """SELECT pg_get_userbyid(d.defaclrole) || ' ' || d.defaclobjtype::text || ' ' || x::text
            FROM pg_default_acl d, unnest(d.defaclacl) x ORDER BY 1"""
        for db in ("", "_hindsight"):
            got = psql(superuser(target + db), "-c", later)
            assert got and got == psql(superuser(source + db), "-c", later)
        assert (
            psql(superuser(f"{target}_hindsight"), "-c", "SELECT v FROM memory_units") == "[1,2,3]"
        )
        assert (into / "YETI" / "a.md").read_text() == "a note"
        assert stat.S_IMODE((into / "YETI").stat().st_mode) == 0o750  # not for every user
        assert stat.S_IMODE((into / "YETI" / "a.md").stat().st_mode) == 0o640
        assert [t.label for t in await timers.of(me)] == ["egg"]
        # the app's login works on what came back, and still sees only its own notes
        seen = psql(
            at("yeti_app:apppw", target),
            sql=f"""
            BEGIN; SELECT set_config('yeti.user_id', '{me}', true);
            SELECT count(*) FROM household_notes; COMMIT;""",
        )
        assert seen.splitlines()[-1] == "0"
        assert psql(at("yeti_backup:backuppw", target), "-c", "SELECT count(*) FROM users") == "2"

        with pytest.raises(restore.Refused, match="not empty"):
            await restore.run(made, urls, tmp_path / "elsewhere", timers)
        with pytest.raises(restore.Refused, match="not empty"):
            await restore.run(made, urls, into, timers)
        await timers.cancel(me, timer.id)
        await timers.close()
    finally:
        for database in names:
            drop(database)
