"""docs/HOME-TESTS.md is followed by hand, once: a step number names one step, and every step has
one line in the results log."""

import re
from collections import Counter
from pathlib import Path

import pytest
import yaml

DOC = Path(__file__).parents[2] / "docs" / "HOME-TESTS.md"
TEXT = DOC.read_text()
STEPS, _, LOG = TEXT.partition("## Results log")


def numbers(pattern: str, text: str) -> list[str]:
    return re.findall(pattern, text, re.M)


def twice(found: list[str]) -> list[str]:
    return [n for n, count in Counter(found).items() if count > 1]


def test_no_step_number_is_used_twice():
    steps = numbers(r"^- \[[ x]\] \*\*(\d+\.\d+) ", STEPS)
    assert steps and twice(steps) == []


def test_every_step_is_in_the_results_log_once():
    steps = numbers(r"^- \[[ x]\] \*\*(\d+\.\d+) ", STEPS)
    logged = numbers(r"^\| (\d+\.\d+) ", LOG)
    assert twice(logged) == []
    assert logged == steps  # the same steps, in the order they are run


ROOT = DOC.parents[1]
# Arnav follows these on the box: nothing that only the development setup has
BOX_DOCS = [p for p in (DOC, ROOT / "docs" / "RUNBOOK.md") if p.exists()]
DEV_ONLY = ["uv run", "localhost", "YETI_DEV_LOGIN", "/v1/dev/", "dev_seed", "npm run dev"]


@pytest.mark.parametrize("doc", BOX_DOCS, ids=lambda p: p.name)
def test_no_step_needs_the_development_setup(doc):
    found = [
        f"line {n}: {word}"
        for n, line in enumerate(doc.read_text().splitlines(), 1)
        for word in DEV_ONLY
        if word in line
    ]
    assert not found


@pytest.mark.parametrize("doc", BOX_DOCS, ids=lambda p: p.name)
def test_every_module_service_and_script_named_is_real(doc):
    text = doc.read_text()
    compose = yaml.safe_load((ROOT / "deploy" / "compose.yaml").read_text())
    services = set(compose["services"])
    for module in re.findall(r"python -m (yeti[\w.]*)", text):
        path = ROOT / "core" / Path(*module.split("."))
        assert path.with_suffix(".py").exists() or (path / "__main__.py").exists(), module
    verbs = r"docker compose (?:exec|logs|restart|stop|start|run)((?: [^\s`]+)*)"
    for rest in re.findall(verbs, text):
        words = [w for w in rest.split() if not w.startswith(("-", "<")) and not w.isdigit()]
        assert not words or words[0] in services, f"{words[0]} is no compose service"
    for name in re.findall(r"\byeti-[a-z]+\b(?= (?:healthy|exited))", text):
        assert name in services, name
    for path in re.findall(r"`((?:deploy|docs)/[^`<>*]+?\.[a-z]+)`", text):
        assert (ROOT / path).exists(), path
    for script in re.findall(r"(?<![\w/])\./([\w-]+\.sh)", text):
        assert (ROOT / "deploy" / script).exists(), script


def test_the_evals_the_home_run_calls_are_in_the_image():
    docker = (ROOT / "deploy" / "python.Dockerfile").read_text()
    core = docker.split("AS runtime", 1)[1].split("AS backup", 1)[0]
    assert "COPY evals /app/evals" in core
    assert "!evals" in (ROOT / ".dockerignore").read_text().splitlines()


def test_the_runbook_names_every_refusal_core_can_start_with():
    runbook = (ROOT / "docs" / "RUNBOOK.md").read_text()
    for name in ("settings.py", "startup.py", "db.py"):
        source = (ROOT / "core" / "yeti" / name).read_text()
        said = re.findall(r'(?:BadSetting|Error)\(\s*f?"([^"{]{12,})', source)
        for message in said:
            # the compose file passes neither, so the box can never see them
            if not message.startswith(("HINDSIGHT_LLM_ROLE", "YETI_DEV_LOGIN")):
                assert message.strip(" (") in runbook, message
