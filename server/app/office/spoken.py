"""What was recorded, for the notes made from it: which day, when it started and how long it is.
A recording's file name usually says when it was made; a transcript attached as a text file
often has the same name."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from ..db.core import Store
from ..mcp.catalog import local, recorded_at
from ..schemas import Message


@dataclass(frozen=True)
class Spoken:
    at: datetime  # In the Mac's local time.
    recorded: bool = True  # Its name says when it was made; otherwise this is when it was added.
    exact: bool = False  # Its name gives the time too, not only the day.
    seconds: float | None = None


async def spoken(store: Store, messages: Iterable[Message]) -> list[Spoken]:
    """The recordings and transcripts these messages carry, the nearest first."""
    found: list[Spoken] = []
    for message in reversed(list(messages)):
        ids = [item.id for item in message.attachments if item.kind != "image"]
        for identifier in [*ids, message.transcript_of]:
            row = identifier and await store.one(
                "SELECT a.kind,a.filename,a.created_at,t.duration_seconds FROM attachments a "
                "LEFT JOIN transcripts t ON t.attachment_id=a.id WHERE a.id=?",
                (identifier,),
            )
            if not row:
                continue
            added = local(str(row["created_at"]))
            stamp = recorded_at(str(row["filename"]), added)
            if stamp:
                found.append(Spoken(stamp[0], True, stamp[1], row["duration_seconds"]))
            elif row["kind"] == "audio":
                found.append(Spoken(added, False, False, row["duration_seconds"]))
    return found


def told(found: list[Spoken]) -> str:
    """When it was, as the notes give it: "Tuesday, December 22, 2026, starting at 9:33 AM,
    59 minutes long"."""
    return "; ".join(map(one, reversed(found[:4])))


def one(item: Spoken) -> str:
    at = item.at
    day = f"{at:%A, %B} {at.day}, {at.year}"
    if item.exact:
        day += f", starting at {at.hour % 12 or 12}:{at:%M} {'AM' if at.hour < 12 else 'PM'}"
    elif not item.recorded:
        day += " (the day it was added)"
    if item.seconds and item.seconds >= 30:
        minutes = round(item.seconds / 60)
        day += f", {minutes} minute{'s' if minutes != 1 else ''} long"
    return day
