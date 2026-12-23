"""Finding what was said: every recording's passages, by their words and by their meaning.

The index follows the transcripts. It's brought up to date when something is looked for, it has
the passages of transcripts that are ready, and a recording that goes takes its own along.
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from time import monotonic
from typing import TYPE_CHECKING, Any

from ..db import attachments
from ..db.core import Store
from ..mcp.catalog import Recording
from ..search.rank import _STOP, rrf
from .lines import Stretch, lines, stretches, words

if TYPE_CHECKING:
    from ..library.ingest import Library

log = logging.getLogger(__name__)
TOKENS = 3600  # Passages of one search.
MOST = 6  # Recordings in one answer from here.
EACH = 5  # Passages of one of them, and more when only one is asked about.
NEAREST = 30  # Per question, by words and by meaning.
FAR = 0.72  # Cosine distance from which a passage isn't about the question at all.
BATCH = 24
PATIENCE = 20.0  # Seconds a search waits for new recordings to be read by meaning.
STAMP = "t.updated_at||'|'||coalesce(t.cleanup_status,'')"
STALE = f"""
SELECT t.attachment_id AS id, t.channels, {STAMP} AS stamp FROM transcripts t
JOIN attachments a ON a.id=t.attachment_id AND a.kind='audio'
LEFT JOIN recording_index i ON i.attachment_id=t.attachment_id
WHERE t.status='ready' AND (i.stamp IS NULL OR i.stamp<>{STAMP})
"""
GONE = (
    "DELETE FROM recording_index WHERE attachment_id NOT IN "
    "(SELECT attachment_id FROM transcripts WHERE status='ready')"
)


@dataclass
class Found:
    recording: Recording
    passages: list[Stretch] = field(default_factory=list)


class Index:
    def __init__(self, store: Store, library: Library | None) -> None:
        self.store, self.library = store, library
        self.lock = asyncio.Lock()

    # Kept up to date -------------------------------------------------------------------

    async def refresh(self) -> None:
        async with self.lock:
            await self.store.execute(GONE)
            for row in await self.store.rows(STALE):
                try:
                    value = await attachments.transcript(self.store, row["id"])
                except Exception:  # noqa: BLE001 - it was deleted or started over just now.
                    continue
                split = row["channels"] == "split"
                found = await asyncio.to_thread(lambda: stretches(lines(value, split)))  # noqa: B023
                await self.keep(str(row["id"]), str(row["stamp"]), found)

    async def keep(self, identifier: str, stamp: str, found: Sequence[Stretch]) -> None:
        """A recording's passages, instead of those it had."""
        there = "(SELECT id FROM attachments WHERE id=?)"
        await self.store.batch(
            [
                ("DELETE FROM recording_index WHERE attachment_id=?", (identifier,)),
                (
                    f"INSERT INTO recording_index(attachment_id,stamp) SELECT id,? FROM {there}",
                    (stamp, identifier),
                ),
                *(
                    (
                        "INSERT INTO recording_passages(attachment_id,ord,first,last,starts,ends,"
                        "text) SELECT attachment_id,?,?,?,?,?,? FROM recording_index "
                        "WHERE attachment_id=?",
                        (one.ord, one.first, one.last, one.start, one.end, one.text, identifier),
                    )
                    for one in found
                ),
            ]
        )

    async def meanings(self, values: dict[str, Any]) -> tuple[dict[str, Any], str] | None:
        """The Library's model for meaning, once every passage has been read by it. None when
        there's no such model, or when it needs more time than a search can wait."""
        choice = values.get("library.embedding")
        if not choice or self.library is None or not self.library.available:
            return None
        name = f"{choice['connection_id']}/{choice['model_id']}/{choice.get('dim')}"
        until = monotonic() + PATIENCE
        async with self.lock:
            while True:
                rows = await self.store.rows(
                    "SELECT p.id,p.text,(SELECT text FROM recording_passages b WHERE "
                    "b.attachment_id=p.attachment_id AND b.ord=p.ord-1) AS before "
                    "FROM recording_passages p LEFT JOIN recording_vectors v "
                    "ON v.passage_id=p.id AND v.model=? WHERE v.passage_id IS NULL "
                    "ORDER BY p.id LIMIT ?",
                    (name, BATCH),
                )
                if not rows:
                    return choice, name
                if monotonic() > until:
                    return None
                prefix = str(values.get("library.document_prefix") or "")
                # What was said just before is often what it's about.
                texts = [
                    prefix + " ".join(((row["before"] or "")[-240:], row["text"])).strip()
                    for row in rows
                ]
                vectors = await self.library.embed(choice, texts, True)
                await self.store.batch(
                    [
                        (
                            "INSERT OR REPLACE INTO recording_vectors(passage_id,model,embedding) "
                            "SELECT id,?,? FROM recording_passages WHERE id=?",
                            (name, vector, row["id"]),
                        )
                        for row, vector in zip(rows, vectors, strict=True)
                    ]
                )

    async def passages(self, identifier: str) -> list[Stretch]:
        """All of one recording's, in the order they were said."""
        await self.refresh()
        rows = await self.store.rows(
            "SELECT * FROM recording_passages WHERE attachment_id=? ORDER BY ord", (identifier,)
        )
        return [stretch(row) for row in rows]

    # Looking ---------------------------------------------------------------------------

    async def search(
        self,
        values: dict[str, Any],
        questions: Sequence[str],
        among: Sequence[Recording],
        ratio: float,
        tokens: int = TOKENS,
    ) -> list[Found]:
        """The passages that answer any of these questions best, by recording, best first."""
        asked = [" ".join(question.split()) for question in questions if question.strip()]
        known = {recording.id: recording for recording in among if recording.ready}
        if not asked or not known:
            return []
        await self.refresh()
        rankings = [await self.by_words(question, list(known)) for question in asked]
        try:
            if (model := await self.meanings(values)) is not None:
                rankings += await self.by_meaning(values, model, asked, list(known))
        except Exception:  # noqa: BLE001 - without the model the words are still there.
            log.warning("recordings: search by meaning isn't available")
        fused = rrf([ranking for ranking in rankings if ranking])
        if not fused:
            return []
        order = sorted(fused, key=lambda key: (-fused[key], int(key)))
        marks = ",".join("?" * len(order))
        rows = {
            str(row["id"]): row
            for row in await self.store.rows(
                f"SELECT * FROM recording_passages WHERE id IN ({marks})",
                tuple(int(key) for key in order),
            )
        }
        return chosen([rows[key] for key in order if key in rows], known, ratio, tokens)

    async def by_words(self, question: str, among: list[str]) -> list[str]:
        terms = list(dict.fromkeys(words(question)))
        terms = [term for term in terms if term not in _STOP] or terms
        if not terms:
            return []
        match = " OR ".join('"' + term.replace('"', "") + '"' for term in terms)
        marks = ",".join("?" * len(among))
        rows = await self.store.rows(
            "SELECT p.id FROM recording_passages_fts f JOIN recording_passages p ON p.id=f.rowid "
            f"WHERE recording_passages_fts MATCH ? AND p.attachment_id IN ({marks}) "
            "ORDER BY bm25(recording_passages_fts),p.id LIMIT ?",
            (match, *among, NEAREST),
        )
        return [str(row["id"]) for row in rows]

    async def by_meaning(
        self,
        values: dict[str, Any],
        model: tuple[dict[str, Any], str],
        asked: Sequence[str],
        among: list[str],
    ) -> list[list[str]]:
        assert self.library is not None
        choice, name = model
        prefix = str(values.get("library.query_prefix") or "")
        vectors = await self.library.embed(choice, [prefix + question for question in asked], True)
        marks = ",".join("?" * len(among))
        out = []
        for vector in vectors:
            rows = await self.store.rows(
                "SELECT id,distance FROM (SELECT p.id,vec_distance_cosine(v.embedding,?) AS "
                "distance FROM recording_vectors v JOIN recording_passages p ON p.id=v.passage_id "
                f"WHERE v.model=? AND p.attachment_id IN ({marks})) WHERE distance<? "
                "ORDER BY distance,id LIMIT ?",
                (vector, name, *among, FAR, NEAREST),
            )
            out.append([str(row["id"]) for row in rows])
        return out


def stretch(row: dict[str, Any]) -> Stretch:
    return Stretch(row["ord"], row["first"], row["last"], row["text"], row["starts"], row["ends"])


def chosen(
    ranked: Sequence[dict[str, Any]], known: dict[str, Recording], ratio: float, tokens: int
) -> list[Found]:
    """The best passages that fit, each recording's in the order they were said."""
    each = EACH if len(known) > 1 else EACH * 2
    found: dict[str, Found] = {}
    used = 0
    for row in ranked:
        cost = math.ceil(len(row["text"]) * ratio) + 12
        if used + cost > tokens:
            continue
        one = found.get(row["attachment_id"])
        if one is None:
            if len(found) == MOST:
                continue
            one = found[row["attachment_id"]] = Found(known[row["attachment_id"]])
        if len(one.passages) < each:
            one.passages.append(stretch(row))
            used += cost
    for one in found.values():
        one.passages.sort(key=lambda passage: passage.ord)
    return list(found.values())
