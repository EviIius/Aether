"""The programs Ollama runs its models in, and what to do about one that's stuck.

Ollama gives every loaded model a program of its own ("ollama runner …"), and lets go of a model
some time after its last answer. When one gets stuck in the middle of an answer, Ollama waits for
it for ever, and every model that needs its memory waits as well: on 23 December 2026 Gemma 4
never finished with a recording, and kept Qwen4 from answering for an hour and a half. Asked to
let go of it, Ollama says yes, and nothing happens. Once the program is ended everything goes on,
and Ollama starts it again when that model is next wanted.
"""

from __future__ import annotations

import asyncio
import os
import re
import signal
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta

LOOK = 12.0  # Seconds without a word before looking what's in the way, and between two looks.
LOOKS = 5  # So many before a model that's only late counts as stuck.
LATE = timedelta(minutes=2)  # Past the time a model was to go: it's still at something.
STUCK = timedelta(minutes=10)  # That far past it, there's no need to wait and see.

RUNNER = re.compile(r"(?:^|/)ollama\s(?:.*\s)?-{0,2}runner(?:\s|$)", re.I)


@dataclass
class Loaded:
    name: str
    until: datetime | None  # When Ollama was to let go of it. It says so in /api/ps.
    size: int = 0


def in_the_way(
    loaded: list[Loaded], wanted: str, since: datetime, looks: int, over: bool = False
) -> str | None:
    """The model that keeps another from answering, or that is stuck itself. `since` is when the
    other was asked, `looks` how often this has been looked at, and `over` whether nothing came
    in all the time there was."""
    moment = datetime.now().astimezone()
    late = [
        # The wanted one is allowed to work on what it was just asked.
        ((since if model.name == wanted else moment) - model.until, model.name)
        for model in loaded
        if model.until
    ]
    longest, name = max(late, default=(timedelta(), ""))
    if longest > STUCK or (longest > LATE and looks >= LOOKS):
        return name
    if not over or not loaded:
        return None
    if any(model.name == wanted for model in loaded):
        return wanted
    return max(loaded, key=lambda model: model.size).name


def said(name: str, wanted: str) -> str:
    """What's shown where there's no more room, and in notifications. The name comes first:
    the page takes it from there (web/src/lib/errors.ts)."""
    rest = "" if name == wanted else f", and {wanted} has to wait for it"
    return f"{name} is stuck in Ollama{rest}."


async def programs() -> dict[int, str]:
    """The programs of this user that run a model for Ollama, by number."""
    ask = ["ps", "-ww", "-U", str(os.getuid()), "-o", "pid=", "-o", "command="]
    child = await asyncio.create_subprocess_exec(
        *ask, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
    )
    out, _ = await child.communicate()
    found = {}
    for line in out.decode(errors="replace").splitlines():
        number, _, command = line.strip().partition(" ")
        if number.isdigit() and RUNNER.search(command):
            found[int(number)] = command.strip()
    return found


def named(command: str, traces: Iterable[str]) -> bool:
    """Whether a program was started for a model: with its name, or with the file it's in."""
    return any(
        re.search(rf"(?<![\w.:-]){re.escape(trace)}(?![\w.:-])", command)
        for name in traces
        for trace in {name, name.removesuffix(":latest")}
    )


def running(found: dict[int, str], model: list[str], others: list[list[str]]) -> list[int]:
    """Which of them run a model. When none says so, those that don't say they run another."""
    if own := [number for number, command in found.items() if named(command, model)]:
        return own
    return [
        number
        for number, command in found.items()
        if not any(named(command, other) for other in others)
    ]


async def end(model: list[str], others: list[list[str]]) -> bool:
    """Ends the program that runs a model, and says whether there was one. It's stuck, so it
    isn't asked first, and there's nothing in it that could be lost."""
    numbers = running(await programs(), model, others)
    for number in numbers:
        with suppress(ProcessLookupError, PermissionError):
            os.kill(number, signal.SIGKILL)
    return bool(numbers)
