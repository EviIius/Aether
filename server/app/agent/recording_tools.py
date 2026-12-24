"""The tools that look in the user's recordings (SPEC §F24): `list_recordings` by date and title,
`search_transcripts` by what was said, `read_transcript` for one of them. What they give back has
the times it was said, and each recording is a numbered source, so an answer can show the moment.
Only for models on this Mac; they never change anything."""

from __future__ import annotations

import re
from collections.abc import Sequence
from html import escape
from typing import TYPE_CHECKING

from pydantic import Field

from ..mcp import catalog
from ..mcp.catalog import Recording, Refusal
from ..meetings import lines as talk
from ..meetings.index import Found
from ..meetings.lines import Stretch
from ..schemas import Passage, Source
from .outcome import Arguments, Outcome, clean, part_size

if TYPE_CHECKING:
    from .loop import AgentRun

LISTED = re.compile(r"(?m)^\d+\. (.+) — |\b(?:file|chat): ([^·\n]+)")
AROUND = 180.0  # Seconds read on each side of a time that was asked for.
TIME = re.compile(r"^(?:(\d{1,2}):)?(\d{1,3}):(\d{2})$")


class ListRecordingsArgs(Arguments):
    query: str = Field(
        default="", max_length=200, description="Words from the recording's title or chat name."
    )
    since: str | None = Field(
        default=None, max_length=40, description="Only recordings from this date on (YYYY-MM-DD)."
    )
    until: str | None = Field(
        default=None, max_length=40, description="Only recordings up to this date (YYYY-MM-DD)."
    )
    limit: int = Field(default=10, ge=1, le=30, description="How many to list.")


class SearchTranscriptsArgs(Arguments):
    query: str = Field(
        min_length=1, max_length=200, description="What to look for: a topic, a name, a number."
    )
    also: list[str] = Field(
        default_factory=list,
        max_length=4,
        description="Other ways people may have put it, each in a few words.",
    )
    since: str | None = Field(
        default=None, max_length=40, description="Only recordings from this date on (YYYY-MM-DD)."
    )
    until: str | None = Field(
        default=None, max_length=40, description="Only recordings up to this date (YYYY-MM-DD)."
    )
    recording_id: str = Field(
        default="", max_length=200, description="Only in this recording. Leave empty for all."
    )


class ReadTranscriptArgs(Arguments):
    recording_id: str = Field(
        min_length=1,
        max_length=200,
        description="The id from list_recordings or search_transcripts.",
    )
    part: int = Field(default=1, ge=1, le=1000, description="Which part of a long transcript.")
    at: str = Field(
        default="",
        max_length=10,
        description="A time such as 12:34, to read only what was said around it.",
    )


def seen(agent: AgentRun, title: str, text: str) -> None:
    from .tools import shingles

    agent.kept.take(f"{title} {text}")
    agent.info.recordings = True
    agent.private |= shingles(text)


def elsewhere(agent: AgentRun, text: str) -> str:
    """What came up, or didn't, with where else to look. A model that doesn't think first asks
    the recordings who won the game last night; told this, it goes on to the web (Qwen4: 25 of
    30 times, 9 without), and to what was said for a question about that all the same."""
    if "web_search" not in agent.names:
        return text
    return text + (
        "\nRecordings hold only what was said around the user. For news, sports and other public "
        "facts, use web_search."
    )


# What the model gets -------------------------------------------------------------------------


def when(recording: Recording) -> str:
    if recording.recorded is not None and not recording.exact:
        return catalog.day(recording.recorded)
    return catalog.when(recording.moment)


def block(source: Source, recording: Recording, passages: Sequence[Passage]) -> str:
    """Passages of one recording, each after the time it begins at."""
    facts = {
        "id": str(source.n),
        "recording": clean(source.title),
        ("recorded" if recording.recorded else "added"): when(recording),
        "length": catalog.length(recording.duration),
        "recording_id": recording.id,
    }
    attrs = " ".join(
        f'{key}="{escape(value, quote=True)}"' for key, value in facts.items() if value
    )
    said = "\n\n".join(
        (f"[{talk.clock(passage.start)}] " if passage.start is not None else "")
        + clean(passage.text)
        for passage in passages
    )
    return f"<source {attrs}>\nCitation label: [{source.n}]\n\n{said}\n</source>"


async def issued(
    agent: AgentRun, recording: Recording, passages: Sequence[Stretch]
) -> tuple[Source, str]:
    """A recording's passages under its number, and as the model gets them."""
    chosen = [
        Passage(
            source_url=recording.id,
            ord=passage.ord,
            text=passage.text,
            start=passage.start,
            end=passage.end,
        )
        for passage in passages
    ]
    source = await agent.issue_document(
        Source(
            n=0,
            url=f"/meetings/{recording.id}",
            title=talk.called(recording),
            site_name=talk.called(recording),
            domain="",
            published_at=recording.moment.isoformat(),
            fetched_at=recording.created_at,
            kind="recording",
            document_id=recording.id,
            passages=chosen,
        )
    )
    seen(agent, source.title, " ".join(passage.text for passage in passages))
    return source, block(source, recording, chosen)


