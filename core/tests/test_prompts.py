"""The prompt loader: assembly order, the caching boundary, start-up checks, `person.allowed`."""

import shutil

import pytest

from tests.test_chat import OWNER, Models, chat_service, only_turn, registry, run  # noqa: F401
from yeti import policy
from yeti.connectors.home_assistant import HomeAssistant
from yeti.prompts import (
    CACHED_FIRST,
    PROMPTS_DIR,
    VARIABLES,
    PromptError,
    Prompts,
    allowed,
    default_prompts,
    fill,
    first_json,
)

VALUES = {
    "person.name": "Arnav",
    "person.role": "owner",
    "person.allowed": "- the home",
    "channel": "web",
    "room": "unknown",
    "alone": "unknown",
    "mode": "normal",
    "now": "Friday 20 November 2026, 18:42 (Europe/Dublin)",
    "data_class": "public",
    "memories": "none",
    "skills": "none",
}


def chat(prompts=None, personality="composed", private=False, **values):
    return (prompts or default_prompts()).chat(
        personality=personality, private=private, address="sir", values={**VALUES, **values}
    )


def copy_prompts(tmp_path):
    shutil.copytree(PROMPTS_DIR, tmp_path / "prompts")
    return tmp_path / "prompts"


def test_the_prompts_in_the_repo_pass_every_start_up_check():
    assert set(default_prompts().files) == set(VARIABLES)


def test_assembly_is_personality_then_rules_then_context_and_the_rules_are_the_cached_part():
    p = default_prompts()
    got = chat()
    assert got.text.startswith(got.cached)
    assert got.cached.index("butler") < got.cached.index("main agent of YETI")
    assert got.text.index("main agent of YETI") < got.text.index("## Context")
    assert got.text.endswith(got.text.split("## Context\n", 1)[1])
    assert "Person: Arnav (owner), on web" in got.text.split("## Context")[1]
    assert "{{" not in got.text and "Model notes" not in got.text
    assert "sir" in got.cached
    assert got.versions == {
        "personality/composed": p.files["personality/composed"].hash,
        "main-agent": p.files["main-agent"].hash,
    }


def test_the_cached_part_does_not_change_when_the_context_does():
    a = chat(now="Monday 1 June 2026, 09:00 (Europe/Dublin)", room="kitchen")
    b = chat(now="Tuesday 2 June 2026, 10:00 (Europe/Dublin)", memories="Priya likes tea")
    assert a.cached == b.cached and a.text != b.text


def test_the_cached_prompts_hold_no_variable_before_the_context():
    for name in CACHED_FIRST:
        assert "{{" not in default_prompts().files[name].rules


def test_a_private_turn_adds_the_private_rules_after_the_main_ones():
    got = chat(private=True)
    assert got.cached.index("main agent of YETI") < got.cached.index("most sensitive information")
    assert set(got.versions) == {"personality/composed", "main-agent", "private"}


def test_the_personality_switch_changes_the_prompt_and_the_hash():
    composed, tired = chat(personality="composed"), chat(personality="tired")
    assert "Extremely Tired" in tired.text and "Extremely Tired" not in composed.text
    assert composed.versions["personality/composed"] != tired.versions["personality/tired"]
    assert composed.text.split("## Context")[1] == tired.text.split("## Context")[1]


@pytest.mark.parametrize("missing", sorted(VALUES))
def test_a_missing_or_blank_variable_is_an_error_not_an_empty_string(missing):
    values = dict(VALUES)
    del values[missing]
    with pytest.raises(PromptError, match=missing):
        default_prompts().chat(personality="composed", private=False, address="sir", values=values)
    with pytest.raises(PromptError, match=missing):
        default_prompts().chat(
            personality="composed",
            private=False,
            address="sir",
            values={**VALUES, missing: "  "},
        )


def test_a_value_that_looks_like_a_variable_is_left_alone():
    assert fill("hi {{a}}", {"a": "{{b}}"}, "x") == "hi {{b}}"


def test_a_missing_prompt_file_stops_start_up(tmp_path):
    directory = copy_prompts(tmp_path)
    (directory / "coder.md").unlink()
    with pytest.raises(PromptError, match="coder.md"):
        Prompts(directory)


