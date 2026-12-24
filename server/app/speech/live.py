"""The answer to someone who talks, on one connection (SPEC §F26): its words as they're
written, and the sound of its first sentence, made as soon as that's complete.

A phone's way to the Mac and back takes a tenth of a second or two, and each thing the page
asked for in turn (the message, its words, their sound) cost him one. On 23 December 2026 the
second answer of his first conversation was heard 1.8 seconds after his words were written
down, of which the Mac had worked for half a second. So the page listens here at the same time
as it sends the message, under a name it gave the answer itself, and the first sentence is said
without being asked for. The page cuts an answer into sentences for the captions anyway
(lib/talk/written.ts); it takes this sound when it comes to the same sentence, and asks for its
own otherwise. From the second sentence on there's time to ask.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import re
from collections.abc import AsyncGenerator
from contextlib import suppress
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..runs.manager import RunManager
    from .service import Speech

WAIT = 20.0  # Seconds for the message to arrive; a new chat is made before it.
# Seconds without a word after a full stop: the model is writing down what it wants to look up,
# which nobody sees. What it said before that is heard now, and not a second later.
STILL = 0.2
LONGEST = 400  # Characters. A sentence that long is none, or can't be said in one go.
MARK = re.compile(r"\s*\[\d{1,3}(?:\s*,\s*\d{1,3})*\]")
END = re.compile(r"""[.!?…]["'”’)]*(?=\s)""")
# What the page makes something else of than words, or the start of a list.
SIGNS = re.compile(r"[#*_|`~<>{}\\\[\]$【】•]|^(?:[-+]|\d{1,3}[.)])\s")
# Words that end with a full stop inside a sentence, as in lib/speech/passages.ts.
INSIDE = re.compile(
    r"(?:^|[\s(])(?:[A-Z]|Mr|Mrs|Ms|Dr|Prof|St|No|vs|e\.g|i\.e|approx|incl|Inc|Ltd|Co|Fig|Jan|"
    r"Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.$|^\d{1,3}\.$"
)
log = logging.getLogger(__name__)


def ends(written: str) -> bool:
    """Whether what's written so far closes with a sentence, and not in the middle of $3.50."""
    line = written.rpartition("\n")[2]
    return bool(re.search(r"""(?:[^\W\d]\.|\w[!?…])["'”’)]*$""", line)) and not INSIDE.search(line)


def opening(written: str, whole: bool) -> str | None:
    """An answer's first sentence, as the page will come to it: None while it isn't complete,
    and nothing when there's more to it than plain words."""
    line, new, _ = MARK.sub("", written).lstrip().partition("\n")
    found = line if new or whole else None
    for match in END.finditer(line):
        before, after = line[: match.end()], line[match.end() :].lstrip()
        if not after:
            break
        if match[0][0] == "." and (INSIDE.search(before) or after[0].islower()):
            continue
        found = before
        break
    if found is None:
        return "" if len(line) > LONGEST else None
    said = " ".join(found.split())
    return "" if SIGNS.search(said) or len(said) > LONGEST else said


async def marked(parts: AsyncGenerator[bytes]) -> AsyncGenerator[tuple[bytes, bool]]:
    """Each part of a sound, and whether it's known to be the last. The small voice makes a
    sentence in one go: that's heard without a reserve for what might come late."""
    part = await anext(parts, None)
    while part is not None:
        after = asyncio.ensure_future(anext(parts, None))
        try:
            await asyncio.sleep(0)
            yield part, after.done() and after.result() is None
            part = await after
        finally:
            after.cancel()


async def live(
    runs: RunManager, speech: Speech, identifier: str
) -> AsyncGenerator[tuple[str, dict[str, Any]]]:
    """What happens, in order: `text` as it's written, with what it `says` once the first
    sentence is complete; `sound` of that, 16 bits a sample; `said` when there's no more of it;
    `done` when all is written."""
    reader = await speech.reader()  # While there's nothing to read yet.
    run = await runs.coming(identifier, WAIT)
    told: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()
    working: set[asyncio.Task[None]] = set()

    def begin(work: Any) -> None:
        async def last() -> None:
            try:
                await work
            finally:
                working.discard(me)
                if not working:
                    told.put_nowait(None)

        me = asyncio.create_task(last())
        working.add(me)

    async def say(text: str) -> None:
        ok = True
        try:
            if parts := await speech.say(text, None, True, reader):
                try:
                    async for part, last in marked(parts):
                        pcm = base64.b64encode(part).decode()
                        told.put_nowait(("sound", {"pcm": pcm, "last": last}))
                finally:
                    await parts.aclose()
        except Exception as exc:  # The page asks by itself then, and hears what's wrong.
            log.warning("The first sentence wasn't said: %s", type(exc).__name__)
            ok = False
        told.put_nowait(("said", {"ok": ok}))

    async def read() -> None:
        content, looking = "", True
        still: asyncio.TimerHandle | None = None

        def says(whole: bool) -> dict[str, str]:
            nonlocal looking
            text = opening(content, whole) if looking else None
            if text is None:
                return {}
            looking = False
            if not text:
                return {}
            begin(say(text))
            return {"says": text}

        def write(text: str) -> None:
            nonlocal content
            content += text
            told.put_nowait(("text", {"text": text, **says(False)}))

        def rest(sure: bool) -> None:
            """What it wrote before it looks something up is a line of its own."""
            if content.strip() and not content.endswith("\n") and (sure or ends(content)):
                write("\n")

        try:
            async for _, event in run.tail():
                if still:
                    still.cancel()
                if event.type == "text.delta":
                    write(event.data["text"])
                    still = asyncio.get_running_loop().call_later(STILL, rest, False)
                elif event.type == "tool.started":
                    rest(True)
                elif event.type in ("message.done", "message.error"):
                    told.put_nowait(("done", {**says(True), "ok": event.type == "message.done"}))
                    return
            told.put_nowait(("done", {"ok": False}))
        finally:
            if still:
                still.cancel()

    begin(read())
    try:
        while (event := await told.get()) is not None:
            yield event
    finally:
        for task in [*working]:
            task.cancel()
        with suppress(asyncio.CancelledError):
            await asyncio.gather(*working, return_exceptions=True)
