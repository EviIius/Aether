"""Read-only catalog of recordings and transcripts for connected apps.

It reads the rows the transcription pipeline writes and never changes them. Nothing here logs
transcript text, titles or search terms.
"""

import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import PurePosixPath
from typing import Literal

from ..db import attachments
from ..db.core import Store
from ..errors import AppError
from ..meetings.notes import written
from ..transcribe.engine import Engine
from ..transcribe.glossary import GlossaryFile

PART_CHARS = 60_000  # About 15K tokens: under every client's tool-result limit.
PROMPT_CHARS = 400_000
RESOURCE_PAGE = 50
GLOSSARY_TERMS = 150

Version = Literal["best", "original", "raw"]

STATUS = {
    "queued": "waiting to be transcribed",
    "transcribing": "transcribing now",
    "failed": "transcription failed",
    "cancelled": "transcription cancelled",
    "none": "not transcribed",
}

LIST_SQL = """
SELECT id, filename, created_at, status, channels, duration_seconds, cleanup_status,
       cleanup_json, chat_id, chat_title,
       CASE WHEN best IS NULL THEN NULL WHEN trim(best) = '' THEN 0
            ELSE length(trim(best)) - length(replace(replace(trim(best), ' ', ''), char(10), ''))
                 + 1
       END AS words
FROM (
  SELECT a.id, a.filename, a.created_at, t.status, t.channels, t.duration_seconds,
         t.cleanup_status, t.cleanup_json, m.chat_id, c.title AS chat_title,
         replace(CASE WHEN t.cleanup_status = 'ready' AND t.cleaned_text IS NOT NULL
                      THEN t.cleaned_text ELSE t.text END, char(10) || char(10), char(10)) AS best
  FROM attachments a
  LEFT JOIN transcripts t ON t.attachment_id = a.id
  LEFT JOIN messages m ON m.id = a.message_id
  LEFT JOIN chats c ON c.id = m.chat_id
  WHERE a.kind = 'audio'
)
ORDER BY created_at DESC, id DESC
"""

SEARCH_SQL = """
SELECT id, best FROM (
  SELECT a.id, a.filename, coalesce(c.title, '') AS chat_title,
         CASE WHEN t.cleanup_status = 'ready' AND t.cleaned_text IS NOT NULL
              THEN t.cleaned_text ELSE t.text END AS best
  FROM attachments a
  JOIN transcripts t ON t.attachment_id = a.id
  LEFT JOIN messages m ON m.id = a.message_id
  LEFT JOIN chats c ON c.id = m.chat_id
  WHERE a.kind = 'audio' AND t.status = 'ready'
)
WHERE {condition}
"""


COLUMNS = ("best", "filename", "chat_title")
ESC = "'\\'"
LATEST = {"", "latest", "last", "newest", "most recent"}
# A recording time in a file name: 2026-12-03_150214_000, 20261203-150214,
# "2026-12-03 at 3.02.14 PM", or a bare 2026-12-03.
STAMP = re.compile(
    r"(?<!\d)(20\d\d)[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])"
    r"(?:(?:[ _T-]+|\s+at\s+)([01]?\d|2[0-3])[.:_-]?([0-5]\d)(?:[.:_-]?([0-5]\d))?"
    r"(?:\s*([AaPp][Mm]))?)?(?!\d)"
)


class Refusal(Exception):
    """A request the catalog can't serve; the message is written for the model to read."""


def plain(value: str | None) -> str:
    """One line of display text: control characters and runs of whitespace become one space."""
    return " ".join(
        "".join(" " if ord(c) < 32 or ord(c) == 127 else c for c in value or "").split()
    )


@dataclass(frozen=True)
class Recording:
    id: str
    filename: str
    created_at: str
    status: str
    duration: float | None
    words: int | None
    cleaned_by: str | None
    cleaned: bool
    split: bool
    chat_title: str | None
    recorded: datetime | None = None  # From the file name, in the Mac's local time.
    exact: bool = False  # The file name gave a time of day, not just a date.
    about: str = ""  # What its notes are titled, when it has some.

    @property
    def title(self) -> str:
        return plain(PurePosixPath(self.filename).stem) or "Recording"

    @property
    def added(self) -> datetime:
        return local(self.created_at)

    @property
    def moment(self) -> datetime:
        """When it happened: recorded if the file name says, otherwise added."""
        return self.recorded or self.added

    @property
    def ready(self) -> bool:
        return self.status == "ready"

    def haystack(self) -> str:
        return f"{self.about} {self.title} {self.chat_title or ''}".casefold()


