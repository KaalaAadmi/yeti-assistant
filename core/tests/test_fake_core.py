"""The phone's end to end fake must not serve a route core does not have.

The 12b screens were once proved against `apps/mobile/e2e/fake_core.py` while routes it served did
not exist in core. This test makes that drift fail in core's own suite.
"""

import importlib.util
from pathlib import Path

import pytest

from tests.memory import boot

FAKE = Path(__file__).resolve().parents[2] / "apps" / "mobile" / "e2e" / "fake_core.py"
METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}


def served(app) -> set[tuple[str, str]]:
    """(method, path) for every OpenAPI operation, minus the fake's own /__reset."""
    return {
        (method.upper(), path)
        for path, ops in app.openapi()["paths"].items()
        if path != "/__reset"
        for method in ops
        if method.upper() in METHODS
    }


def test_the_fake_core_serves_only_routes_core_has(make_settings, monkeypatch):
    pytest.importorskip("uvicorn", reason="the fake imports uvicorn")
    spec = importlib.util.spec_from_file_location("fake_core", FAKE)
    fake = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fake)

    client, *_ = boot(make_settings, monkeypatch)
    core = served(client.app)
    assert ("GET", "/v1/me") in core  # core's routes were read, so an empty diff is a real one
    invented = sorted(served(fake.app) - core)
    assert invented == [], f"fake_core serves routes core does not have: {invented}"
