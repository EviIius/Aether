"""Stands in for server/voice/engine.py: hums for as long as the words take, and "hears" what
the test wrote into heard.json beside the models. No models, no chip."""

import json
import math
import time
from array import array
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import numpy as np

RATE = 24_000


def settings(home: Path) -> dict[str, Any]:
    file = home / "test.json"
    return {
        "pace": 0.02,
        "slow": 0.0,
        "designs": 0.0,
        "heard": [],
        **(json.loads(file.read_text()) if file.exists() else {}),
    }


class Voice:
    def __init__(self, folder: str) -> None:
        self.home = Path(folder).parent
        self.known: dict[str, str] = {}

    def design(
        self, said: str, sounds: str, seed: int, between: Callable[[], None]
    ) -> tuple[Any, float]:
        until = time.monotonic() + settings(self.home)["designs"]
        between()
        while time.monotonic() < until:
            time.sleep(0.02)
            between()
        with (self.home / "designed.txt").open("a") as log:
            log.write(f"{seed} {sounds}\n")
        return np.full((9, 16), seed), 0.05

    def learn(self, name: str, codes: Any, said: str) -> None:
        assert codes.shape == (9, 16) and said
        self.known[name] = said

    def warm(self, name: str) -> None:
        assert name in self.known

    def say(
        self,
        name: str,
        text: str,
        seed: int | None = None,
        soon: bool = True,
        between: Callable[[], None] = lambda: None,
    ) -> Iterator[bytes]:
        assert name in self.known
        if "explode" in text:
            raise RuntimeError("out of memory")
        told = settings(self.home)
        with (self.home / "said.txt").open("a") as log:
            log.write(json.dumps([name, text, soon]) + "\n")
        if "hesitate" in text:
            yield bytes(RATE * 2 * 2)
        count = int(RATE * told["pace"] * len(text.split()))
        size = RATE * 32 // 100
        for start in range(0, count, size):
            time.sleep(told["slow"])
            between()
            piece = (
                int(4_000 * math.sin(n * 2 * math.pi * 150 / RATE))
                for n in range(start, min(count, start + size))
            )
            yield array("h", piece).tobytes()


class Ears:
    def __init__(self, folder: str) -> None:
        self.home = Path(folder).parent

    def warm(self, seconds: int) -> None:
        with (self.home / "warmed.txt").open("a") as log:
            log.write(json.dumps(seconds) + "\n")

    def hear(self, samples: Any, names: list[str]) -> str:
        with (self.home / "names.txt").open("a") as log:
            log.write(json.dumps([len(samples), names]) + "\n")
        told = settings(self.home)
        file = self.home / "turn.txt"
        turn = int(file.read_text()) if file.exists() else 0
        file.write_text(str(turn + 1))
        return told["heard"][turn] if turn < len(told["heard"]) else ""
