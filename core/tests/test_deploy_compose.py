"""The box's compose project, held to its rules: what is published, who is on which network, what
each container may do, and that every setting reaches the service that reads it."""

import os
import re
from pathlib import Path

import pytest
import yaml

from yeti.settings import Settings

ROOT = Path(__file__).parents[2]
FILE = ROOT / "deploy/compose.yaml"
ENV_EXAMPLE = ROOT / "deploy/.env.example"
COMPOSE = yaml.safe_load(FILE.read_text())
SERVICES = COMPOSE["services"]
OURS = {"yeti", "yeti-worker", "yeti-web", "yeti-discord", "yeti-migrate"}
# read only in development, or by nobody in a container (the image sets host and port itself)
NOT_IN_PRODUCTION = {
    "yeti_host", "yeti_port", "yeti_dev_login", "bw_ca_cert", "connectors_live", "dev_email_to",
    "media_live_requests", "fake_tool_delay_ms", "litellm_api_key",
}  # fmt: skip


def env(name):
    return SERVICES[name].get("environment", {})


def referenced(value) -> set[str]:
    """Every ${NAME} anywhere in a service."""
    return set(re.findall(r"(?<!\$)\$\{([A-Z0-9_]+)", str(value)))


def test_these_are_the_services():
    assert set(SERVICES) == OURS | {"yeti-valkey"}


def test_only_cores_port_is_published_and_only_on_loopback():
    published = {n: s["ports"] for n, s in SERVICES.items() if "ports" in s}
    assert published == {"yeti": ["127.0.0.1:8000:8000"]}


def test_who_is_on_which_network():
    on = {n: sorted(s["networks"]) for n, s in SERVICES.items()}
    assert on == {
        "yeti": ["db", "homelab", "yeti-internal"],
        "yeti-worker": ["db", "homelab", "yeti-internal"],
        "yeti-valkey": ["yeti-internal"],
        "yeti-web": ["homelab"],
        "yeti-discord": ["homelab"],
        "yeti-migrate": ["db"],
    }
    assert COMPOSE["networks"] == {
        "homelab": {"external": True},
        "db": {"external": True},
        "yeti-internal": {"internal": True},
    }


def test_the_bots_address_is_fixed_and_it_calls_core_over_that_network():
    assert SERVICES["yeti-discord"]["networks"]["homelab"] == {
        "ipv4_address": "${YETI_BOT_ADDRESS:?}"
    }
    # a name that exists on `homelab` only, so core sees the bot's fixed address and no other
    assert SERVICES["yeti"]["networks"]["homelab"] == {"aliases": ["yeti-box"]}
    assert env("yeti-discord")["YETI_CORE_URL"] == "http://yeti-box:8000"
    others = SERVICES["yeti"]["networks"]
    assert not any("yeti-box" in str(others[n]) for n in ("db", "yeti-internal"))


@pytest.mark.parametrize("name", SERVICES)
def test_a_container_can_do_very_little(name):
    s = SERVICES[name]
    assert s["read_only"] is True
    assert s["cap_drop"] == ["ALL"]
    assert s["security_opt"] == ["no-new-privileges:true"]
    assert s["init"] is True
    assert any(t.split(":")[0] == "/tmp" for t in s["tmpfs"])
    assert re.fullmatch(r"\d+[mg]", s["mem_limit"])
    assert s["logging"] == {"driver": "json-file", "options": {"max-size": "10m", "max-file": "5"}}
    assert s["environment"]["TZ"] == "Europe/Dublin"
    for never in ("privileged", "cap_add", "devices", "pid", "network_mode", "env_file", "ipc",
                  "userns_mode", "volumes_from"):  # fmt: skip
        assert never not in s, never
    assert "docker.sock" not in str(s)


def test_every_user_is_a_number_that_is_not_root():
    assert SERVICES["yeti-valkey"]["user"] == "999:1000"
    for name in ("yeti", "yeti-worker"):  # whoever owns the vault, so they can write to it
        assert SERVICES[name]["user"] == "${YETI_UID:?}:${YETI_GID:?}"
    for name in ("yeti-web", "yeti-discord", "yeti-migrate"):
        assert "user" not in SERVICES[name]  # the image's own, held by test_deploy_images


def test_mounts_are_these_and_no_more():
    mounted = {n: s["volumes"] for n, s in SERVICES.items() if "volumes" in s}
    core = ["${YETI_VAULT_DIR:?}:/vault", "${YETI_APNS_KEY_FILE:-/dev/null}:/run/apns.p8:ro"]
    assert mounted == {
        "yeti": core,
        "yeti-worker": core,
        "yeti-valkey": ["yeti-valkey:/data"],
    }
    assert env("yeti")["OBSIDIAN_VAULT_PATH"] == "/vault"


def test_valkey_needs_a_password_and_keeps_what_it_holds():
    s = SERVICES["yeti-valkey"]
    command = " ".join(s["command"])
    assert "requirepass %s" in command and "appendonly yes" in command
    assert "${YETI_VALKEY_PASSWORD" not in command + str(s["healthcheck"])  # not in any argument
    assert s["environment"]["VALKEY_PASSWORD"] == "${YETI_VALKEY_PASSWORD:?}"
    for name in ("yeti", "yeti-worker"):
        assert env(name)["VALKEY_URL"] == "redis://:${YETI_VALKEY_PASSWORD:?}@yeti-valkey:6379/0"
    assert "VALKEY_PASSWORD" not in str(env("yeti-discord"))


