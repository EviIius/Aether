"""Aether's voice and its ears, in a program of their own beside the server.

It reads requests from its input, one line of JSON each (a request to listen brings its sound
right after the line), and answers on its output the same way. It keeps nothing of what it says
or hears, opens no port, fetches nothing, and ends when its input does.

    {"id": 1, "do": "wake", "parts": ["voice", "ears"]}      → {"id": 1, "done": true}
    {"id": 2, "do": "say", "voice": "mara", "text": "…", "soon": true}
                                   → {"id": 2, "bytes": 15360} + sound, again and again, then done
    {"id": 5, "do": "say", "voice": "own-1a2b", "recipe": {"said": "…", "sounds": "…", "seed": 1},
     "text": "…"}                            (a voice of his own, which isn't in the list)
    {"id": 4, "do": "make"}                  (every voice that hasn't been made yet, in between)
    {"id": 3, "do": "hear", "names": ["Avery"], "bytes": 64000} + sound → {"id": 3, "text": "…"}
    {"id": 2, "do": "stop"}                                  (whatever is left of 2 isn't said)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import queue
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, BinaryIO

import numpy as np

HERE = Path(__file__).resolve().parent
LOUD = 0.085  # How strong every voice is made: the average of its samples, squared.
BLOCK = 480  # Samples in 20 ms.
STILL = 130  # A block that's softer is silence,
PAUSE = 25  # and so many of them are as long as anyone pauses inside a sentence.


class Stopped(Exception):
    pass


class Worker:
    def __init__(
        self, engine: Any, home: Path, recipes: list[Any], source: BinaryIO, sink: BinaryIO
    ) -> None:
        self.engine, self.home, self.source, self.sink = engine, home, source, sink
        self.recipes = {one["id"]: one for one in recipes}
        self.voice: Any = None
        self.ears: Any = None
        self.strong: dict[str, float] = {}
        self.stopped: set[int] = set()
        self.wanted: queue.PriorityQueue[tuple[int, int, dict[str, Any]]] = queue.PriorityQueue()

    def tell(self, told: dict[str, Any], sound: bytes = b"") -> None:
        self.sink.write(json.dumps(told).encode() + b"\n" + sound)
        self.sink.flush()

    # ------------------------------------------------------------------ what comes in

    def read(self) -> None:
        """Runs in a thread of its own, so that "stop" is heard while something is said."""
        for turn, line in enumerate(iter(self.source.readline, b"")):
            asked = json.loads(line)
            if asked["do"] == "stop":
                self.stopped.add(asked["id"])
                continue
            if asked["do"] == "hear":
                asked["sound"] = self.source.read(asked["bytes"])
            # Listening goes before speaking, and a word that's waited for before the rest.
            order = {"hear": 0, "say": 1 if asked.get("soon") else 2, "make": 3}
            order = order.get(asked["do"], 1)
            self.wanted.put((order, turn, asked))
        self.wanted.put((-1, 0, {"id": 0, "do": "end"}))

    def between(self, mine: int, before: int = 0) -> None:
        """Called with every frame that's made: someone may have begun to talk. What's wanted
        up to `before` in the order goes first."""
        if mine in self.stopped:
            raise Stopped
        while not self.wanted.empty() and self.wanted.queue[0][0] <= before:
            order, turn, asked = self.wanted.get()
            if asked["do"] == "end":
                self.wanted.put((order, turn, asked))
                raise Stopped
            self.answer(asked)

    def run(self) -> None:
        threading.Thread(target=self.read, daemon=True).start()
        while True:
            _, _, asked = self.wanted.get()
            if asked["do"] == "end":
                return
            self.answer(asked)

    def answer(self, asked: dict[str, Any]) -> None:
        mine = asked["id"]
        try:
            if mine in self.stopped:
                raise Stopped
            if recipe := asked.get("recipe"):
                self.learn(asked["voice"], recipe)
            if asked["do"] == "wake":
                if "ears" in asked["parts"]:
                    self.listening().warm(1)
                if "voice" in asked["parts"]:
                    name = asked.get("voice") or next(iter(self.recipes))
                    self.speaking(name).warm(name)
                if "ears" in asked["parts"]:
                    # A long sentence took 0.4 seconds more the first time.
                    for seconds in (4, 10):
                        self.between(mine, 1)
                        self.listening().warm(seconds)
            elif asked["do"] == "hear":
                samples = np.frombuffer(asked["sound"], dtype="<i2").astype(np.float32) / 32_768
                self.tell({"id": mine, "text": self.listening().hear(samples, asked["names"])})
                return
            elif asked["do"] == "say":
                self.say(asked)
            elif asked["do"] == "make":
                for name in list(self.recipes):
                    self.clip(name, lambda: self.between(mine, 2))
            self.tell({"id": mine, "done": True})
        except Stopped:
            self.tell({"id": mine, "done": True, "stopped": True})
        except Exception as problem:  # Whatever went wrong is this request's, not the program's.
            self.tell({"id": mine, "error": f"{type(problem).__name__}: {problem}"[:300]})
        finally:
            self.stopped.discard(mine)

    # ------------------------------------------------------------------ what it can do

    def learn(self, name: str, recipe: dict[str, Any]) -> None:
        """A voice that isn't in the list, or is described in other words than before."""
        if self.recipes.get(name) != recipe:
            self.recipes[name] = recipe
            self.strong.pop(name, None)

    def listening(self) -> Any:
        if self.ears is None:
            self.ears = self.engine.Ears(self.home / "Qwen3-ASR-1.7B-8bit")
        return self.ears

    def model(self) -> Any:
        if self.voice is None:
            self.voice = self.engine.Voice(self.home / "Breeze-TTS-2-mlx")
        return self.voice

    def clip(self, name: str, between: Callable[[], None] = lambda: None) -> Path:
        """What a voice is copied from: made from its description the first time, then kept."""
        # Only what it's made of counts: another word about it in the list changes nothing.
        recipe = {part: self.recipes[name][part] for part in ("said", "sounds", "seed")}
        made = hashlib.sha256(json.dumps(recipe, sort_keys=True).encode()).hexdigest()[:12]
        file = self.home / "voices" / f"{name}-{made}.npz"
        if not file.is_file():
            codes, level = self.model().design(**recipe, between=between)
            file.parent.mkdir(mode=0o700, exist_ok=True)
            half = file.with_suffix(".part.npz")
            np.savez(half, codes=np.array(codes), level=np.float32(level))
            os.replace(half, file)
            for old in file.parent.glob(f"{name}-*.npz"):
                if old != file:
                    old.unlink()
        return file

    def speaking(self, name: str) -> Any:
        """The model, with the voice it's asked for."""
        voice = self.model()
        if name not in self.strong:
            with np.load(self.clip(name)) as kept:
                voice.learn(name, kept["codes"], self.recipes[name]["said"])
                self.strong[name] = min(4.0, LOUD / max(float(kept["level"]), 1e-3))
        return voice

    def say(self, asked: dict[str, Any]) -> None:
        mine, name = asked["id"], asked["voice"]
        voice = self.speaking(name)
        pieces = voice.say(
            name, asked["text"], asked.get("seed"), bool(asked.get("soon")),
            lambda: self.between(mine),
        )  # fmt: skip
        still = 0
        for piece in pieces:
            loud = np.frombuffer(piece, dtype="<i2").astype(np.float32) * self.strong[name]
            # Now and then a voice falls silent for two seconds between two words: that's cut.
            kept = []
            for block in np.split(loud, range(BLOCK, len(loud), BLOCK)):
                still = 0 if np.sqrt(np.mean(block**2)) > STILL else still + 1
                if still <= PAUSE:
                    kept.append(block)
            if not kept:
                continue
            loud = np.concatenate(kept)
            # What would be too strong is rounded off, not cut.
            over = np.abs(loud) > 26_000
            loud[over] = np.sign(loud[over]) * (
                26_000 + 6_700 * np.tanh((np.abs(loud[over]) - 26_000) / 6_700)
            )
            sound = loud.astype("<i2").tobytes()
            self.tell({"id": mine, "bytes": len(sound)}, sound)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("home", type=Path, help="The folder with the models.")
    parser.add_argument("--voices", type=Path, default=HERE / "voices.json", help="Their recipes.")
    parser.add_argument("--engine", type=Path, default=HERE, help="Where engine.py is.")
    args = parser.parse_args()
    # Whatever a library prints must not end up among the answers.
    sink = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    os.environ.update({"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"})
    sys.path.insert(0, str(args.engine))
    import engine

    recipes = json.loads(args.voices.read_text())
    Worker(engine, args.home, recipes, sys.stdin.buffer, sink).run()


if __name__ == "__main__":
    main()
