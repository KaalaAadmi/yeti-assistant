"""The README's Home Assistant YAML: what a `rest_command` sends, its automation must supply."""

import re
from pathlib import Path

import yaml

from yeti.schemas import PhoneSignal

ROOT = Path(__file__).parents[2]
README = (ROOT / "README.md").read_text()


class Loader(yaml.SafeLoader):
    pass


Loader.add_constructor("!secret", lambda loader, node: node.value)


def test_each_automation_supplies_every_field_of_the_command_it_calls():
    blocks = [yaml.load(b, Loader) for b in re.findall(r"```yaml\n(.*?)```", README, re.S)]
    blocks = [b for b in blocks if "rest_command" in (b or {})]
    commands = {name: c for b in blocks for name, c in b["rest_command"].items()}
    assert set(commands) == {"yeti_zone_event", "yeti_phone_signal"}
    # the runbook has its own copy of the commands, used with these automations
    runbook = re.findall(r"payload: '(.*)'", (ROOT / "docs/RUNBOOK.md").read_text())
    assert set(runbook) == {c["payload"] for c in commands.values()}
    # and `person` can't vanish from all of them at once: core refuses a body without it
    phone = set(re.findall(r'"(\w+)":', commands["yeti_phone_signal"]["payload"]))
    needed = {name for name, f in PhoneSignal.model_fields.items() if f.is_required()}
    assert needed <= phone <= set(PhoneSignal.model_fields)
    called = set()
    for automation in (a for b in blocks for a in b["automation"]):
        for action in automation["action"]:
            name = action["action"].removeprefix("rest_command.")
            # not JSON until Home Assistant fills it in, so the keys are read by their quotes
            fields = dict(
                re.findall(r'"(\w+)":\s*"?(\{\{[^}]*\}\}|[^",}]*)', commands[name]["payload"])
            )
            assert set(fields) == set(action["data"]), name
            for field, value in fields.items():  # and none is fixed in the command itself
                assert value.strip() == f"{{{{ {field} }}}}", f"{name}: {field}"
            called.add(name)
    assert called == set(commands)
