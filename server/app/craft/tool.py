"""The editors' programs without a window (SPEC §F28): what a model's steps on a picture or a PDF
are done with.

Each job is a program of its own that's started, does its commands and ends. It works in a folder
made for it, on copies, and what it's told comes from Aether and never from a model. On a Mac it's
started without a network, and can write nowhere but in that folder (`sandbox-exec`)."""

from __future__ import annotations

import json
import logging
import os
import re
import signal
import subprocess
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from ..errors import AppError
from .apps import App, Craft, pinned

log = logging.getLogger(__name__)
SLOW = 120  # Seconds for one job: a large photo takes a few.
FENCE = Path("/usr/bin/sandbox-exec")
# No network, and nothing is written outside of its folder (`{folder}`, in quotes).
RULES = (
    "(version 1)(allow default)(deny network*)(deny file-write*)"
    '(allow file-write* (subpath "{folder}") (literal "/dev/null") (literal "/dev/dtracehelper"))'
)
PLAIN = {"PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"}
SAID = 2000  # Characters of its last words that are kept in the log.


class NotDone(AppError):
    """One of them couldn't do what it was told: what it says, and at which step of a list."""

    def __init__(self, name: str, said: str) -> None:
        super().__init__("not_done", reason(said) or f"{name} couldn't do that.", 422)
        where = re.search(r"\bstep (\d+) \(", said.splitlines()[-1] if said.strip() else "")
        self.step = int(where[1]) if where else 0


class Tools:
    """Starts them, one at a time each: a job takes all the processors there are."""

    def __init__(self, craft: Craft) -> None:
        self.craft = craft
        self.turns = {ident: threading.Lock() for ident in pinned()}

    def there(self, ident: str) -> bool:
        kept_in = sys.platform != "darwin" or FENCE.exists()
        return kept_in and self.craft.program(pinned()[ident]) is not None

    @contextmanager
    def job(self) -> Iterator[Path]:
        """A folder for one job."""
        with TemporaryDirectory(prefix="aether-craft-") as folder:
            # A Mac's folder for such things is a link, and the fence goes by where that leads.
            yield Path(folder).resolve()

    def run(self, ident: str, told: list[str], folder: Path, seconds: float = SLOW) -> str:
        """Runs one to its end. Gives back what it printed."""
        app = pinned()[ident]
        program = self.craft.program(app)
        if program is None:
            raise AppError("no_editor", f"{app.name} isn't on this Mac. Run make craft.", 503)
        with self.turns[ident]:
            return finished(app, [*fenced(folder), str(program), *told], folder, seconds)


def fenced(folder: Path) -> list[str]:
    if sys.platform != "darwin":
        return []
    if not FENCE.exists() or '"' in str(folder):
        raise AppError("no_editor", "This Mac can't keep the program to itself.", 503)
    return [str(FENCE), "-p", RULES.format(folder=folder)]


def finished(app: App, command: list[str], folder: Path, seconds: float) -> str:
    home = folder / "home"
    home.mkdir(exist_ok=True)
    with subprocess.Popen(
        command,
        cwd=folder,
        env={**PLAIN, "HOME": str(home), "TMPDIR": str(home)},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    ) as running:
        try:
            out, trouble = running.communicate(timeout=seconds)
        except subprocess.TimeoutExpired:
            os.killpg(running.pid, signal.SIGKILL)
            running.communicate()
            raise AppError("too_slow", f"{app.name} took too long with this.", 504) from None
    said = out.decode("utf-8", "replace")
    if running.returncode:
        last = trouble.decode("utf-8", "replace")[-SAID:]
        log.warning("%s ended with %s: %s", app.name, running.returncode, last)
        raise NotDone(app.name, last)
    return said


def reason(text: str) -> str:
    """Its own words for what went wrong: the last it said, without its name in front."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    last = re.sub(
        r"^(?:[\w-]+-cli: |error: |step \d+ \(\w+\): )+", "", lines[-1] if lines else "", flags=re.I
    )
    return last[:1].upper() + last[1:300]


def answers(said: str) -> list[dict[str, Any]]:
    """What it printed for each command, a line of JSON each."""
    found = []
    for line in said.splitlines():
        if line.startswith("{"):
            try:
                found.append(json.loads(line))
            except ValueError:
                continue
    return found
