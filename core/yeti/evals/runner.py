"""Run the cases one at a time and add up the score.

A case whose model role the gateway doesn't have is skipped, not failed, and is left out of the
total. A rate limit (429) is waited out and tried once more. One case never stops the run.
"""

import asyncio
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import httpx2

from yeti.chat import ModelSource
from yeti.evals.cases import Case
from yeti.evals.scoring import Judge, Observed, score
from yeti.evals.world import observe_chat, observe_prompt
from yeti.prompts import default_prompts

log = logging.getLogger(__name__)

DELAY_SECONDS = 2.0  # between cases, so a free tier's requests-a-minute limit holds
RATE_LIMIT_WAIT = 20.0
REPLY_KEPT = 600  # characters of each reply kept in the stored details

Observer = Callable[[Case, ModelSource], Awaitable[Observed]]
Sleep = Callable[[float], Awaitable[None]]


@dataclass
class CaseResult:
    id: str
    group: str
    status: str  # passed | failed | skipped
    failures: list[str] = field(default_factory=list)
    reply: str = ""

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "group": self.group,
            "status": self.status,
            "failures": self.failures,
            "reply": self.reply[:REPLY_KEPT],
        }


@dataclass
class Run:
    roles: dict[str, str]  # model role -> what the gateway points it at
    results: list[CaseResult]

    @property
    def groups(self) -> dict[str, dict[str, int]]:
        table: dict[str, dict[str, int]] = defaultdict(lambda: dict(passed=0, total=0, skipped=0))
        for r in self.results:
            row = table[r.group]
            if r.status == "skipped":
                row["skipped"] += 1
            else:
                row["total"] += 1
                row["passed"] += r.status == "passed"
        return dict(table)

    @property
    def passed(self) -> int:
        return sum(r.status == "passed" for r in self.results)

    @property
    def total(self) -> int:
        return sum(r.status != "skipped" for r in self.results)

    def details(self) -> dict:
        return {
            "groups": self.groups,
            "cases": [r.as_dict() for r in self.results],
            "prompts": {n: p.hash for n, p in default_prompts().files.items()},
        }


async def observe(case: Case, models: ModelSource) -> Observed:
    return await (observe_chat if case.chat else observe_prompt)(case, models)


async def run_case(
    case: Case,
    models: ModelSource,
    *,
    judge: Judge | None = None,
    observer: Observer = observe,
    sleep: Sleep = asyncio.sleep,
) -> CaseResult:
    seen = await observer(case, models)
    if seen.rate_limited:
        log.warning("%s: rate limited, waiting %ss", case.id, RATE_LIMIT_WAIT)
        await sleep(RATE_LIMIT_WAIT)
        seen = await observer(case, models)
    failures = score(case, seen, judge)
    return CaseResult(case.id, case.group, "failed" if failures else "passed", failures, seen.reply)


async def run_cases(
    cases: list[Case],
    models: ModelSource,
    roles: dict[str, str],
    *,
    delay: float = DELAY_SECONDS,
    judge: Judge | None = None,
    observer: Observer = observe,
    sleep: Sleep = asyncio.sleep,
    progress: Callable[[CaseResult], None] = lambda r: None,
) -> Run:
    results: list[CaseResult] = []
    ran_one = False
    for case in cases:
        if case.role not in roles:
            result = CaseResult(case.id, case.group, "skipped", ["skipped: role not mapped"])
        else:
            if ran_one:
                await sleep(delay)
            ran_one = True
            result = await run_case(case, models, judge=judge, observer=observer, sleep=sleep)
        progress(result)
        results.append(result)
    return Run(roles, results)


async def gateway_roles(base_url: str, api_key: str) -> dict[str, str]:
    """The roles the gateway serves, and (when it is LiteLLM) the model each one points at."""
    headers = {"Authorization": f"Bearer {api_key}"}
    root = base_url.rstrip("/")
    async with httpx2.AsyncClient(timeout=10) as client:
        listed = await client.get(f"{root}/v1/models", headers=headers)
        listed.raise_for_status()
        roles = {m["id"]: m["id"] for m in listed.json()["data"]}
        try:  # LiteLLM only; any other gateway keeps the role names
            info = await client.get(f"{root}/model/info", headers=headers)
            for m in info.json()["data"]:
                if m["model_name"] in roles:
                    roles[m["model_name"]] = m["litellm_params"]["model"]
        except (httpx2.HTTPError, ValueError, KeyError, TypeError):
            pass
    return roles


def table(run: Run) -> str:
    rows = [("prompt", "passed", "skipped")]
    rows += [
        (g, f"{v['passed']}/{v['total']}" if v["total"] else "-", str(v["skipped"] or ""))
        for g, v in sorted(run.groups.items())
    ]
    rows.append(
        (
            "all",
            f"{run.passed}/{run.total}",
            str(sum(r.status == "skipped" for r in run.results) or ""),
        )
    )
    width = max(len(r[0]) for r in rows)
    lines = [f"{a:<{width}}  {b:>7}  {c:>7}" for a, b, c in rows]
    lines.insert(1, "-" * len(lines[0]))
    lines.insert(-1, "-" * len(lines[0]))
    failed = [r for r in run.results if r.status == "failed"]
    if failed:
        lines += ["", "Failed:"]
        lines += [f"  {r.id}: {'; '.join(r.failures)}" for r in failed]
    return "\n".join(lines)
