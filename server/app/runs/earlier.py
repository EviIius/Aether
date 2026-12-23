"""The sources of earlier answers, for an answer that goes on from them ("put it in a table").

An answer numbers its sources from 1, so labels from before would point at the wrong ones.
The latest answers that have sources keep their labels under new numbers, this answer's own
results count on from there, and an earlier source it cites is saved with it: its labels
open the same page, and a Word file lists it.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field

from ..db import messages
from ..db.core import Store
from ..projects.along import checked, resting
from ..providers.base import ProviderMessage
from ..schemas import AgentStep, AgentThought, Message, Source
from ..search import citations

LATEST = 3  # Answers whose sources come along.


@dataclass
class Earlier:
    sources: list[Source] = field(default_factory=list)  # Numbered on from the project's files.
    # The answers they're from, with their labels under these numbers.
    labelled: list[tuple[ProviderMessage, str]] = field(default_factory=list)


async def numbered(store: Store, identifiers: Sequence[str]) -> dict[str, bool]:
    """Which answers have sources, and whether they cite any."""
    marks = ",".join("?" * len(identifiers))
    rows = await store.rows(
        f"SELECT message_id,max(cited) AS cited FROM message_sources WHERE message_id IN ({marks})"
        " GROUP BY message_id UNION ALL SELECT message_id,max(cited) FROM message_library_sources "
        f"WHERE message_id IN ({marks}) GROUP BY message_id",
        (*identifiers, *identifiers),
    )
    found: dict[str, bool] = {}
    for row in rows:
        identifier = str(row["message_id"])
        found[identifier] = found.get(identifier, False) or bool(row["cited"])
    return found


async def gather(
    store: Store,
    answers: Sequence[tuple[Message, ProviderMessage]],
    cite: dict[str, bool],
    files: Sequence[Source] = (),
) -> Earlier:
    """The sources of the latest answers that cite some, numbered as they first come up, after
    the project's `files`, which have the first numbers in every answer."""
    out = Earlier()
    latest = [(m, said) for m, said in answers if cite.get(m.id)][-LATEST:]
    if not latest:
        return out
    known = await messages.sources(store, latest[0][0].chat_id, [m.id for m, _ in latest])
    places = {file.document_id or file.title: file.n for file in files}
    for message, said in latest:
        by_number = {source.n: source for source in known.get(message.id, [])}
        numbers: dict[int, int] = {}
        for n in citations.in_order(message.content):
            source = by_number.get(n)
            if source is None:
                continue
            place = source.document_id or source.url or source.title
            if place not in places:
                places[place] = len(files) + len(out.sources) + 1
                out.sources.append(source.model_copy(update={"n": places[place], "cited": False}))
            numbers[n] = places[place]
        out.labelled.append((said, citations.renumber(message.content, numbers)))
    return out


async def save(store: Store, message: Message, source: Source, cited: bool) -> None:
    """One of them, kept with the answer that uses it."""
    passages = json.dumps([p.model_dump() for p in source.passages])
    if source.kind in ("document", "recording"):  # His own: a file, or what was said.
        table = "attachments" if source.kind == "recording" else "library_documents"
        await store.execute(
            "INSERT OR IGNORE INTO message_library_sources(message_id,n,document_id,filename,"
            "page_start,page_end,passages_json,cited,kind,dated) VALUES (?,?,(SELECT id FROM "
            f"{table} WHERE id=?),?,?,?,?,?,?,?)",
            (
                message.id,
                source.n,
                source.document_id,
                source.title,
                source.page_start,
                source.page_end,
                passages,
                int(cited),
                source.kind,
                source.published_at,
            ),
        )
        return
    await store.execute(
        "INSERT OR IGNORE INTO message_sources VALUES (?,?,?,?,?,?,?,?,?)",
        (
            message.id,
            source.n,
            source.url,
            source.title,
            source.site_name,
            source.published_at,
            source.kind,
            passages,
            int(cited),
        ),
    )


async def settle(
    store: Store, message: Message, sources: Sequence[Source], files: Sequence[Source] = ()
) -> None:
    """At the end of an answer: the earlier sources it cites, and its project's files, are its
    own from now on; a file with the passages it rests on."""
    if not sources:
        return
    rows = await store.rows(
        "SELECT n FROM message_sources WHERE message_id=? "
        "UNION ALL SELECT n FROM message_library_sources WHERE message_id=?",
        (message.id, message.id),
    )
    highest = max([source.n for source in sources] + [int(row["n"]) for row in rows])
    agent = message.agent
    marks: list[AgentStep | AgentThought] = [*agent.steps, *agent.thoughts] if agent else []
    size = len(message.content)
    message.content, moved = citations.normalize_between(
        message.content, highest, [mark.offset for mark in marks]
    )
    for mark in marks:
        mark.offset = moved[min(max(0, mark.offset), size)]
    if files:
        message.content, moved = checked(message.content, files, [mark.offset for mark in marks])
        for mark in marks:
            mark.offset = moved[mark.offset]
    used = citations.cited(message.content)
    whole = {file.n for file in files}
    for source in sources:
        if source.n in used:
            kept = resting(message.content, source) if source.n in whole else source
            await save(store, message, kept, True)