def local(stamp: str) -> datetime:
    moment = datetime.fromisoformat(stamp)
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone()


def when(moment: datetime) -> str:
    hour = moment.hour % 12 or 12
    meridiem = "AM" if moment.hour < 12 else "PM"
    return f"{moment:%a} {moment.day} {moment:%b %Y}, {hour}:{moment:%M} {meridiem}"


def day(moment: datetime) -> str:
    return f"{moment:%a} {moment.day} {moment:%b %Y}"


def recorded_at(filename: str, added: datetime) -> tuple[datetime, bool] | None:
    """The recording time a file name carries, if it's plausible (not after it was added)."""
    match = STAMP.search(PurePosixPath(filename).stem)
    if not match:
        return None
    year, month, date_, hour, minute, second, meridiem = match.groups()
    try:
        if hour is None:
            moment = datetime(int(year), int(month), int(date_), 12).astimezone()
        else:
            clock_hour = int(hour)
            if meridiem:
                if not 1 <= clock_hour <= 12:
                    return None
                clock_hour = clock_hour % 12 + (12 if meridiem.lower() == "pm" else 0)
            moment = datetime(
                int(year), int(month), int(date_), clock_hour, int(minute), int(second or 0)
            ).astimezone()
    except ValueError:
        return None
    if moment > added + timedelta(days=1):
        return None
    return moment, hour is not None


