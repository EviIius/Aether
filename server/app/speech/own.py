"""Voices of his own (SPEC §F25): he says how one should sound, and the best voice's model makes
it from that sentence. What's kept is the sentence and which take of it he liked, in the settings;
both together give the same voice every time.

A voice is described, never copied: Aether doesn't do impressions of anybody, and its voices are
grown-ups.
"""

from __future__ import annotations

import json
import re
from typing import Any

from ..db import settings
from ..db.core import Store
from ..errors import AppError
from ..schemas import SpeechVoice, SpeechWish

KEY = "speech.own"
MOST = 24
# What the clip says that a voice is copied from: some six seconds of everyday speech.
SAID = (
    "Good to hear from you. I've had a look at everything, and there are really only two things "
    "to talk about today."
)
SOMEBODY = re.compile(
    r"\b(?i:like|imitat\w+|impersonat\w+|copy(?:ing)?|cloned?|voice of|impression of)\s+"
    r"(?i:the\s+(?:actor|actress|singer|president|comedian)\s+)?(?!I\b)[A-Z][\w'’.-]+"
)
YOUNG = re.compile(
    r"\b(?:child(?:ren)?|kids?|toddler|baby|teen\w*|adolescent|school\s?(?:girl|boy)|girls?|boys?|"
    r"(?:[1-9]|1[0-7])[\s-]*(?:years?[\s-]*old|yo))\b",
    re.IGNORECASE,
)


def checked(sounds: str) -> str:
    text = " ".join(sounds.split())
    if SOMEBODY.search(text):
        raise AppError(
            "voice_refused",
            "Describe the voice itself, not who it should sound like: Aether doesn't copy people.",
            422,
        )
    if YOUNG.search(text):
        raise AppError("voice_refused", "Aether only makes the voices of grown-ups.", 422)
    return text


def recipe(sounds: str, take: int) -> dict[str, Any]:
    """What the model needs to make it."""
    return {"said": SAID, "sounds": sounds, "seed": take}


def voice(identifier: str, name: str, sounds: str) -> SpeechVoice:
    about = sounds if len(sounds) <= 70 else sounds[:70].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return SpeechVoice(id=f"breeze/{identifier}", name=name, about=about, group="own")


class Own:
    """The ones he kept, and the one he's making."""

    def __init__(self, store: Store) -> None:
        self.store = store
        self.drafts: dict[str, dict[str, Any]] = {}  # By its id: how it sounds, and the take.

    async def kept(self) -> list[dict[str, Any]]:
        return list((await settings.get(self.store))[KEY])

    async def save(self, voices: list[dict[str, Any]]) -> None:
        await self.store.execute(
            "INSERT INTO settings VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",
            (KEY, json.dumps(voices)),
        )

    async def draft(self, wish: SpeechWish) -> SpeechVoice:
        """The page names it, so that it can ask for its sound in the same tap."""
        sounds, identifier = checked(wish.sounds), wish.id
        if any(one["id"] == identifier for one in await self.kept()):
            raise AppError("voice_refused", "There's a voice by this id already.", 409)
        self.drafts.pop(identifier, None)
        self.drafts[identifier] = {"id": identifier, "sounds": sounds, "take": wish.take}
        while len(self.drafts) > 4:  # Of pages that were closed.
            self.drafts.pop(next(iter(self.drafts)))
        return voice(identifier, "Your voice", sounds)

    async def keep(self, identifier: str, name: str) -> None:
        """Keeps the one he's making, or gives another name to one he has."""
        voices, name = await self.kept(), " ".join(name.split())
        if found := next((one for one in voices if one["id"] == identifier), None):
            found["name"] = name
        elif draft := self.drafts.get(identifier):
            if len(voices) >= MOST:
                raise AppError("voice_refused", f"That's {MOST} already. Remove one first.", 409)
            voices.append({**draft, "name": name})
        else:
            raise AppError("not_found", "This voice isn't there any more.", 404)
        await self.save(voices)
        self.drafts.pop(identifier, None)

    async def remove(self, identifier: str) -> None:
        voices = await self.kept()
        left = [one for one in voices if one["id"] != identifier]
        if len(left) < len(voices):
            await self.save(left)
        elif not self.drafts.pop(identifier, None):
            raise AppError("not_found", "This voice isn't there any more.", 404)
