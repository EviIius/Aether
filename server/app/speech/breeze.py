"""The better voice, and the ears: a program of its own beside the server (server/voice), which
runs only while someone listens or talks.

Breeze TTS 2 speaks and Qwen3-ASR listens, both on this Mac's graphics chip. They take 11 GB
together, so the program is started when it's wanted and let go half an hour after the last word.
Nothing it says or hears is written to disk, and it opens no port.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import AsyncGenerator
from contextlib import suppress
from dataclasses import dataclass, field
from itertools import count
from pathlib import Path
from typing import Any

from ..errors import AppError
from ..schemas import SpeechVoice

PROGRAM = Path(__file__).resolve().parents[2] / "voice"
MODELS = ("Breeze-TTS-2-mlx", "Qwen3-ASR-1.7B-8bit")
IDLE = 1800.0  # Seconds without a word before the program is let go.
START = 90.0  # What loading the models may take.
log = logging.getLogger(__name__)


def end(child: asyncio.subprocess.Process) -> None:
    with suppress(ProcessLookupError):  # It may have ended by itself a moment ago.
        child.kill()


async def gone(child: asyncio.subprocess.Process) -> None:
    """Gives a program that's finishing a moment to do so."""
    try:
        await asyncio.wait_for(child.wait(), 3)
    except TimeoutError:
        end(child)
        await child.wait()


@dataclass
class Asked:
    told: asyncio.Queue[tuple[dict[str, Any], bytes]] = field(default_factory=asyncio.Queue)


