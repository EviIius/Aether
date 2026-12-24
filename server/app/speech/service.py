"""Passages in, sound out; and in a conversation, sound in and words out.

A page sends the passages of an answer, a brief or notes, and gets an id for each. Its sound is
made when it's asked for and stays in memory for a while: nothing that was read aloud or said
is written to disk, and only a voice on this Mac gets to read it.

Two things read: Gradium's small Phonon in Ollama, at once and for next to nothing, and the
better Breeze in a program of its own (breeze.py), which also writes down what's said.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections import OrderedDict, deque
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

from ..changes import Changes
from ..db import settings
from ..db.connections import list_connections
from ..db.core import Store
from ..errors import AppError
from ..providers import room
from ..providers.ollama import Ollama
from ..providers.registry import Registry
from ..schemas import (
    ModelInfo,
    SpeechOffer,
    SpeechPassage,
    SpeechState,
    SpeechVoice,
    SpeechWish,
    TalkNumbers,
)
from . import own, talk
from .breeze import Breeze
from .clips import Clips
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
    """Who can read: the voices there are, the one he chose, and Ollama's model for its own."""

    voices: list[SpeechVoice]
    voice: SpeechVoice
    connection_id: str = ""
    model_id: str = ""


@dataclass(frozen=True)
class Line:
    reader: Reader
    voice: SpeechVoice
    text: str
    rest: int


