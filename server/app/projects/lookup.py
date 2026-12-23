"""Looking things up in a project (SPEC §F22): in its long files, by meaning and by words, and in
what was said in its other chats."""

from __future__ import annotations

import asyncio
import difflib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePath
from typing import TYPE_CHECKING, Any

from ..db.core import Store
from ..documents.extract import Extracted
from ..errors import AppError
from ..library.extract import passages
from ..library.retrieve import Within, retrieve
from ..mcp.catalog import split
from ..schemas import Passage, Source
from ..search.rank import _STOP, rank, select
from .along import File, source_of

if TYPE_CHECKING:
    from ..agent.loop import Agent
    from ..agent.outcome import Outcome

TOKENS = 2400  # Passages per search.
EACH = 6  # Passages of one file: a long one may have the answer in several places.
PART = 48_000  # Characters of a file in one go, about 12,000 tokens.
SHARE = 0.2  # And no more than this much of the model's window.
PAGE = re.compile(r"(?m)^\[Page \d+\]$")
SAID = 6  # Messages of other chats per look.
EXCERPT = 700  # Characters of each.


# Files -------------------------------------------------------------------------------------------


def closest(name: str, files: Sequence[File]) -> File | None:
    """The file a model means: small slips in a name are common."""

    def bare(text: str) -> str:
        return re.sub(r"[\W_]+", " ", text.casefold()).strip()

    wanted = bare(name)
    by_name = {bare(file.name): file for file in reversed(files)}
    by_stem = {bare(PurePath(file.name).stem): file for file in reversed(files)}
    if found := by_name.get(wanted) or by_stem.get(wanted):
        return found
    if wanted:
        inside = [file for known, file in by_name.items() if wanted in known]
        if len(inside) == 1:
            return inside[0]
    near = difflib.get_close_matches(wanted, by_name, 1, 0.7)
    return by_name[near[0]] if near else None


def unknown(files: Sequence[File]) -> Outcome:
    from ..agent.outcome import Outcome, clean

    names = ", ".join(clean(file.name) for file in files[:20])
    return Outcome(f"No file has that name. The long files are: {names}.", "failed", "No such file")


async def by_meaning(
    agent: Agent, values: dict[str, Any], query: str, within: Within, tokens: int, ratio: float
) -> list[Source]:
    """The Library's own search, with the model that indexed it. Raises when that isn't there."""
    library, choice, manager = agent.library, values.get("library.embedding"), agent.manager
    if library is None or not library.available or not choice:
        raise AppError("library_unavailable", "The Library isn't available right now.", 503)
    connection = await library.model(choice, values["library.requires_local"])
    adapter = await manager.registry.adapter(choice["connection_id"])
    conn = choice["connection_id"]
    if conn not in manager.semaphores:
        limit = int(connection["max_concurrent"])
        manager.semaphores[conn] = asyncio.Semaphore(limit)
        manager.limits[conn] = limit
    # The answer's own slot is released while tools run, so this can't deadlock.
    async with manager.semaphores[conn]:
        found, _ = await retrieve(agent.store, adapter, values, query, within, tokens, ratio)
    return found


def by_words(query: str, files: Sequence[File], ratio: float) -> list[Source]:
    known = {file.id: file for file in files}
    every = [
        Passage(source_url=file.id, **item)
        for file in files
        for item in passages(file.id, Extracted(file.text, file.pages, len(file.text)))
    ]
    ranked = [pair for pair in rank(every, query, list(known)) if pair[1] > 0]
    groups = select(ranked, TOKENS, 4, ratio, EACH)
    return [source_of(known[group[0].source_url], n, group) for n, group in enumerate(groups, 1)]


async def search(
    agent: Agent, values: dict[str, Any], query: str, files: Sequence[File], ratio: float
) -> list[Source]:
    """Passages of these files: by meaning and by words once all are indexed, by their words
    until then, or when the model for that doesn't answer."""
    ids = tuple(file.id for file in files)
    marks = ",".join("?" * len(ids))
    waiting = await agent.store.one(
        f"SELECT id FROM library_documents WHERE id IN ({marks}) AND status!='ready' LIMIT 1", ids
    )
    if not waiting:
        try:
            within = Within(only=ids, each=EACH)
            return await by_meaning(agent, values, query, within, TOKENS, ratio)
        except Exception:  # noqa: BLE001 - whatever is wrong with the index, the words are there.
            pass
    return await asyncio.to_thread(by_words, query, files, ratio)


