"""The design that new presentations have: that of one of Jake's own decks (deck_design.py), kept
in `<data>/files/design/`, or else Aether's own for those from a chat (house_deck.py) and
PowerPoint's plain one for blank ones."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from ..db.connections import now
from ..errors import AppError
from .deck_design import begun, taken

SAMPLE = """# Your title here
And what it's about, in a line

## Named things stand on cards
- One: with a few words about it
- Another: and what's said of that
- A third: the last one here

## Steps follow each other
1. Begin: with what's there
2. Go on: until it's done
3. Look: whether it's right

## Tables have its colors
| What | Before | After |
|---|---:|---:|
| Hours | 12 | 9 |
| Cost | $240 | $180 |
| Errors | 7 | 2 |
"""


class Designs:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.deck, self.said = folder / "deck.pptx", folder / "design.json"
        self.shown: tuple[float, bytes] | None = None

    def told(self) -> dict[str, Any] | None:
        """Whose design it is, and since when."""
        try:
            found: dict[str, Any] = json.loads(self.said.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return found if self.deck.is_file() else None

    def data(self) -> bytes | None:
        return self.deck.read_bytes() if self.told() else None

    def take(self, name: str, data: bytes) -> dict[str, Any]:
        """Keeps the design of a deck: what new ones are made of, without its slides."""
        from ..office import pptx
        from .service import write

        try:
            kept = taken(data)
            pptx.build(SAMPLE, "", datetime.now().astimezone(), kept)  # It can be written into.
        except AppError:
            raise
        except Exception as problem:  # noqa: BLE001 - whatever somebody's deck is made like.
            raise AppError(
                "design_unusable", "Aether can’t use this presentation’s design.", 422
            ) from problem
        said = {"name": name, "taken_at": now()}
        write(self.deck, kept)
        write(self.said, json.dumps(said, ensure_ascii=False).encode())
        return said

    def drop(self) -> None:
        self.said.unlink(missing_ok=True)
        self.deck.unlink(missing_ok=True)

    def sample(self) -> bytes:
        """A few slides that show it."""
        from ..office import pptx

        told = self.told()
        if told is None:
            raise AppError("not_found", "New presentations have no design of yours.", 404)
        when = self.deck.stat().st_mtime
        if self.shown is None or self.shown[0] != when:
            moment = datetime.fromisoformat(str(told["taken_at"]))
            self.shown = when, pptx.build(SAMPLE, "", moment, self.deck.read_bytes())
        return self.shown[1]

    def blank(self, title: str) -> bytes | None:
        """A deck with one empty slide in it, if there's one."""
        data = self.data()
        return begun(data, title, datetime.now().astimezone()) if data else None