def test_a_variable_core_cannot_fill_stops_start_up(tmp_path):
    directory = copy_prompts(tmp_path)
    path = directory / "writer.md"
    path.write_text("{{nobody_fills_this}}\n" + path.read_text())
    with pytest.raises(PromptError, match="nobody_fills_this"):
        Prompts(directory)


def test_a_variable_before_the_context_of_a_cached_prompt_stops_start_up(tmp_path):
    directory = copy_prompts(tmp_path)
    path = directory / "main-agent.md"
    path.write_text(path.read_text().replace("## What you can use", "## What {{now}}"))
    with pytest.raises(PromptError, match="not cacheable"):
        Prompts(directory)


def test_a_bad_prompt_directory_stops_core_before_it_serves(make_settings, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from yeti.main import StartupFailed, create_app

    def broken():
        raise PromptError("missing prompt file: prompts/main-agent.md")

    monkeypatch.setattr("yeti.main.default_prompts", broken)
    stopped = pytest.raises(StartupFailed, match="missing prompt file")
    with stopped, TestClient(create_app(make_settings())):
        pass


# --- {{person.allowed}} ------------------------------------------------------------------


@pytest.mark.parametrize("role", ["owner", "partner", "flatmate", "guest"])
def test_allowed_lists_exactly_the_groups_the_policy_lets_the_role_use(role):
    offered = ["home-assistant", "email"]
    text = allowed(role, offered)
    for server, word in (("home-assistant", "The home"), ("email", "Email")):
        assert (word in text) == policy.may_use(role, server)
    assert (text == "nothing") == (not any(policy.may_use(role, s) for s in offered))


def test_a_group_that_is_not_on_offer_is_not_listed():
    assert allowed("owner", []) == "nothing"
    assert "Email" not in allowed("owner", ["home-assistant"])


def test_the_home_line_says_what_is_never_done():
    line = allowed("owner", ["home-assistant"])
    assert "Unlocking, opening and disarming are never done" in line


# --- JSON in a reply ---------------------------------------------------------------------


def test_first_json_finds_an_object_inside_a_fence_or_a_sentence():
    assert first_json('Sure.\n```json\n{"reply": true}\n```') == {"reply": True}
    assert first_json("no json here") is None
    assert first_json('{"a": [1, 2]} trailing') == {"a": [1, 2]}


# --- through the chat service -------------------------------------------------------------


async def test_a_turn_stores_the_prompt_hashes_and_the_model_sees_the_context(registry):  # noqa: F811
    seen = []

    async def stream(messages, info):
        seen.append(info.instructions)
        yield "ok"

    service = chat_service(Models(stream))
    await run(service, registry, "hello", home=HomeAssistant.make_fake())
    p = default_prompts()
    assert only_turn(service)["prompt_versions"] == {
        "personality/composed": p.files["personality/composed"].hash,
        "main-agent": p.files["main-agent"].hash,
    }
    assert "Person: Arnav (owner), on web" in seen[0] and "(Europe/Dublin)" in seen[0]
    assert "- The home:" in seen[0] and "Email:" not in seen[0]


async def test_the_model_sees_the_demo_mark_on_a_fake_tool_result(registry):  # noqa: F811
    from tests.test_chat import calls_tool

    seen = []
    inner = calls_tool(
        "home_assistant",
        {"tool": "HassTurnOn", "arguments": {"name": "living room lights"}},
        "done (demo data)",
    )

    async def stream(messages, info):
        seen.append(str(messages))
        async for chunk in inner(messages, info):
            yield chunk

    service = chat_service(Models(stream))
    await run(service, registry, "lights on", home=HomeAssistant.make_fake())
    assert "(demo data)" in seen[-1]


async def test_the_asker_s_style_and_address_reach_the_prompt(registry):  # noqa: F811
    from dataclasses import replace

    seen = []

    async def stream(messages, info):
        seen.append(info.instructions)
        yield "ok"

    service = chat_service(Models(stream))
    user = replace(OWNER, personality="tired", address="Mr Bhattacharya")
    service.access.users.users[user.id] = user
    await run(service, registry, "hi", user=user)
    assert "Extremely Tired" in seen[0] and "Mr Bhattacharya" in seen[0]