def length(seconds: float | None) -> str:
    if not seconds:
        return ""
    if seconds < 60:
        return f"{round(seconds)} s"
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60} min" if minutes % 60 else f"{minutes // 60} h"


def clock(seconds: float) -> str:
    whole = max(0, int(seconds))
    return f"{whole // 3600:02}:{whole // 60 % 60:02}:{whole % 60:02}"


def boundary(value: str, end: bool) -> datetime:
    """A date is a whole day in the Mac's local time; a date and time is exact."""
    text = value.strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            day = date.fromisoformat(text) + timedelta(days=1 if end else 0)
            return datetime.combine(day, time.min).astimezone()
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise Refusal(
            f"“{plain(value)[:40]}” isn't a date. Use YYYY-MM-DD or an ISO date and time."
        ) from None
    return moment if moment.tzinfo else moment.astimezone()


async def recordings(store: Store) -> list[Recording]:
    """Every recording, newest first, without loading any transcript text."""
    result = []
    titles = {key: one.title for key, one in (await written(store)).items()}
    for row in await store.rows(LIST_SQL):
        cleaned = row["cleanup_status"] == "ready"
        cleanup = json.loads(row["cleanup_json"] or "{}") if cleaned else {}
        model = cleanup.get("model") if isinstance(cleanup, dict) else None
        cleaned_by = plain(model.get("display_name")) if isinstance(model, dict) else ""
        stamp = recorded_at(row["filename"], local(row["created_at"]))
        result.append(
            Recording(
                id=row["id"],
                filename=row["filename"],
                created_at=row["created_at"],
                status=row["status"] or "none",
                duration=row["duration_seconds"],
                words=row["words"],
                cleaned_by=cleaned_by or None,
                cleaned=cleaned,
                split=row["channels"] == "split",
                chat_title=plain(row["chat_title"]) or None,
                recorded=stamp[0] if stamp else None,
                exact=stamp[1] if stamp else False,
                about=titles.get(row["id"], ""),
            )
        )
    result.sort(key=lambda r: r.moment, reverse=True)  # Stable: ties keep the newest added.
    return result


def facts(recording: Recording) -> str:
    added = recording.added
    if recording.recorded is None:
        parts = [f"added {when(added)}"]
    else:
        stamp = when(recording.recorded) if recording.exact else day(recording.recorded)
        parts = [f"recorded {stamp}"]
        if not recording.exact or abs(recording.recorded - added) > timedelta(hours=1):
            parts.append(f"added {when(added)}")
    if recording.duration:
        parts.append(length(recording.duration))
    if recording.ready:
        if recording.words is not None:
            parts.append(f"{recording.words:,} words")
        if recording.cleaned:
            parts.append("cleaned up")
        if recording.split:
            parts.append("speakers labelled")
    else:
        parts.append(STATUS.get(recording.status, recording.status))
    return " · ".join(parts)


def entry(number: int, recording: Recording) -> list[str]:
    detail = [f"id: {recording.id}"]
    if recording.about:  # Files are often called by their time alone.
        detail.append(f"file: {recording.title}")
    if recording.chat_title:
        detail.append(f"chat: {recording.chat_title}")
    title = recording.about or recording.title
    return [f"{number}. {title} — {facts(recording)}", "   " + " · ".join(detail)]


async def listing(
    store: Store, query: str, since: str | None, until: str | None, limit: int
) -> str:
    start = boundary(since, False) if since else None
    end = boundary(until, True) if until else None
    words = query.casefold().split()
    everything = await recordings(store)
    found = [
        r
        for r in everything
        if all(w in r.haystack() for w in words)
        and (start is None or r.moment >= start)
        and (end is None or r.moment < end)
    ]
    now = datetime.now().astimezone()
    if not everything:
        return "There are no recordings in Aether yet."
    if not found:
        return "No recordings match. Try fewer words or a wider date range."
    shown = found[:limit]
    filtered = " that match" if words or start or end else ""
    lines = [
        f"{len(shown)} of {len(found)} recordings{filtered}, newest first. Times are the "
        f"Mac's local time (now {when(now)}); “recorded” comes from the file name, “added” is "
        "when it reached Aether."
    ]
    for number, recording in enumerate(shown, 1):
        lines += entry(number, recording)
    if len(found) > limit:
        lines.append(
            f"Only the newest {limit} are shown. Narrow with query, since or until, "
            "or raise limit (up to 50)."
        )
    return "\n".join(lines)


def terms_of(query: str) -> list[str]:
    words = (w.strip(".,;:!?\"'()[]{}“”‘’") for w in query.casefold().split())
    return list(dict.fromkeys(w for w in words if len(w) > 1 or w.isdigit()))


def escape_like(value: str) -> str:
    return "%" + value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def excerpts(text: str, pattern: re.Pattern[str], limit: int = 3) -> list[str]:
    result: list[str] = []
    last = -1_000
    for match in pattern.finditer(text):
        if match.start() - last < 240:
            continue
        last = match.start()
        start, end = max(0, match.start() - 100), min(len(text), match.end() + 100)
        if start > 0:
            space = text.find(" ", start)
            start = space + 1 if 0 <= space < match.start() else start
        if end < len(text):
            space = text.rfind(" ", match.end(), end)
            end = space if space > match.end() else end
        piece = " ".join(text[start:end].split())
        result.append(("…" if start > 0 else "") + piece + ("…" if end < len(text) else ""))
        if len(result) == limit:
            break
    return result


async def search(store: Store, query: str, limit: int) -> str:
    terms = terms_of(query)
    if not terms:
        raise Refusal("Give at least one word to search for.")
    phrase = " ".join(query.split())
    params: list[object] = []
    if all(term.isascii() for term in terms):
        clauses = []
        for term in terms:
            clauses.append(f"({' OR '.join(f'{c} LIKE ? ESCAPE {ESC}' for c in COLUMNS)})")
            params += [escape_like(term)] * len(COLUMNS)
        condition = " OR ".join(clauses)
    else:
        condition = "1"  # SQLite's LIKE only folds ASCII case; scan everything instead.
    rows = await store.rows(SEARCH_SQL.format(condition=condition), tuple(params))
    catalog = {r.id: r for r in await recordings(store)}
    phrase_pattern = re.compile(re.escape(phrase), re.IGNORECASE) if len(terms) > 1 else None
    terms_pattern = re.compile("|".join(re.escape(t) for t in terms), re.IGNORECASE)
    scored = []
    for row in rows:
        recording = catalog.get(row["id"])
        if recording is None:
            continue
        text = row["best"] or ""
        folded = text.casefold()
        label = recording.haystack()
        present = sum(1 for t in terms if t in folded or t in label)
        if not present:
            continue
        phrases = len(phrase_pattern.findall(text)) if phrase_pattern else 0
        hits = sum(folded.count(t) for t in terms)
        titled = all(t in label for t in terms)
        pattern = phrase_pattern if phrases and phrase_pattern else terms_pattern
        rank = (present == len(terms), phrases, present, titled, hits, recording.moment)
        scored.append((rank, recording, phrases or hits, excerpts(text, pattern)))
    scored.sort(key=lambda item: item[0], reverse=True)
    complete = [item for item in scored if item[0][0]][:limit]
    partial = [item for item in scored if not item[0][0]][: limit - len(complete)]
    shown = plain(query)
    if not complete and not partial:
        return f"No transcript mentions “{shown}”. Try other words or list_recordings."
    lines = [
        f"{count(len(complete), 'recording')} {'mentions' if len(complete) == 1 else 'mention'} "
        f"“{shown}”, best matches first:"
        if complete
        else f"No recording mentions all of “{shown}”."
    ]
    number = 0
    for group in (complete, partial):
        if group is partial and partial:
            lines.append("Partial matches, with only some of the words:")
        for _, recording, hits, quotes in group:
            number += 1
            lines += entry(number, recording)
            where = count(hits, "mention") if hits else "title match"
            quoted = " · ".join(f"“{q}”" for q in quotes)
            lines.append("   " + where + (" · " + quoted if quoted else ""))
    return "\n".join(lines)


def count(number: int, noun: str) -> str:
    return f"{number:,} {noun}{'' if number == 1 else 's'}"


async def glossary(engine: Engine | None) -> list[str]:
    """The transcription glossary's preferred spellings, if the engine is set up."""
    if engine is None:
        return []
    try:
        value = await GlossaryFile(engine).read()
    except AppError:
        return []
    seen: dict[str, str] = {}
    for term in value.terms:
        clean = plain(term)[:60]
        if clean and clean.casefold() not in seen:
            seen[clean.casefold()] = clean
        if len(seen) == GLOSSARY_TERMS:
            break
    return list(seen.values())


async def find(store: Store, value: str, *, latest: bool = False) -> Recording:
    """Resolve an id, or words from a title or chat name.

    With `latest`, only transcribed recordings count, an empty value means the newest one, and
    several matches resolve to the newest. Otherwise several matches are refused with options.
    """
    everything = await recordings(store)
    text = value.strip()
    for recording in everything:
        if recording.id == text:
            return recording
    pool = [r for r in everything if r.ready] if latest else everything
    if latest and text.casefold() in LATEST:
        if not pool:
            raise Refusal("There are no transcribed recordings in Aether yet.")
        return pool[0]
    words = text.casefold().split()
    found = [r for r in pool if words and all(w in r.haystack() for w in words)]
    exact = [r for r in found if r.title.casefold() == text.casefold()]
    if len(exact) == 1:
        return exact[0]
    if found and (latest or len(found) == 1):
        return found[0]
    if found:
        options = "\n".join(line for i, r in enumerate(found[:5], 1) for line in entry(i, r))
        raise Refusal(
            f"Several recordings match “{plain(text)[:80]}”. Use one of these ids:\n{options}"
        )
    raise Refusal(
        f"No recording has the id or title “{plain(text)[:80]}”. "
        "Use list_recordings or search_transcripts to find it."
    )


def split(text: str, size: int = PART_CHARS) -> list[str]:
    """Cut long text at paragraph, line, sentence or word boundaries near `size`."""
    parts: list[str] = []
    rest = text
    while len(rest) > size:
        window = rest[:size]
        floor = int(size * 0.6)
        cut = -1
        for separator, keep in (("\n\n", 0), ("\n", 0), (". ", 1), (" ", 0)):
            index = window.rfind(separator)
            if index >= floor:
                cut = index + keep
                break
        if cut <= 0:
            cut = size
        parts.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    parts.append(rest)
    return parts


@dataclass(frozen=True)
class Reading:
    recording: Recording
    header: list[str]
    text: str


async def reading(
    store: Store,
    engine: Engine | None,
    recording: Recording,
    version: Version = "best",
    timestamps: bool = False,
) -> Reading:
    if not recording.ready:
        state = STATUS.get(recording.status, recording.status)
        raise Refusal(f"“{recording.title}” has no transcript to read yet ({state}).")
    value = await attachments.transcript(store, recording.id)
    cleaned = value.cleaned_text if recording.cleaned else None
    notes: list[str] = []
    if version == "raw":
        label = "raw: as transcribed, before glossary corrections"
    elif version == "original" or cleaned is None:
        label = "original: as transcribed, with glossary corrections"
        if version == "best":
            label += " (there's no cleaned-up version)"
    else:
        who = f" by {recording.cleaned_by}" if recording.cleaned_by else ""
        label = f"best: cleaned up{who}. version=original gives the transcript as recorded"
    text = value.raw_text if version == "raw" else value.text
    if version == "best" and cleaned is not None:
        text = cleaned
    if timestamps:
        lines = []
        for segment in value.segments:
            body = " ".join((segment.raw_text if version == "raw" else segment.text).split())
            if body:
                speaker = f"{plain(segment.speaker)}: " if segment.speaker else ""
                lines.append(f"[{clock(segment.start)}] {speaker}{body}")
        if lines:
            text = "\n".join(lines)
            if version == "best" and cleaned is not None:
                notes.append(
                    "Timestamps come with the original transcript, not the cleaned-up one."
                )
        else:
            notes.append("This transcript has no timestamps.")
    summary = facts(recording)
    header = [f"# {recording.title}", f"{summary[:1].upper()}{summary[1:]} · id {recording.id}"]
    if recording.chat_title:
        header.append(f"Chat: {recording.chat_title}")
    header.append(f"Version: {label}.")
    if recording.split:
        header.append("Speakers are labelled by audio channel.")
    header += notes
    terms = await glossary(engine)
    if terms:
        header.append("Spell these names and terms exactly as written: " + ", ".join(terms) + ".")
    return Reading(recording, header, text)


async def read(
    store: Store,
    engine: Engine | None,
    identifier: str,
    version: Version,
    timestamps: bool,
    part: int,
    size: int = PART_CHARS,
) -> tuple[str, Recording, int]:
    recording = await find(store, identifier)
    value = await reading(store, engine, recording, version, timestamps)
    parts = split(value.text, size)
    if part > len(parts):
        raise Refusal(
            f"“{recording.title}” has {len(parts)} part{'s' if len(parts) != 1 else ''}; "
            f"there is no part {part}."
        )
    header = list(value.header)
    if len(parts) > 1:
        header.append(f"Part {part} of {len(parts)}.")
    if not value.text.strip():
        body = "(No speech was transcribed in this recording.)"
    else:
        body = parts[part - 1]
    footer = (
        f"[End of part {part} of {len(parts)}. Call read_transcript with part={part + 1} "
        "for the next part.]"
        if part < len(parts)
        else "[End of transcript.]"
    )
    return "\n".join(header) + "\n\n" + body + "\n\n" + footer, recording, len(parts)


async def resources(store: Store, offset: int) -> tuple[list[Recording], int | None]:
    ready = [r for r in await recordings(store) if r.ready]
    page = ready[offset : offset + RESOURCE_PAGE]
    following = offset + RESOURCE_PAGE if offset + RESOURCE_PAGE < len(ready) else None
    return page, following


NOTES = (
    "Write detailed notes from this recording. Work only from the transcript below.\n\n"
    "- Summary: three to five sentences on what this was and what came out of it.\n"
    "- Notes by topic, in the order they came up. Keep the specifics: names, numbers, dates, "
    "systems and examples.\n"
    "- Decisions.\n"
    "- Action items: who, what, and by when if a date was said.\n"
    "- Open questions and anything left unresolved.\n\n"
    "If part of the transcript is garbled or unclear, say so instead of guessing. Don't add "
    "anything that wasn't said."
)


async def notes(store: Store, engine: Engine, value: str) -> tuple[str, Recording]:
    recording = await find(store, value, latest=True)
    content = await reading(store, engine, recording)
    text = content.text
    if len(text) > PROMPT_CHARS:
        text = (
            text[:PROMPT_CHARS]
            + "\n[The transcript continues; read the rest with read_transcript.]"
        )
    body = (
        NOTES + "\n\n" + "\n".join(content.header) + "\n\n<transcript>\n" + text + "\n</transcript>"
    )
    return body, recording
