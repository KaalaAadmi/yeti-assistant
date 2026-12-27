"""deploy/preflight.sh: green on a good box, one plain line for each thing wrong, never a secret,
and nothing changed. A stand-in `docker` answers from a description of the box; deploy/smoke.sh
runs the same script against a real one."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

DEPLOY = Path(__file__).parents[2] / "deploy"
SECRET = "s3cret-never-printed"

FAKE_DOCKER = f"""#!{sys.executable}
import json, os, sys
box = json.load(open(os.environ["FAKE_BOX"]))
args = sys.argv[1:]
open(os.environ["FAKE_BOX"] + ".calls", "a").write(json.dumps(args) + "\\n")
def out(text): print(text); sys.exit(0)
def fail(text): print(text, file=sys.stderr); sys.exit(1)
if args[0] == "info":
    out(box["root"])
if args[:2] == ["network", "inspect"]:
    fmt, name = args[3], args[4]
    net = box["networks"].get(name) or fail("no such network")
    if "IPAM" in fmt:
        out("\\n".join(f"{{s}} {{r}}" for s, r in net.get("ipam", [])))
    if "Internal" in fmt:
        out("true" if net.get("internal") else "false")
    out("\\n".join(f"{{n}} {{c.get('ip', '')}}" for n, c in net.get("containers", {{}}).items()))
if args[0] == "inspect":
    fmt, name = args[2], args[3]
    for net in box["networks"].values():
        if name in net.get("containers", {{}}):
            out(" ".join(net["containers"][name].get("aliases", [])))
    fail("no such container")
if args[0] == "exec":
    sql = args[-1]
    out(box["version"] if "server_version_num" in sql else box["vector"])
if args[:2] == ["manifest", "inspect"]:
    name = args[2]
    if box["registry_says"]:
        fail(box["registry_says"])
    out("{{}}") if name in box["images"] else fail("manifest unknown")
