"""A file the worker and the bot touch while they work, for their containers' healthchecks:
`python -m yeti.heartbeat` exits 1 once it is stale."""

import tempfile
import time
from pathlib import Path

PATH = Path(tempfile.gettempdir()) / "yeti-alive"
STALE = 90  # seconds


def beat(path: Path | None = None) -> None:
    (path or PATH).touch()


def alive(path: Path | None = None) -> bool:
    try:
        return time.time() - (path or PATH).stat().st_mtime < STALE
    except OSError:
        return False


if __name__ == "__main__":
    raise SystemExit(0 if alive() else 1)
