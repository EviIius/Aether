"""A message that names recordings, picked with @ or on the Meetings page."""

from collections.abc import Iterable, Sequence

from ..agent.outcome import clean
from ..db.attachments import recording_ref
from ..db.core import Store
from ..errors import AppError
from ..mcp import catalog
from ..schemas import RecordingRef
from .lines import called
from .notes import written


async def about(store: Store, identifiers: Sequence[str]) -> list[RecordingRef]:
    """The ones a message names, once each."""
    found = await kept(store, dict.fromkeys(identifiers))
    if len(found) < len(set(identifiers)):
        raise AppError("transcript_not_ready", "Waiting for the transcript", 422)
    return found


async def kept(store: Store, identifiers: Iterable[str]) -> list[RecordingRef]:
    """Those of them that are still there, called by their notes."""
    found = [one for key in identifiers if (one := await recording_ref(store, key))]
    if found:
        titles = await written(store)
        for one in found:
            one.title = titles[one.id].title or None if one.id in titles else None
    return found


async def told(store: Store, asked: Sequence[RecordingRef]) -> str:
    """Which ones, as the model gets it before the message's words. It reads them itself, so
    what it takes from them has the moment it was said."""
    known = {recording.id: recording for recording in await catalog.recordings(store)}
    found = [known[one.id] for one in asked if one.id in known]
    lines = [
        f'- "{clean(called(one))}", {catalog.facts(one)} (recording_id {one.id})' for one in found
    ]
    if not lines:
        return ""
    what = "this recording of theirs" if len(lines) == 1 else "these recordings of theirs"
    return (
        f"[The user asks about {what}. Read {'it' if len(lines) == 1 else 'each'} with "
        "read_transcript before you answer:\n" + "\n".join(lines) + "]\n\n"
    )
