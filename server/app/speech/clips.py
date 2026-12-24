"""What someone says, sent in parts while they still talk (SPEC §F26).

A sentence of eight seconds is a quarter of a megabyte, and from a phone it took as long to get
here as it took to write it down. So the page sends every half second of it as it's said, and
when he stops only the last bit is on its way. The parts are in memory only, for as long as
someone may still be saying the rest.
"""

from __future__ import annotations

import asyncio

from ..errors import AppError

LONGEST = 100 * 32_000  # Bytes: a hundred seconds.
MOST = 3  # Clips at a time.
KEEP = 180.0  # Seconds.
WAIT = 0.6  # Seconds for a part that's still on its way when the last one is here.


class Clips:
    def __init__(self) -> None:
        self.known: dict[str, dict[int, bytes]] = {}  # By name: each part by where it begins.
        self.came = asyncio.Event()

    def add(self, name: str, start: int, sound: bytes) -> None:
        if name not in self.known:
            while len(self.known) >= MOST:
                self.known.pop(next(iter(self.known)))
            asyncio.get_running_loop().call_later(KEEP, self.known.pop, name, None)
        parts = self.known.setdefault(name, {})
        if start + len(sound) > LONGEST:
            raise AppError("speech_long", "That was too long to take in at once.", 413)
        parts[start] = sound
        self.came.set()
        self.came = asyncio.Event()

    def so_far(self, name: str, upto: int) -> bytes | None:
        """The first so many bytes of a clip, if they're all here."""
        sound, parts = bytearray(), self.known.get(name, {})
        while len(sound) < upto and (part := parts.get(len(sound))):
            sound += part
        return bytes(sound) if len(sound) == upto else None

    async def whole(self, name: str, upto: int, rest: bytes) -> bytes:
        """A clip with its last bit, once the parts before that have come."""
        try:
            async with asyncio.timeout(WAIT):
                while (sound := self.so_far(name, upto)) is None:
                    await self.came.wait()
        except TimeoutError:
            message = "Some of that didn't arrive. Send all of it."
            raise AppError("speech_parts", message, 409) from None
        return sound + rest
