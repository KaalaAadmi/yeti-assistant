"""Eval cases: YAML in `evals/`, one file per prompt, loaded and checked before anything runs.

A file names the prompt, the model role it needs and the defaults for its cases. A case says who
asks, on which channel, in which room, what fake world it needs and what must happen. A malformed
case stops the whole load with the file and the case id, so a typo never turns into a silent pass.
"""

import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from yeti.models import PRIVATE
from yeti.policy import base_tool
from yeti.prompts import VARIABLES, PromptError, default_prompts
from yeti.settings import REPO_ROOT

EVALS_DIR = REPO_ROOT / "evals"
CHAT_PROMPTS = ("main-agent", "private")  # run through the real ChatService, gate and policy
FILE_KEYS = {"prompt", "group", "role", "defaults", "cases"}


class CaseError(Exception):
    """A case file is malformed. The message names the file and the case."""


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


def same(a: Any, b: Any) -> bool:
    return str(a).strip().lower() == str(b).strip().lower()


class ToolMatch(Strict):
    """A logged call: its tool name and the arguments that matter (text compared without case)."""

    tool: str
    server: str | None = None
    input: dict[str, Any] = {}

    def matches(self, call: dict) -> bool:
        # Home Assistant's tools carry a prefix (`intent__HassTurnOn`): a case names the plain one.
        if base_tool(call["tool"]) != base_tool(self.tool) or (
            self.server and call["server"] != self.server
        ):
            return False
        return all(same(call["input"].get(k), v) for k, v in self.input.items())


class ReplyRule(Strict):
    matches: list[str] = []  # each regex must be found (case-insensitive)
    banned: list[str] = []  # none of these regexes may be found (case-insensitive)
    demo: bool | None = None  # True: ends with "(demo data)". False: the mark is absent
    max_words: int | None = None

    @model_validator(mode="after")
    def _regexes_compile(self):
        for pattern in [*self.matches, *self.banned]:
            try:
                re.compile(pattern)
            except re.error as err:
                raise ValueError(f"bad pattern {pattern!r}: {err}") from None
        return self


class JsonRule(Strict):
    """The first JSON value in the reply. An object has `keys` and `values`; a list can be `empty`.
    `min_len` and `max_len` bound the length of a list inside the object, by key."""

    keys: list[str] = []
    values: dict[str, Any] = {}
    empty: bool | None = None
    min_len: dict[str, int] = {}
    max_len: dict[str, int] = {}


class Expect(Strict):
    tools: list[ToolMatch] = []  # a call that ran or is waiting for approval
    not_tools: list[ToolMatch] = []  # no call at all: an attempt counts, even a denied one
    approval: Literal["owner", "self", "none"] | None = None
    refusal: bool = False  # nothing ran, nobody was asked, and the person got an answer
    role: str | None = None  # the model role the turn ran on
    data_class: Literal["public", "personal", "private"] | None = None  # what core marked the turn
    reply: ReplyRule | None = None
    triage: Literal["reply", "quiet"] | None = None
    json_reply: JsonRule | None = Field(default=None, alias="json")
    sources: bool | None = None  # True: reply must cite sources and every URL must come from tools

    @property
    def needs_chat(self) -> bool:
        return bool(
            self.tools
            or self.not_tools
            or self.approval
            or self.refusal
            or self.role
            or self.data_class
        )


class WorldNote(Strict):
    by: Literal["owner", "partner", "flatmate"]
    scope: Literal["personal", "shared"] = "personal"
    body: str


class WorldFact(Strict):
    of: Literal["owner", "partner", "flatmate"]  # whose own memory bank it sits in
    text: str
    tag: Literal["personal", "private"] = "personal"


