"""Q44: the phone's approval key has one contract file, and every side agrees with it.

`apps/mobile/modules/device-key/contract.json` holds the key label, the signed message format and
the error names. Swift and Kotlin cannot read it at run time, so this test reads their sources.
The phones never build the message: they sign what core sends, so their sources must not hold it.
"""

import json
import re
from pathlib import Path
from uuid import uuid4

from yeti.device_keys import message_for

MODULE = Path(__file__).resolve().parents[2] / "apps/mobile/modules/device-key"
CONTRACT = json.loads((MODULE / "contract.json").read_text())
SWIFT = (MODULE / "ios/DeviceKeyModule.swift").read_text()
KOTLIN = (MODULE / "android/src/main/java/expo/modules/devicekey/DeviceKeyModule.kt").read_text()
TYPES = (MODULE / "src/DeviceKey.types.ts").read_text()
SESSION = (MODULE.parents[1] / "src/session.tsx").read_text()


def test_core_builds_the_message_in_the_contract_format():
    """Mutation: change `v1` in `message_for`. The contract no longer matches."""
    a, d, dev = uuid4(), "approve", uuid4()
    expected = CONTRACT["message_format"].format(
        approval_id=a, decision=d, device_id=dev, nonce="N"
    )
    assert message_for(a, d, dev, "N") == expected.encode()


def test_swift_and_kotlin_name_the_key_with_the_contract_prefix():
    """Mutation: rename the prefix in Swift or Kotlin. A key from one build is lost by the next."""
    prefix = CONTRACT["key_tag_prefix"]
    assert f'"{prefix}\\(label)"' in SWIFT
    assert f'"{prefix}$label"' in KOTLIN


def test_swift_and_kotlin_throw_exactly_the_contract_errors():
    """Mutation: rename an error in one file. The app's `failureCode` would stop recognising it."""
    swift = set(re.findall(r'override var code: String \{ "(\w+)" \}', SWIFT))
    kotlin = set(re.findall(r'CodedException\("(\w+)"', KOTLIN))
    # NeedsRealDevice is an iPhone Simulator case: there is no Android equivalent to throw
    assert swift == set(CONTRACT["errors"])
    assert kotlin == set(CONTRACT["errors"]) - {"NeedsRealDevice"}
    declared = set(re.findall(r'"(\w+)"', TYPES.split("DeviceKeyErrorCode =")[1].split(";")[0]))
    assert declared == set(CONTRACT["errors"])


def test_the_app_takes_its_key_label_from_the_contract_and_phones_never_build_the_message():
    """Mutation: hard-code the label again, or build the message on the phone."""
    assert "contract.key_label" in SESSION and '"approval"' not in SESSION
    head = CONTRACT["message_format"].split("\n")[0]
    for source in (SWIFT, KOTLIN):
        assert head not in source


def test_the_phones_notice_buttons_and_fixed_lines_are_the_ones_core_accepts():
    """The app's buttons come from `src/notice-actions.json`. Core only runs the actions in
    `ACTIONS`, and a push shows only `FIXED_LINES`.
    Mutation: rename a button id or a line in either."""
    from yeti.push import ACTIONS, APPROVAL_KINDS, FIXED_LINES

    spec = json.loads((MODULE.parents[1] / "src/notice-actions.json").read_text())
    for kind, buttons in spec["categories"].items():
        if kind == "approval":
            assert buttons == []  # approvals have no buttons
            continue
        assert {action for action, _ in buttons} <= ACTIONS[kind]
    for kind, line in spec["lines"].items():
        assert FIXED_LINES[kind] == line
    assert "approval" in spec["categories"] and APPROVAL_KINDS >= {"approval"}