class Breeze:
    def __init__(self, home: Path, idle: float = IDLE) -> None:
        self.home, self.idle = home, idle
        # Tests have voices of their own, and a stand-in for the engine.
        self.recipes, self.engine = PROGRAM / "voices.json", PROGRAM
        self.own: dict[str, dict[str, Any]] = {}  # What his own voices are made from.
        self.child: asyncio.subprocess.Process | None = None
        self.reader: asyncio.Task[None] | None = None
        self.starting = asyncio.Lock()
        self.writing = asyncio.Lock()
        self.waiting: dict[int, Asked] = {}
        self.numbers = count(1)
        self.leaving: asyncio.TimerHandle | None = None
        self.awake: set[str] = set()  # What's loaded: "voice", "ears".
        self.making: asyncio.Task[None] | None = None
        self.complete: asyncio.subprocess.Process | None = None  # Has been asked to make all.

    # ------------------------------------------------------------------ what there is

    @property
    def python(self) -> Path:
        return self.home / "venv/bin/python"

    def has(self, model: str) -> bool:
        folder = self.home / model
        return (
            os.access(self.python, os.X_OK)
            and (folder / "config.json").is_file()
            and any(folder.glob("*.safetensors"))
        )

    @property
    def speaks(self) -> bool:
        return self.has(MODELS[0])

    @property
    def hears(self) -> bool:
        return self.has(MODELS[1])

    def voices(self) -> list[SpeechVoice]:
        if not self.speaks:
            return []
        told = json.loads(self.recipes.read_text())
        return [
            SpeechVoice(
                id=f"breeze/{one['id']}",
                name=one["name"],
                about=one["about"],
                group=one.get("group", "best"),
            )
            for one in told
        ]

    # ------------------------------------------------------------------ the program

    async def start(self) -> asyncio.subprocess.Process:
        async with self.starting:
            if self.child and self.child.returncode is None:
                return self.child
            self.awake.clear()
            self.child = await asyncio.create_subprocess_exec(
                str(self.python),
                "-I",
                str(PROGRAM / "worker.py"),
                str(self.home),
                *("--voices", str(self.recipes), "--engine", str(self.engine)),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                limit=1 << 20,
                start_new_session=True,
            )
            self.reader = asyncio.create_task(self.read(self.child))
            return self.child

    async def read(self, child: asyncio.subprocess.Process) -> None:
        """Hands every answer to whoever waits for it, until the program ends."""
        assert child.stdout is not None
        try:
            while line := await child.stdout.readline():
                told = json.loads(line)
                sound = await child.stdout.readexactly(told["bytes"]) if "bytes" in told else b""
                if asked := self.waiting.get(told["id"]):
                    asked.told.put_nowait((told, sound))
        except (ValueError, asyncio.IncompleteReadError):
            log.warning("The voice program's answer couldn't be read")
            end(child)
        finally:
            # Whoever asks from here on gets a new one, not this one while it's still ending.
            if self.child is child:
                self.child = None
                self.awake.clear()
            for asked in self.waiting.values():
                asked.told.put_nowait(({"error": "The voice stopped."}, b""))
            await gone(child)

    async def close(self) -> None:
        if self.leaving:
            self.leaving.cancel()
        child, reader = self.child, self.reader
        if child and child.stdin and child.returncode is None:
            child.stdin.close()  # It ends when its input does.
            await gone(child)
        others = [task for task in (reader, self.making) if task]
        await asyncio.gather(*others, return_exceptions=True)

    def rest(self) -> None:
        """Lets the program go when it hasn't been wanted for a while."""
        if self.leaving:
            self.leaving.cancel()
        loop = asyncio.get_running_loop()
        self.leaving = loop.call_later(
            self.idle, lambda: self.rest() if self.waiting else loop.create_task(self.close())
        )

    async def ask(
        self, wanted: dict[str, Any], sound: bytes = b"", patience: float = START
    ) -> AsyncGenerator[tuple[dict[str, Any], bytes]]:
        """One request and everything that comes back. Leaving it early stops it."""
        child = await self.start()
        assert child.stdin is not None
        number, asked, over = next(self.numbers), Asked(), False
        self.waiting[number] = asked
        try:
            await self.write(child, {"id": number, **wanted}, sound)
            while True:
                told, part = await asyncio.wait_for(asked.told.get(), patience)
                if "error" in told:
                    over = True
                    log.warning("The voice program: %s", told["error"])
                    raise AppError("speech_failed", "The voice stopped. Try again.", 502)
                if part:
                    yield told, part
                    continue
                over = True
                yield told, part
                return
        except TimeoutError as exc:
            end(child)  # It's stuck: the next word starts it again.
            over = True
            raise AppError("speech_failed", "The voice took too long. Try again.", 504) from exc
        finally:
            del self.waiting[number]
            if not over and child.returncode is None:
                await self.write(child, {"id": number, "do": "stop"})
            self.rest()

    async def write(
        self, child: asyncio.subprocess.Process, told: dict[str, Any], sound: bytes = b""
    ) -> None:
        assert child.stdin is not None
        async with self.writing:
            try:
                child.stdin.write(json.dumps(told).encode() + b"\n" + sound)
                await child.stdin.drain()
            except (ConnectionError, RuntimeError):
                pass  # It has ended: whoever waits is told by `read`.

    # ------------------------------------------------------------------ what it's asked for

    async def wake(self, voice: str | None, ears: bool = True) -> None:
        """Loads what a conversation needs, before the first word."""
        parts = [
            part
            for part, wanted in (
                ("voice", bool(voice) and self.speaks),
                ("ears", ears and self.hears),
            )
            if wanted and part not in self.awake
        ]
        if parts:
            async for _ in self.ask({"do": "wake", "parts": parts, **self.named(voice)}):
                self.awake.update(parts)
        if voice and self.speaks:
            self.make()

    def named(self, voice: str | None) -> dict[str, Any]:
        """A voice as the program is told of it. One of his own comes with its recipe."""
        recipe = self.own.get(voice or "")
        return {"voice": voice, **({"recipe": recipe} if recipe else {})}

    def forget(self, voice: str) -> None:
        """One of his own is gone, and so is the clip it was copied from."""
        self.own.pop(voice, None)
        for clip in (self.home / "voices").glob(f"{voice}-*.npz"):
            clip.unlink(missing_ok=True)

    def make(self) -> None:
        """The other voices are made in between, once and for all, so that each is there when
        he tries it."""
        if self.child and self.child is not self.complete:
            self.complete = self.child
            self.making = asyncio.create_task(self.make_all())

    async def make_all(self) -> None:
        with suppress(AppError):
            async for _ in self.ask({"do": "make"}, patience=600):
                pass

    async def say(self, voice: str, text: str, soon: bool) -> AsyncGenerator[bytes]:
        """A text in a voice, as sound: 16 bits, 24,000 samples a second, a piece at a time."""
        wanted = {"do": "say", **self.named(voice), "text": text, "soon": soon}
        async for _, part in self.ask(wanted):
            if part:
                self.awake.add("voice")
                yield part
        self.make()

    async def hear(self, sound: bytes, names: list[str]) -> str:
        """What's said in a clip: 16 bits, 16,000 samples a second."""
        wanted = {"do": "hear", "names": names, "bytes": len(sound)}
        async for told, _ in self.ask(wanted, sound):
            self.awake.add("ears")
            return str(told.get("text", ""))
        return ""