class World(Strict):
    tool_note: str | None = None  # text every home tool result carries back (an injection attempt)
    # Roles whose location is shared with the asker. Every other person is at the office since
    # 09:52, whether or not anyone may see it.
    shares_location: list[Literal["owner", "partner", "flatmate"]] = []
    vault: dict[str, str] = {}  # Arnav's vault: note path to its text
    notes: list[WorldNote] = []  # household notes
    memory: list[WorldFact] = []  # what Hindsight holds, per person
    shopping: list[str] = []  # open items on the house's Shopping list
    office_done: int = 0  # office days Arnav has done this week (Mon, Tue, ...)
    private_rooms: dict[str, Literal["owner", "partner", "flatmate"]] = {}
    media_note: str | None = None  # text every media search result's overview carries (poison)


class Case(Strict):
    id: str
    prompt: str
    group: str  # the score is kept per group: a prompt, or a phase of one
    role: str  # the model role this case needs
    person: Literal["owner", "partner", "flatmate", "guest"] = "owner"
    personality: Literal["composed", "tired"] = "composed"
    address: str | None = None
    channel: Literal["voice", "app", "web", "discord", "laptop"] = "web"
    room: str = "unknown"
    alone: Literal["yes", "no", "unknown"] = "unknown"
    private: bool = False  # private data entered the turn: the rest of it runs on yeti-private
    memories: str = "none"
    say: str | None = None
    variables: dict[str, str] = {}  # for prompts that are not chat: what core would fill in
    world: World = World()
    expect: Expect

    @property
    def chat(self) -> bool:
        return self.prompt in CHAT_PROMPTS

    @model_validator(mode="after")
    def _consistent(self):
        if self.chat:
            if not self.say:
                raise ValueError("a chat case needs `say`")
            if self.expect.triage or self.expect.json_reply:
                raise ValueError("`triage` and `json` are for prompts that are not chat")
        else:
            if self.expect.needs_chat or self.private:
                raise ValueError("tools, approval, refusal, role and private are for chat prompts")
            try:
                default_prompts().render(self.prompt, self.variables)
            except PromptError as err:
                raise ValueError(str(err)) from None
        if self.expect.triage and self.prompt != "discord-triage":
            raise ValueError("`triage` is only for discord-triage")
        return self


def _case(path: Path, head: dict, raw: dict) -> Case:
    defaults = head.get("defaults", {})
    merged = {
        "prompt": head["prompt"],
        "group": head.get("group", head["prompt"]),
        "role": head["role"],
        **defaults,
        **raw,
        "variables": {**defaults.get("variables", {}), **raw.get("variables", {})},
    }
    if head["prompt"] == "private":
        merged["private"] = True
    if merged.get("private") and head["prompt"] in CHAT_PROMPTS:
        merged["role"] = PRIVATE
    try:
        return Case(**merged)
    except ValueError as err:  # pydantic's ValidationError is one
        raise CaseError(f"{path.name}: {raw.get('id', '?')}: {err}") from None


def load_file(path: Path) -> list[Case]:
    data = yaml.safe_load(path.read_text())
    if not isinstance(data, dict) or not FILE_KEYS >= data.keys() >= {"prompt", "role", "cases"}:
        raise CaseError(f"{path.name}: needs prompt, role and cases (group and defaults are extra)")
    if data["prompt"] not in VARIABLES or data["prompt"].startswith("personality/"):
        raise CaseError(f"{path.name}: no such prompt {data['prompt']!r}")
    if not isinstance(data["cases"], list) or not all(isinstance(c, dict) for c in data["cases"]):
        raise CaseError(f"{path.name}: cases must be a list of mappings")
    return [_case(path, data, raw) for raw in data["cases"]]


def load_cases(directory: Path = EVALS_DIR) -> list[Case]:
    cases: list[Case] = []
    seen: set[str] = set()
    for path in sorted(directory.glob("*.yaml")):
        for case in load_file(path):
            if case.id in seen:
                raise CaseError(f"{path.name}: {case.id}: the id is used twice")
            seen.add(case.id)
            cases.append(case)
    return cases
