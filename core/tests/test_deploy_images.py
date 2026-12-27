"""The images: pinned bases, a numbered user that isn't root, nothing left over that builds, and no
secrets. Read from the Dockerfiles themselves."""

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parents[2]
DEPLOY = ROOT / "deploy"
# image: (Dockerfile, the stage it is built from; None: the last one)
IMAGES = {
    "core": ("python.Dockerfile", "core"),
    "discord": ("python.Dockerfile", "discord"),
    "web": ("web.Dockerfile", None),
    "migrate": ("migrate.Dockerfile", None),
    "backup": ("python.Dockerfile", "backup"),
}
# the one thing installed in a final stage: pg_dump and pg_restore, from the base's own Debian
PG_CLIENT = (
    "apt-get update && apt-get install -y --no-install-recommends postgresql-client-17"
    " && rm -rf /var/lib/apt/lists/*"
)
BUILDS = r"\b(apt-get|apt|apk|pip3?\s+install|uv|npm|npx|yarn|pnpm|gcc|make|curl|wget)\b"


def stages(dockerfile: str) -> list[dict]:
    text = (DEPLOY / dockerfile).read_text().replace("\\\n", " ")
    found = []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        word, _, rest = line.strip().partition(" ")
        if word == "FROM":
            parts = [p for p in rest.split() if not p.startswith("--")]
            found.append({"base": parts[0], "name": parts[2] if len(parts) == 3 else None,
                          "lines": []})  # fmt: skip
        else:
            found[-1]["lines"].append((word, rest.strip()))
    return found


def chain(dockerfile: str, stage: str | None) -> list[dict]:
    """The final stage and the stages it is built on, base first."""
    named = {s["name"]: s for s in stages(dockerfile)}
    last = named[stage] if stage else stages(dockerfile)[-1]
    out = [last]
    while out[0]["base"] in named:
        out.insert(0, named[out[0]["base"]])
    return out


@pytest.mark.parametrize("dockerfile", sorted({f for f, _ in IMAGES.values()}))
def test_every_outside_image_is_pinned_by_digest(dockerfile):
    names = {s["name"] for s in stages(dockerfile)}
    for s in stages(dockerfile):
        sources = [s["base"]] + [
            m.group(1) for w, rest in s["lines"] if (m := re.match(r"--from=(\S+)", rest))
        ]
        for source in sources:
            assert source in names or re.search(r"@sha256:[0-9a-f]{64}$", source), source
        for word, rest in s["lines"]:
            if word == "ADD" and "://" in rest:
                assert re.match(r"--checksum=sha256:[0-9a-f]{64} ", rest), rest


@pytest.mark.parametrize("image", IMAGES)
def test_an_image_runs_as_a_numbered_user_that_is_not_root(image):
    users = [rest for s in chain(*IMAGES[image]) for word, rest in s["lines"] if word == "USER"]
    assert users and re.fullmatch(r"[1-9]\d*:[1-9]\d*", users[-1])


@pytest.mark.parametrize("image", IMAGES)
def test_the_final_stage_builds_nothing_and_holds_no_secret(image):
    for stage in chain(*IMAGES[image]):
        for word, rest in stage["lines"]:
            if word == "RUN" and not (image == "backup" and " ".join(rest.split()) == PG_CLIENT):
                assert not re.search(BUILDS, rest), rest
            if word in ("COPY", "ADD"):
                assert "--from=uv" not in rest
                assert rest.split()[-2] not in (".", "./"), rest  # only named things go in
    for stage in stages(IMAGES[image][0]):
        for word, rest in stage["lines"]:
            if word in ("ENV", "ARG"):
                assert not re.search(r"(?i)password|secret|token|key", rest), rest


def test_the_build_context_is_an_allow_list():
    lines = (ROOT / ".dockerignore").read_text().split()
    assert lines[0] == "*"
    for never in ("**/.env*", "**/*.p8", "**/node_modules", "**/client_secret_*"):
        assert never in lines
        assert lines.index(never) > max(i for i, x in enumerate(lines) if x.startswith("!"))


def test_ci_tests_the_python_the_images_run():
    """uv picks the newest Python the project allows, so both say which one."""
    dockerfile = (DEPLOY / "python.Dockerfile").read_text()
    images = set(re.findall(r"^FROM python:(\d+\.\d+)", dockerfile, re.M))
    assert len(images) == 1
    want = images.pop()
    for project in ("core", "discord"):
        assert (ROOT / project / ".python-version").read_text().strip() == want, project
        config = tomllib.loads((ROOT / project / "pyproject.toml").read_text())
        assert config["project"]["requires-python"] == f"=={want}.*", project
    assert f"{sys.version_info.major}.{sys.version_info.minor}" == want  # what runs these tests