def part_size(window: int | None, ratio: float) -> int:
    return max(4000, min(PART, int(SHARE * (window or 8192) / max(ratio, 0.05))))


def parts(text: str, size: int) -> list[str]:
    """A long file in parts. Each says which page it starts on."""
    out, page = [], ""
    for part in split(text, size):
        out.append(part if not page or PAGE.match(part) else f"{page}\n{part}")
        if pages := PAGE.findall(part):
            page = pages[-1]
    return out


def source_part(file: File, text: str) -> Source:
    value = Extracted(text, file.pages, len(text))
    return source_of(
        file, 1, [Passage(source_url=file.id, **item) for item in passages(file.id, value)]
    )


# Chats -------------------------------------------------------------------------------------------


@dataclass
class Said:
    chat_id: str
    message_id: str
    title: str
    by_user: bool
    at: str
    text: str
    recording: bool  # Its chat has a recording, or notes of one.

    @property
    def block(self) -> str:
        day = datetime.fromisoformat(self.at).astimezone()
        who = "the user" if self.by_user else "you"
        return f'In the chat "{self.title}", on {day:%B %-d, %Y}, {who} said:\n{self.text}'


async def others(store: Store, folder_id: str, chat_id: str) -> bool:
    return bool(
        await store.one(
            "SELECT 1 AS n FROM chats WHERE folder_id=? AND id<>? "
            "AND EXISTS (SELECT 1 FROM messages WHERE chat_id=chats.id) LIMIT 1",
            (folder_id, chat_id),
        )
    )


def terms(text: str) -> set[str]:
    """The words that say something, in any language."""
    return {word for word in re.findall(r"\w+", text.casefold()) if word not in _STOP}


def excerpt(text: str, words: set[str]) -> str:
    """The part of a message that has most of the words looked for."""
    text = " ".join(text.split())
    if len(text) <= EXCERPT:
        return text
    best, at = -1, 0
    for start in range(0, len(text) - EXCERPT // 2, EXCERPT // 3):
        score = len(words & terms(text[start : start + EXCERPT]))
        if score > best:
            best, at = score, start
    piece = text[at : at + EXCERPT]
    if at:
        piece = "…" + piece.split(" ", 1)[-1]
    return piece.rsplit(" ", 1)[0] + "…" if at + EXCERPT < len(text) else piece


async def chats(store: Store, folder_id: str, chat_id: str, query: str) -> list[Said]:
    """What was said about it in the project's other chats, as those chats stand now: an answer
    that was asked for again doesn't count twice."""
    words = terms(query)
    if not words:
        return []
    match = " OR ".join(f'"{word}"' for word in sorted(words))
    rows = await store.rows(
        "WITH RECURSIVE line(id,parent_id) AS ("
        "SELECT m.id,m.parent_id FROM chats c JOIN messages m ON m.id=c.current_leaf_id "
        "WHERE c.folder_id=? AND c.id<>? "
        "UNION SELECT m.id,m.parent_id FROM line JOIN messages m ON m.id=line.parent_id) "
        "SELECT s.chat_id,s.message_id,c.title,m.role,m.created_at,m.content,"
        "EXISTS (SELECT 1 FROM messages r LEFT JOIN attachments a ON a.message_id=r.id "
        "WHERE r.chat_id=c.id AND (r.transcript_of IS NOT NULL OR a.kind='audio')) AS recording "
        "FROM chat_search s JOIN messages m ON m.id=s.message_id JOIN chats c ON c.id=s.chat_id "
        "WHERE chat_search MATCH ? AND s.message_id IN (SELECT id FROM line) "
        "ORDER BY bm25(chat_search,0,0,2.0,1.0) LIMIT ?",
        (folder_id, chat_id, match, SAID),
    )
    return [
        Said(
            str(row["chat_id"]),
            str(row["message_id"]),
            str(row["title"]),
            row["role"] == "user",
            str(row["created_at"]),
            excerpt(str(row["content"]), words),
            bool(row["recording"]),
        )
        for row in rows
    ]