# The tools -----------------------------------------------------------------------------------


async def list_recordings(agent: AgentRun, args: ListRecordingsArgs) -> Outcome:
    agent.info.transcript_calls += 1
    try:
        text = await catalog.listing(agent.store, args.query, args.since, args.until, args.limit)
    except Refusal as refusal:
        return Outcome(str(refusal), "failed", "Not a date")
    listed = LISTED.findall(text)
    # Their names stay here too, but they tell nothing of what was said: the web stays open.
    agent.kept.take(" ".join(name or place for name, place in listed), read=False)
    shown = sum(bool(name) for name, _ in listed)
    detail = f"{shown} recording{'' if shown == 1 else 's'}"
    return Outcome(elsewhere(agent, clean(text)), detail=detail)


async def search_transcripts(agent: AgentRun, args: SearchTranscriptsArgs) -> Outcome:
    agent.info.transcript_calls += 1
    index = agent.agent.recordings
    assert index is not None
    try:
        among = await within(agent, args)
    except Refusal as refusal:
        return Outcome(str(refusal), "failed", "Nothing to look in")
    if not among:
        return Outcome(
            elsewhere(agent, "There are no recordings in that time."), detail="No recordings"
        )
    questions = [args.query, *(other[:200] for other in args.also)]
    found = await index.search(agent.values, questions, among, agent.context.ratio)
    if not found:
        missing = (
            f"Nothing in {catalog.count(len(among), 'recording')} matches. Try other words, or "
            "list_recordings."
        )
        return Outcome(elsewhere(agent, missing), detail="No matches")
    return await shown(agent, found)


async def within(agent: AgentRun, args: SearchTranscriptsArgs) -> list[Recording]:
    if args.recording_id:
        return [await catalog.find(agent.store, args.recording_id)]
    start = catalog.boundary(args.since, False) if args.since else None
    end = catalog.boundary(args.until, True) if args.until else None
    return [
        recording
        for recording in await catalog.recordings(agent.store)
        if recording.ready
        and (start is None or recording.moment >= start)
        and (end is None or recording.moment < end)
    ]


async def shown(agent: AgentRun, found: Sequence[Found]) -> Outcome:
    blocks, numbers = [], []
    for one in found:
        source, text = await issued(agent, one.recording, one.passages)
        blocks.append(text)
        numbers.append(source.n)
    titles = [talk.called(one.recording) for one in found]
    return Outcome(
        "\n".join(blocks),
        detail=titles[0] if len(titles) == 1 else f"{len(titles)} recordings",
        sources=list(dict.fromkeys(numbers)),
    )


def seconds(value: str) -> float | None:
    match = TIME.match(value.strip().strip("[]"))
    return int(match[1] or 0) * 3600 + int(match[2]) * 60 + int(match[3]) if match else None


async def read_transcript(agent: AgentRun, args: ReadTranscriptArgs) -> Outcome:
    agent.info.transcript_calls += 1
    index = agent.agent.recordings
    assert index is not None
    try:
        recording = await catalog.find(agent.store, args.recording_id)
        if not recording.ready:
            state = catalog.STATUS.get(recording.status, recording.status)
            raise Refusal(f"“{recording.title}” has no transcript to read yet ({state}).")
    except Refusal as refusal:
        return Outcome(str(refusal).split("\n")[0], "failed", "Not found or not ready")
    passages = await index.passages(recording.id)
    if not passages:
        return Outcome("No speech was transcribed in this recording.", detail=recording.title)
    if args.at:
        at = seconds(args.at)
        near = [
            passage
            for passage in passages
            if at is not None
            and passage.start is not None
            and passage.start <= at + AROUND
            and (passage.end or passage.start) >= at - AROUND
        ]
        if not near:
            return Outcome(f"Nothing was said around {args.at[:10]}.", "failed", "No such time")
        source, text = await issued(agent, recording, near)
        return Outcome(
            text,
            detail=f"{source.title} · around {args.at}",
            sources=[source.n],
            label=source.title,
        )
    parts = parted(passages, part_size(agent))
    if args.part > len(parts):
        return Outcome(f"That recording has {len(parts)} parts.", "failed", "No such part")
    source, text = await issued(agent, recording, parts[args.part - 1])
    more = (
        f"\n(Part {args.part} of {len(parts)}. Read part {args.part + 1} for what was said next.)"
        if args.part < len(parts)
        else ""
    )
    names = await catalog.glossary(
        agent.agent.transcription.engine if agent.agent.transcription else None
    )
    spelled = f"\nSpell these names and terms as written here: {', '.join(names)}." if names else ""
    of = f" · part {args.part} of {len(parts)}" if len(parts) > 1 else ""
    return Outcome(
        text + more + clean(spelled),
        detail=source.title + of,
        sources=[source.n],
        label=source.title,
    )


def parted(passages: Sequence[Stretch], size: int) -> list[list[Stretch]]:
    parts: list[list[Stretch]] = [[]]
    used = 0
    for passage in passages:
        if parts[-1] and used + len(passage.text) > size:
            parts.append([])
            used = 0
        parts[-1].append(passage)
        used += len(passage.text) + 12
    return parts