def test_images_are_ours_by_tag_and_others_by_digest():
    for name, s in SERVICES.items():
        image = s["image"]
        if name in OURS:
            assert re.fullmatch(r"ghcr\.io/kaalaaadmi/yeti-[a-z]+:\$\{YETI_IMAGE_TAG:\?\}", image)
        else:
            assert re.search(r"@sha256:[0-9a-f]{64}$", image), image
        assert "build" not in s


def test_everything_has_a_healthcheck_but_the_step_that_ends():
    for name, s in SERVICES.items():
        if name == "yeti-migrate":
            assert (s["restart"], "healthcheck" in s) == ("no", False)
        else:
            assert s["restart"] == "unless-stopped"
            assert s["healthcheck"]["test"][0] in ("CMD", "CMD-SHELL")
    assert "http://127.0.0.1:8000/healthz" in str(SERVICES["yeti"]["healthcheck"])  # Q99


def test_migrations_run_first_with_the_only_owner_login():
    for name in ("yeti", "yeti-worker"):
        assert SERVICES[name]["depends_on"]["yeti-migrate"] == {
            "condition": "service_completed_successfully"
        }
        assert env(name)["DATABASE_URL"] == "${YETI_DATABASE_URL:?}"
    migrate = env("yeti-migrate")
    assert migrate["PGPASSWORD"] == "${YETI_MIGRATE_DB_PASSWORD:?}"
    for name in SERVICES:
        if name != "yeti-migrate":
            assert "MIGRATE" not in str(SERVICES[name]), name


def test_core_and_the_worker_run_as_production():
    for name in ("yeti", "yeti-worker", "yeti-discord"):
        assert env(name)["YETI_ENV"] == "production"
    assert SERVICES["yeti-worker"]["command"] == ["python", "-m", "yeti.worker"]
    assert env("yeti-worker") == env("yeti")
    assert "command" not in SERVICES["yeti"]  # the image's, which has --no-proxy-headers
    assert SERVICES["yeti-worker"]["stop_grace_period"] == "6m"  # longer than any model timeout


def test_the_web_gets_one_setting():
    assert env("yeti-web") == {"TZ": "Europe/Dublin", "OIDC_ISSUER_URL": "${OIDC_ISSUER_URL:?}"}


def test_every_setting_production_reads_reaches_core():
    wanted = {f.upper() for f in Settings.model_fields if f not in NOT_IN_PRODUCTION}
    assert wanted - set(env("yeti")) == set()
    assert set(env("yeti")) - wanted - {"TZ"} == set()  # and it is given nothing nobody reads


BOT = {
    "TZ", "YETI_ENV", "YETI_CORE_URL", "YETI_DISCORD_SERVICE_TOKEN", "YETI_DISCORD_BOT_TOKEN",
    "DISCORD_GUILD_ID", "DISCORD_OWNER_ID", "DISCORD_ALLOWED_CHANNEL_IDS",
    "DISCORD_ALWAYS_ANSWER_CHANNEL_IDS", "DISCORD_ALLOW_DMS",
}  # fmt: skip


def test_the_bot_has_almost_nothing():
    """It reads every message it can see, so it is the part most exposed to outside text."""
    bot = SERVICES["yeti-discord"]
    assert set(env("yeti-discord")) == BOT
    for never in ("DATABASE", "YETI_SECRET_KEY", "BW_", "VALKEY", "LITELLM", "PGPASS"):
        assert never not in str(bot), never
    assert list(bot["networks"]) == ["homelab"]
    for never in ("depends_on", "extra_hosts", "volumes", "secrets", "links"):
        assert never not in bot, never
    assert bot["mem_limit"] == "192m"  # discord.py and no `bw`
    others = {name: s for name, s in SERVICES.items() if name != "yeti-discord"}
    assert "DISCORD_BOT_TOKEN" not in str(others)


def example_names() -> list[str]:
    return re.findall(r"^([A-Z0-9_]+)=", ENV_EXAMPLE.read_text(), re.M)


def test_env_example_lists_exactly_what_the_compose_file_asks_for():
    names = example_names()
    assert len(names) == len(set(names))
    assert set(names) == referenced(COMPOSE["services"])


def test_env_example_holds_no_secret_and_explains_every_name():
    lines = ENV_EXAMPLE.read_text().splitlines()
    for i, line in enumerate(lines):
        if found := re.match(r"^([A-Z0-9_]+)=(.*)$", line):
            name, value = found.groups()
            if re.search(r"SECRET|PASSWORD|TOKEN|CLIENTID|_KEY_ID|DATABASE_URL", name):
                assert not value or "MIGRATE_DATABASE_URL" in name, name
            above = next(x for x in reversed(lines[:i]) if not re.match(r"^[A-Z0-9_]+=", x))
            assert above.startswith("#"), f"{name} has no comment"


@pytest.mark.skipif(not os.environ.get("CI"), reason="needs Docker; CI runs it")
def test_compose_itself_accepts_the_file():
    import subprocess

    values = {name: "1" for name in referenced(COMPOSE["services"])}
    # a mount's source must be a path, or Compose reads it as a volume's name
    values |= {"YETI_VAULT_DIR": "/srv/vault", "YETI_APNS_KEY_FILE": "/dev/null"}
    values["YETI_BOT_ADDRESS"] = "172.20.0.7"
    subprocess.run(
        ["docker", "compose", "-f", str(FILE), "config", "-q"], env=os.environ | values, check=True
    )
