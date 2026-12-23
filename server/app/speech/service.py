"""Passages in, sound out.

A page sends the passages of an answer, a brief or notes, and gets an id for each. Its sound is
made when it's asked for, in a fraction of a second, and stays in memory for a while: nothing
that was read aloud is written to disk, and only a voice on this Mac gets to read it.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections import OrderedDict
from dataclasses import dataclass
from time import monotonic

from ..changes import Changes
from ..db import settings
from ..db.connections import list_connections
from ..db.core import Store
from ..errors import AppError
from ..providers import room
from ..providers.ollama import Ollama
from ..providers.registry import Registry
from ..schemas import SpeechOffer, SpeechPassage, SpeechState, SpeechVoice
from .sound import Sound, finish
from .voices import chosen, phonon
from .words import sounds, spoken

# The voice Aether offers: Gradium's Phonon for English (31 million weights, Apache 2.0), which
# reads an answer about forty times faster than it's heard.
NAME, TITLE, MEGABYTES = "phonon", "Phonon", 113
SINCE = (0, 40, 9)  # The first Ollama that speaks.
KEPT_LINES = 6_000
KEPT_BYTES = 48_000_000
log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Reader:
    """The model that reads, and the voices it has."""

    connection_id: str
    model_id: str
    voices: list[SpeechVoice]
    voice: SpeechVoice


@dataclass(frozen=True)
class Line:
    reader: Reader
    voice: SpeechVoice
    text: str
    rest: int


class Speech:
    def __init__(self, store: Store, registry: Registry) -> None:
        self.store = store
        self.registry = registry
        self.changes = Changes()
        self.asked: OrderedDict[str, Line] = OrderedDict()
        self.made: OrderedDict[str, Sound] = OrderedDict()
        self.making: dict[str, asyncio.Task[Sound]] = {}
        self.slots = asyncio.Semaphore(2)
        self.versions: dict[str, tuple[float, tuple[int, ...]]] = {}
        self.download: asyncio.Task[None] | None = None
        self.progress: float | None = None
        self.problem: str | None = None

    async def close(self) -> None:
        tasks = [*self.making.values(), *([self.download] if self.download else [])]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def here(self) -> list[Ollama]:
        """The runtimes on this Mac."""
        return [
            await self.registry.adapter(connection.id)
            for connection in await list_connections(self.store)
            if connection.enabled and room.here(connection.base_url)
        ]

    async def reader(self) -> Reader | None:
        """The model that reads, and the voice he chose."""
        local = {adapter.connection_id for adapter in await self.here()}
        able = [
            model
            for model in await self.registry.models(include_hidden=True)
            if model.speech and model.connection_id in local
        ]
        if not able:
            return None
        # Of several sizes the one Ollama calls by its bare name: it makes the fewest mistakes
        # with numbers and names, and anyone may use it for anything.
        model = min(able, key=lambda m: (m.model_id.split(":")[0] != NAME, "40m" in m.model_id))
        voices = phonon(model.voices or ["default"])
        wanted = str((await settings.get(self.store))["speech.voice"])
        return Reader(model.connection_id, model.model_id, voices, chosen(voices, wanted))

    async def can_offer(self) -> bool:
        """Whether an Ollama here is new enough to have a voice."""
        for adapter in await self.here():
            known = self.versions.get(adapter.connection_id)
            if not known or monotonic() - known[0] > 300:
                try:
                    known = (monotonic(), await adapter.version())
                except (AppError, ValueError):
                    continue
                self.versions[adapter.connection_id] = known
            if known[1] >= SINCE:
                return True
        return False

    async def state(self) -> SpeechState:
        if reader := await self.reader():
            return SpeechState(ready=True, voice=reader.voice.id, voices=reader.voices)
        return SpeechState(
            ready=False,
            offer=SpeechOffer(name=TITLE, megabytes=MEGABYTES) if await self.can_offer() else None,
            downloading=self.progress,
            problem=self.problem,
        )

    async def ask(self, passages: list[SpeechPassage], wanted: str | None) -> list[str | None]:
        reader = await self.reader()
        if not reader:
            raise AppError("speech_missing", "Aether has no voice yet.", 409)
        voice = chosen(reader.voices, wanted) if wanted else reader.voice
        said = sounds(str((await settings.get(self.store))["notes.terms"] or ""))
        found: list[str | None] = []
        for passage in passages:
            text = spoken(passage.text, said)
            if not re.search(r"\w", text):
                found.append(None)
                continue
            line = Line(reader, voice, text, passage.rest)
            key = "\n".join([reader.model_id, voice.id, str(passage.rest), text])
            identifier = hashlib.sha256(key.encode()).hexdigest()[:32]
            self.asked[identifier] = line
            self.asked.move_to_end(identifier)
            found.append(identifier)
        while len(self.asked) > KEPT_LINES:
            self.asked.popitem(last=False)
        return found

    async def sound(self, identifier: str) -> Sound:
        if known := self.made.get(identifier):
            self.made.move_to_end(identifier)
            return known
        line = self.asked.get(identifier)
        if line is None:
            raise AppError("not_found", "This passage isn't known any more.", 404)
        task = self.making.get(identifier)
        if task is None:
            task = asyncio.create_task(self.make(identifier, line))
            self.making[identifier] = task
            task.add_done_callback(lambda done: self.finished(identifier, done))
        # Whoever asked may leave; the sound is still wanted a moment later.
        return await asyncio.shield(task)

    def finished(self, identifier: str, task: asyncio.Task[Sound]) -> None:
        self.making.pop(identifier, None)
        if not task.cancelled() and task.exception():
            log.warning("A passage couldn't be read aloud: %s", type(task.exception()).__name__)

    async def make(self, identifier: str, line: Line) -> Sound:
        async with self.slots:
            adapter = await self.registry.adapter(line.reader.connection_id)
            name = line.voice.id.split("/", 1)[1]
            pcm = await adapter.speak(line.reader.model_id, line.text, name)
        sound = await asyncio.to_thread(finish, pcm, line.rest)
        self.made[identifier] = sound
        while len(self.made) > 1 and sum(len(one.data) for one in self.made.values()) > KEPT_BYTES:
            self.made.popitem(last=False)
        return sound

    async def fetch(self) -> SpeechState:
        """He tapped *Get the voice*: Ollama downloads it."""
        if not (self.download and not self.download.done()) and not await self.reader():
            if not await self.can_offer():
                raise AppError("speech_unavailable", "This Ollama has no voices.", 409)
            self.problem, self.progress = None, 0.0
            self.download = asyncio.create_task(self.pull())
        return await self.state()

    async def pull(self) -> None:
        layers: dict[str, tuple[int, int]] = {}
        try:
            adapter = next(
                one for one in await self.here() if self.versions[one.connection_id][1] >= SINCE
            )
            async for told in adapter.pull(NAME):
                if not told.get("digest"):
                    continue
                layers[told["digest"]] = (told.get("completed") or 0, told.get("total") or 0)
                whole = max(sum(total for _, total in layers.values()), MEGABYTES * 900_000)
                share = min(0.99, sum(done for done, _ in layers.values()) / whole)
                if share - (self.progress or 0) >= 0.01:
                    self.progress = share
                    self.changes.publish({})
            self.registry.updated = 0
            await self.registry.models(refresh=True)
        except AppError as exc:
            self.problem = exc.message
        except Exception as exc:
            log.warning("The voice couldn't be downloaded: %s", type(exc).__name__)
            self.problem = "The download stopped. Try again."
        finally:
            self.progress = None
            self.changes.publish({})