fail("the stand-in does not know: " + " ".join(args))
"""

IMAGES = ["core", "discord", "web", "migrate", "backup"]


def good_box(tmp_path):
    held = lambda ip="", *aliases: {"ip": ip, "aliases": list(aliases)}  # noqa: E731
    return {
        "root": str(tmp_path),
        "networks": {
            "homelab": {
                "ipam": [["172.20.0.0/24", "172.20.0.128/25"]],
                "containers": {
                    "caddy": held("172.20.0.3/24"),
                    "cloudflared": held("172.20.0.9/24"),
                },
            },
            "db": {
                "ipam": [["172.21.0.0/24", ""]],
                "containers": {"shared-postgres-1": held("", "postgres")},
            },
            "yeti-memory": {
                "internal": True,
                "containers": {
                    "shared-postgres-1": held("", "postgres"),
                    "ai-litellm-1": held("", "litellm"),
                },
            },
        },
        "version": "170002",
        "vector": "1",
        "registry_says": "",
        "images": [f"ghcr.io/kaalaaadmi/yeti-{n}:abc123" for n in IMAGES],
    }


def good_env(tmp_path):
    vault, backups = tmp_path / "vault", tmp_path / "backups"
    for folder, mode in ((vault, 0o750), (vault / "YETI", 0o750), (backups, 0o700)):
        folder.mkdir(exist_ok=True)
        folder.chmod(mode)
        os.chown(folder, -1, os.getgid())
    note = vault / "YETI" / "A private title.md"
    note.write_text("x")
    note.chmod(0o640)
    os.chown(note, -1, os.getgid())
    names = re.findall(r"^([A-Z0-9_]+)=(.*)$", (DEPLOY / ".env.example").read_text(), re.M)
    compose = (DEPLOY / "compose.yaml").read_text()
    required = set(re.findall(r"\$\{([A-Z0-9_]+):\?", compose))
    env = {n: v or (SECRET if n in required else "") for n, v in names}
    env |= {
        "YETI_IMAGE_TAG": "abc123",
        "YETI_TRUSTED_PROXY": "172.20.0.3",
        "YETI_TUNNEL_ADDRESS": "172.20.0.9",
        "YETI_BOT_ADDRESS": "172.20.0.7",
        "YETI_BOX_CALLERS": "172.20.0.7,172.21.0.1",
        "LITELLM_BASE_URL": "http://litellm:4000",
        "DISCORD_GUILD_ID": "1",
        "YETI_OWNER_EMAIL": "owner@example.test",
        "YETI_VAULT_DIR": str(vault),
        "YETI_UID": str(os.getuid()),
        "YETI_GID": str(os.getgid()),
        "YETI_BACKUP_DIR": str(backups),
        "YETI_BACKUP_UID": str(os.getuid()),
        "YETI_BACKUP_GID": str(os.getgid()),
    }
    return env


class Box:
    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.box = good_box(tmp_path)
        self.env = good_env(tmp_path)

    def run(self, **over):
        bin_ = self.tmp / "bin"
        bin_.mkdir(exist_ok=True)
        (bin_ / "docker").write_text(FAKE_DOCKER)
        (bin_ / "docker").chmod(0o755)
        (self.tmp / "box.json").write_text(json.dumps(self.box))
        lines = [f"{k}={v}" for k, v in self.env.items() if v is not None]
        (self.tmp / "env").write_text("\n".join(lines) + "\n")
        (self.tmp / "env").chmod(int(over.pop("FAKE_ENV_MODE", "600"), 8))
        environ = {
            "PATH": f"{bin_}:{os.environ['PATH']}",
            "FAKE_BOX": str(self.tmp / "box.json"),
            "YETI_ENV_FILE": str(self.tmp / "env"),
            "PREFLIGHT_MIN_FREE_GB": "0",
        } | over
        got = subprocess.run(
            ["bash", str(DEPLOY / "preflight.sh")], env=environ, capture_output=True, text=True
        )
        assert got.stderr == "", got.stderr
        assert SECRET not in got.stdout and "A private title" not in got.stdout
        return got.returncode, got.stdout.splitlines()

    def calls(self):
        return [json.loads(x) for x in (self.tmp / "box.json.calls").read_text().splitlines()]


@pytest.fixture
def box(tmp_path):
    if not shutil.which("bash"):
        pytest.skip("needs bash")
    return Box(tmp_path)


def failed(box, **over) -> str:
    code, lines = box.run(**over)
    bad = [x for x in lines if x.startswith("FAIL")]
    assert code == 1 and len(bad) == 1, lines
    assert " — fix: " in bad[0]
    return bad[0]


def test_a_good_box_passes_and_is_only_read(box):
    code, lines = box.run()
    assert code == 0, lines
    assert lines and all(x.startswith("ok    ") for x in lines), lines
    reads = ("info", "network inspect", "inspect", "exec", "manifest inspect")
    for call in box.calls():
        assert " ".join(call).startswith(reads), call
        if call[0] == "exec":
            assert call[2] == "psql" and call[-1].startswith(("SHOW ", "SELECT ")), call


@pytest.mark.parametrize(
    "name, value, says",
    [
        ("BW_PASSWORD", "", "BW_PASSWORD"),
        ("HA_WEBHOOK_SECRET", None, "HA_WEBHOOK_SECRET"),  # optional, but its line is missing
        ("YETI_TUNNEL_ADDRESS", "172.20.0.3", "the same address"),
        ("YETI_BOT_ADDRESS", "172.99.0.7", "YETI_BOT_ADDRESS is not inside"),
        ("YETI_BOT_ADDRESS", "172.20.0.200", "YETI_BOT_ADDRESS is inside the range Docker"),
        ("YETI_BOT_ADDRESS", "nonsense", "YETI_BOT_ADDRESS is not an IPv4"),
        ("YETI_BOX_CALLERS", "172.21.0.1", "YETI_BOX_CALLERS"),
        ("YETI_BACKUP_UID", "4242", "backup folder"),
        ("YETI_UID", "4242", "vault"),
    ],
)
def test_a_fault_in_env_gets_its_own_line(box, name, value, says):
    box.env[name] = value
    if name == "YETI_BOT_ADDRESS" and says.startswith("YETI_BOT"):
        box.env["YETI_BOX_CALLERS"] = f"{value},172.21.0.1"
    code, lines = box.run()
    assert code == 1
    assert any(x.startswith("FAIL") and says in x for x in lines), lines


def test_an_address_another_container_holds_is_refused(box):
    box.box["networks"]["homelab"]["containers"]["sherpa"] = {"ip": "172.20.0.7/24"}
    assert "YETI_BOT_ADDRESS is held by sherpa" in failed(box)


def test_yetis_own_bot_may_hold_its_address_on_an_upgrade(box):
    box.box["networks"]["homelab"]["containers"]["yeti-yeti-discord-1"] = {"ip": "172.20.0.7/24"}
    assert box.run()[0] == 0


def test_caddy_must_be_where_env_says(box):
    del box.box["networks"]["homelab"]["containers"]["caddy"]
    assert "YETI_TRUSTED_PROXY" in failed(box)


def test_memorys_network_must_be_closed_and_joined(box):
    box.box["networks"]["yeti-memory"]["internal"] = False
    assert "--internal" in failed(box)
    box.box["networks"]["yeti-memory"]["internal"] = True
    del box.box["networks"]["yeti-memory"]["containers"]["ai-litellm-1"]
    assert "LITELLM_BASE_URL is not on yeti-memory" in failed(box)


@pytest.mark.parametrize("key, value, says", [("version", "180000", "17 or older"),
                                              ("vector", "", "pgvector")])  # fmt: skip
def test_postgres(box, key, value, says):
    box.box[key] = value
    assert says in failed(box)


def test_folders(box):
    (box.tmp / "backups").chmod(0o755)
    assert "backup folder" in failed(box)
    (box.tmp / "backups").chmod(0o700)
    (box.tmp / "vault" / "YETI" / "A private title.md").chmod(0o600)
    assert "chmod -R g+rX" in failed(box)


def test_a_missing_image_and_a_missing_login_say_different_things(box):
    box.box["images"].remove("ghcr.io/kaalaaadmi/yeti-web:abc123")
    assert "yeti-web:abc123" in failed(box)
    box.box["registry_says"] = "denied: denied"
    code, lines = box.run()
    assert code == 1 and any("docker login ghcr.io" in x for x in lines)


def test_a_full_disk_fails(box):
    assert "free" in failed(box, PREFLIGHT_MIN_FREE_GB="100000000")


def test_a_password_in_the_gateways_address_is_never_printed(box):
    box.env["LITELLM_BASE_URL"] = f"http://user:{SECRET}@litellm:4000/v1"
    assert box.run()[0] == 0
    box.box["networks"]["yeti-memory"]["containers"].pop("ai-litellm-1")
    assert "LITELLM_BASE_URL is not on" in failed(box)


@pytest.mark.parametrize(
    "url", [SECRET, f"http://{SECRET}/x@litellm:4000", f"http://user:{SECRET}/x@litellm:4000"]
)
def test_a_gateway_address_in_the_wrong_form_is_not_printed(box, url):
    box.env["LITELLM_BASE_URL"] = url
    assert "LITELLM_BASE_URL" in failed(box)


def test_a_symlinked_vault_is_still_looked_into(box):
    (box.tmp / "link").symlink_to(box.tmp / "vault")
    box.env["YETI_VAULT_DIR"] = str(box.tmp / "link")
    assert box.run()[0] == 0
    (box.tmp / "vault" / "YETI" / "A private title.md").chmod(0o600)
    assert "chmod -R g+rX" in failed(box)


@pytest.mark.parametrize(
    "variable, imposter",
    [("YETI_TRUSTED_PROXY", "caddy-exporter"), ("YETI_TUNNEL_ADDRESS", "cloudflare-ddns")],
)
def test_a_lookalike_at_a_trusted_address_is_refused(box, variable, imposter):
    net = box.box["networks"]["homelab"]["containers"]
    real = "caddy" if "PROXY" in variable else "cloudflared"
    net[imposter] = net.pop(real)
    assert f"{variable} is held by {imposter}" in failed(box)


def test_compose_names_count_as_the_container(box):
    net = box.box["networks"]["homelab"]["containers"]
    net["shared-caddy-1"] = net.pop("caddy")
    assert box.run()[0] == 0


def test_an_env_file_others_can_read_fails(box):
    assert ".env can be read by others" in failed(box, FAKE_ENV_MODE="644")


@pytest.mark.parametrize("name", ["YETI_UID", "YETI_GID", "YETI_BACKUP_UID", "YETI_BACKUP_GID"])
def test_root_is_never_a_user_of_the_stack(box, name):
    box.env[name] = "0"
    code, lines = box.run()
    assert code == 1 and any(f"{name} is 0" in x for x in lines), lines


def test_box_callers_never_hold_the_proxy_or_the_tunnel(box):
    box.env["YETI_BOX_CALLERS"] += ",172.20.0.3"
    assert "core refuses to start" in failed(box)


def test_postgres_must_be_on_db_too(box):
    box.box["networks"]["db"]["containers"] = {}
    assert "postgres is not on db" in failed(box)


def test_what_yeti_writes_in_must_be_its_own(box):
    box.env["YETI_UID"] = str(os.getuid())
    note_folder = box.tmp / "vault" / "YETI"
    shutil.rmtree(note_folder)
    note_folder.symlink_to("/")  # root's, on every machine
    assert "YETI/" in failed(box)


def test_a_dollar_compose_would_swallow_is_refused(box):
    box.env["BW_PASSWORD"] = f"{SECRET}$x"
    assert "BW_PASSWORD" in failed(box)
    box.env["BW_PASSWORD"] = f"'{SECRET}$x'"  # single quotes: compose leaves it alone
    assert box.run()[0] == 0


@pytest.mark.parametrize("value", [f"$x{SECRET}", f'"$x{SECRET}"', "$"])
def test_a_value_that_starts_with_a_dollar_is_refused_too(box, value):
    box.env["BW_PASSWORD"] = value
    code, lines = box.run()
    assert code == 1 and any("compose changes a $ in: BW_PASSWORD" in x for x in lines), lines


@pytest.mark.parametrize("name", ["DISCORD_GUILD_ID", "YETI_OWNER_EMAIL"])
def test_what_core_or_the_bot_stops_without_is_checked_though_compose_allows_it_empty(box, name):
    box.env[name] = ""
    assert name in failed(box)


@pytest.mark.parametrize("caller", ["172.21.0.0/24", "homeassistant"])
def test_a_box_caller_that_is_no_address_is_refused(box, caller):
    box.env["YETI_BOX_CALLERS"] += f",{caller}"
    assert "not an address" in failed(box)


@pytest.mark.parametrize("fault", ["missing", "a folder", "unreadable", "no"])
def test_the_apns_key_must_be_a_file_core_can_read(box, fault):
    """Docker would make a folder where a file is missing, and core would crash in a loop."""
    key = box.tmp / "A private title.p8"
    if fault == "a folder":
        key.mkdir()
    elif fault != "missing":
        key.write_text("x")
        key.chmod(0o000 if fault == "unreadable" else 0o400)
    box.env["YETI_APNS_KEY_FILE"] = str(key)
    if fault == "no":
        assert box.run()[0] == 0
    else:
        assert "YETI_APNS_KEY_FILE" in failed(box)