class Speech:
    def __init__(self, store: Store, registry: Registry, home: Path) -> None:
        self.store = store
        self.registry = registry
        self.breeze = Breeze(home)
        self.clips = Clips()
        self.own = own.Own(store)
        self.waking: asyncio.Task[None] | None = None
        self.talks: deque[TalkNumbers] = deque(maxlen=20)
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
        tasks = [*self.making.values(), *filter(None, (self.download, self.waking))]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self.breeze.close()

    async def here(self) -> list[Ollama]:
        """The runtimes on this Mac."""
        return [
            await self.registry.adapter(connection.id)
            for connection in await list_connections(self.store)
            if connection.enabled and room.here(connection.base_url)
        ]

    async def small(self) -> ModelInfo | None:
        """The voice model in Ollama, when there is one."""
        local = {adapter.connection_id for adapter in await self.here()}
        able = [
            model
            for model in await self.registry.models(include_hidden=True)
            if model.speech and model.connection_id in local
        ]
        # Of several sizes the one Ollama calls by its bare name: it makes the fewest mistakes
        # with numbers and names, and anyone may use it for anything.
        order = [(m.model_id.split(":")[0] != NAME, "40m" in m.model_id) for m in able]
        return able[order.index(min(order))] if able else None

    async def reader(self) -> Reader | None:
        """Everyone who can read, and the one he chose."""
        model = await self.small()
        voices = [
            *self.breeze.voices(),
            *(await self.his() if self.breeze.speaks else []),
            *(phonon(model.voices or ["default"]) if model else []),
        ]
        if not voices:
            return None
        wanted = str((await settings.get(self.store))["speech.voice"])
        found = chosen(voices, wanted)
        if not model:
            return Reader(voices, found)
        return Reader(voices, found, model.connection_id, model.model_id)

    async def his(self) -> list[SpeechVoice]:
        """The voices he made."""
        kept = await self.own.kept()
        for one in kept:
            self.breeze.own[one["id"]] = own.recipe(one["sounds"], one["take"])
        return [own.voice(one["id"], one["name"], one["sounds"]) for one in kept]

    def pick(self, reader: Reader, wanted: str | None) -> SpeechVoice:
        """Who's asked for, which may be the one he's just making."""
        if not wanted:
            return reader.voice
        if draft := self.own.drafts.get(wanted.removeprefix("breeze/")):
            return own.voice(draft["id"], "", draft["sounds"])
        return chosen(reader.voices, wanted)

    async def try_out(self, wish: SpeechWish) -> SpeechVoice:
        """A voice as he describes it. It's made when it's first heard, and isn't kept yet."""
        if not self.breeze.speaks:
            raise AppError("speech_missing", "This takes the better voices: make voice.", 409)
        found = await self.own.draft(wish)
        made = self.own.drafts[wish.id]
        self.breeze.own[wish.id] = own.recipe(made["sounds"], made["take"])
        return found

    async def let_go(self, identifier: str) -> None:
        """One of his own goes, and so does what it was made of. Another reads then."""
        await self.own.remove(identifier)
        self.breeze.forget(identifier)
        if (await settings.get(self.store))["speech.voice"] == f"breeze/{identifier}":
            await settings.patch(self.store, {"speech.voice": ""})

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

    async def offer(self) -> SpeechOffer | None:
        return SpeechOffer(name=TITLE, megabytes=MEGABYTES) if await self.can_offer() else None

    async def state(self) -> SpeechState:
        if reader := await self.reader():
            return SpeechState(
                ready=True,
                voice=reader.voice.id,
                voices=reader.voices,
                hears=self.breeze.hears,
                makes=self.breeze.speaks,
                # Ollama's voices are offered beside the better ones too.
                offer=await self.offer() if not reader.model_id else None,
                downloading=self.progress,
                problem=self.problem,
            )
        return SpeechState(
            ready=False,
            hears=self.breeze.hears,
            offer=await self.offer(),
            downloading=self.progress,
            problem=self.problem,
        )

    async def ask(self, passages: list[SpeechPassage], wanted: str | None) -> list[str | None]:
        reader = await self.reader()
        if not reader:
            raise AppError("speech_missing", "Aether has no voice yet.", 409)
        voice = self.pick(reader, wanted)
        # One of his own may have been made anew since.
        made = str(self.breeze.own.get(voice.id.removeprefix("breeze/"), ""))
        said = sounds(str((await settings.get(self.store))["notes.terms"] or ""))
        found: list[str | None] = []
        for passage in passages:
            text = spoken(passage.text, said)
            if not re.search(r"\w", text):
                found.append(None)
                continue
            line = Line(reader, voice, text, passage.rest)
            key = "\n".join([reader.model_id, voice.id, made, str(passage.rest), text])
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
            pcm = b"".join([part async for part in self.voiced(line, soon=False)])
        sound = await asyncio.to_thread(finish, pcm, line.rest)
        self.made[identifier] = sound
        while len(self.made) > 1 and sum(len(one.data) for one in self.made.values()) > KEPT_BYTES:
            self.made.popitem(last=False)
        return sound

    async def voiced(self, line: Line, soon: bool) -> AsyncGenerator[bytes]:
        """A line's bare sound, as it's made."""
        engine, name = line.voice.id.split("/", 1)
        if engine == "breeze":
            async for part in self.breeze.say(name, line.text, soon):
                yield part
        else:
            adapter = await self.registry.adapter(line.reader.connection_id)
            yield await adapter.speak(line.reader.model_id, line.text, name)

    # ------------------------------------------------------------------ in a conversation

    async def wake(self, wanted: str | None, ears: bool = True) -> SpeechState:
        """Someone is about to talk: what that takes is loaded while they take a breath."""
        reader = await self.reader()
        if not reader:
            raise AppError("speech_missing", "Aether has no voice yet.", 409)
        voice = self.pick(reader, wanted)
        engine, name = voice.id.split("/", 1)

        async def quick() -> None:
            """The first thing the voice in Ollama says takes a second longer than the rest."""
            if engine != "breeze":
                line = Line(reader, voice, "Hello.", 0)
                async for _ in self.voiced(line, soon=False):
                    pass

        async def load() -> None:
            wanted = self.breeze.wake(name if engine == "breeze" else None, ears)
            for problem in await asyncio.gather(wanted, quick(), return_exceptions=True):
                if isinstance(problem, AppError):
                    log.warning("The voice couldn't be loaded: %s", problem.message)
                elif isinstance(problem, BaseException):
                    raise problem

        if not (self.waking and not self.waking.done()):
            self.waking = asyncio.create_task(load())
        return await self.state()

    async def say(
        self, text: str, wanted: str | None, soon: bool, reader: Reader | None = None
    ) -> AsyncGenerator[bytes] | None:
        """A sentence of an answer that's being written, as its sound is made; nothing when
        there's nothing to say in it. Who reads may have been found out before."""
        reader = reader or await self.reader()
        if not reader:
            raise AppError("speech_missing", "Aether has no voice yet.", 409)
        voice = self.pick(reader, wanted)
        said = sounds(str((await settings.get(self.store))["notes.terms"] or ""))
        words = spoken(text, said)
        if not re.search(r"\w", words):
            return None
        return self.voiced(Line(reader, voice, words, 0), soon)

    async def hear(self, sound: bytes, said: list[str]) -> str:
        """What was said, with the names that `said` and his own list hold."""
        if not self.breeze.hears:
            raise AppError("speech_deaf", "This Mac can't listen yet.", 409)
        raw = str((await settings.get(self.store))["notes.terms"] or "")
        return await self.breeze.hear(sound, talk.names(raw, said))

    # ------------------------------------------------------------------ getting a voice

    async def fetch(self) -> SpeechState:
        """He tapped *Get the voice*: Ollama downloads it."""
        if not (self.download and not self.download.done()) and not await self.small():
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
