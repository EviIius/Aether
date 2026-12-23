"""Stands in for server/voice/engine.py: hums for as long as the words take, and "hears" what
the test wrote into heard.json beside the models. No models, no chip."""

import json
import math
import time
from array import array
from pathlib import Path

import numpy as np

RATE = 24_000


def settings(home: Path) -> dict:
    file = home / "test.json"
    return {
        "pace": 0.02,
        "slow": 0.0,
        "heard": [],
        **(json.loads(file.read_text()) if file.exists() else {}),
    }


class Voice:
    def __init__(self, folder):
        self.home = Path(folder).parent
        self.known = {}

    def design(self, said, sounds, seed):
        with (self.home / "designed.txt").open("a") as log:
            log.write(f"{seed} {sounds}\n")
        return np.full((9, 16), seed), 0.05

    def learn(self, name, codes, said):
        assert codes.shape == (9, 16) and said
        self.known[name] = said

    def say(self, name, text, seed=None, soon=True, between=lambda: None):
        assert name in self.known
        if "explode" in text:
            raise RuntimeError("out of memory")
        told = settings(self.home)
        with (self.home / "said.txt").open("a") as log:
            log.write(json.dumps([name, text, soon]) + "\n")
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
    def __init__(self, folder):
        self.home = Path(folder).parent

    def hear(self, samples, names):
        with (self.home / "names.txt").open("a") as log:
            log.write(json.dumps([len(samples), names]) + "\n")
        told = settings(self.home)
        file = self.home / "turn.txt"
        turn = int(file.read_text()) if file.exists() else 0
        file.write_text(str(turn + 1))
        return told["heard"][turn] if turn < len(told["heard"]) else ""