def test_images_are_built_for_the_box():
    """The box is x86. `bw` is downloaded for it, so no other build would work."""
    assert "bw-oss-linux-2" in (DEPLOY / "python.Dockerfile").read_text()
    workflow = (ROOT / ".github/workflows/images.yml").read_text()
    assert "--platform linux/amd64" in workflow


def test_the_worker_brings_its_own_libpq():
    """The slim base has none, and Procrastinate's psycopg needs one (found by deploy/smoke.sh)."""
    assert '"psycopg[binary]' in (ROOT / "core/pyproject.toml").read_text()


def test_only_core_carries_the_vaults_client():
    """The bot reads no secret store: it must not have the tool to."""
    for image, (dockerfile, stage) in IMAGES.items():
        copies = [rest for s in chain(dockerfile, stage) for word, rest in s["lines"]
                  if word == "COPY" and "--from=bw" in rest]  # fmt: skip
        assert bool(copies) == (image == "core"), image


WORKFLOW = yaml.safe_load((ROOT / ".github/workflows/images.yml").read_text())
LOOP = "for name in " + " ".join(IMAGES) + "; do"


def test_ci_builds_scans_and_publishes_every_image():
    workflow = (ROOT / ".github/workflows/images.yml").read_text()
    for name in IMAGES:
        assert f"build {name} " in workflow
    assert workflow.count(LOOP) == 3  # scan, push aside, tag


def test_a_stack_of_pushes_builds_once_but_main_is_never_cancelled():
    assert WORKFLOW["concurrency"] == {
        # a group per run on main: `cancel-in-progress: false` still drops an older queued run
        "group": "images-${{ github.ref == 'refs/heads/main' && github.run_id || github.ref }}",
        "cancel-in-progress": "${{ github.ref != 'refs/heads/main' }}",
    }


def tracked(name: str) -> list[Path]:
    out = subprocess.run(["git", "ls-files", f"*{name}"], cwd=ROOT, capture_output=True, text=True)
    return [Path(line) for line in out.stdout.split()]


def commands(job: dict) -> set[tuple[str, str]]:
    """Every (folder, command) a job runs, with each matrix folder filled in."""
    dirs = job.get("strategy", {}).get("matrix", {}).get("dir", [""])
    return {
        (step.get("working-directory", "").replace("${{ matrix.dir }}", d), step["run"].strip())
        for step in job["steps"]
        if "run" in step
        for d in dirs
    }


def test_ci_runs_every_suite_before_any_image_is_published():
    """Found from the repo, so a new package or project can't be left out."""
    ran = set().union(*(commands(WORKFLOW["jobs"][n]) for n in WORKFLOW["jobs"]["images"]["needs"]))
    scripts = {
        p.parent.as_posix(): json.loads((ROOT / p).read_text()).get("scripts", {})
        for p in tracked("package.json")
    }
    suites = {d for d, s in scripts.items() if "test" in s}
    assert {"apps/web", "apps/mobile", "packages/api-client"} <= suites
    for folder in suites:
        assert (folder, "npm test") in ran, folder  # the script: the phone's sets its time zone
        assert (folder, "npm run typecheck") in ran, folder
    projects = {p.parent.as_posix() for p in tracked("pyproject.toml")}
    assert {"core", "discord"} <= projects
    for folder in projects:
        assert (folder, "uv run pytest -q") in ran, folder


def test_nothing_is_published_until_everything_has_passed():
    jobs = WORKFLOW["jobs"]
    assert list(jobs) == ["test", "apps", "images"]
    assert jobs["images"]["needs"] == [n for n in jobs if n != "images"]
    assert [n for n, j in jobs.items() if "write" in str(j.get("permissions"))] == ["images"]
    steps = jobs["images"]["steps"]
    runs = [step.get("run", "") for step in steps]
    *before, push = steps  # the last step of the last job
    assert push["if"] == "github.ref == 'refs/heads/main'"  # so only after every step before
    every = [s for n, j in jobs.items() if n != "images" for s in j["steps"]]
    assert not any("if" in s for s in every + before + list(jobs.values()))
    assert "continue-on-error" not in str(jobs) and "|| true" not in str(jobs)
    assert any("--exit-code 1" in r for r in runs[:-1])
    for marker in ("build core ", "deploy/smoke.sh", "--severity CRITICAL"):
        assert any(marker in r for r in runs[:-1]), marker
    for never in ("docker push", "docker login"):
        others = str([j for n, j in jobs.items() if n != "images"])
        assert never not in "".join(runs[:-1]) + others, never
    # all five are uploaded aside first, so the commit's tags are added only once all are there
    aside, tags = push["run"].split(LOOP)[1:]
    assert 'docker push "$REGISTRY/yeti-$name:staging-$GITHUB_SHA"' in aside
    assert 'docker push "$REGISTRY/yeti-$name:$GITHUB_SHA"' in tags
