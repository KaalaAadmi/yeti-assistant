"""docs/HOME-TESTS.md is followed by hand, once: a step number names one step, and every step has
one line in the results log."""

import re
from collections import Counter
from pathlib import Path

TEXT = (Path(__file__).parents[2] / "docs/HOME-TESTS.md").read_text()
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
