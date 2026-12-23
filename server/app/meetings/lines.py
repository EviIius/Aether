"""A transcript as lines that know when they were said: what is shown, searched and cited.

Transcription keeps a text (cleaned up, when that was asked for) and segments with times. The
clean-up keeps every word in its order, so walking both side by side gives each line of the best
text its time.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from ..mcp.catalog import STAMP, Recording
from ..schemas import Transcript, TranscriptSegment

LONG = 420  # Characters of a line: a longer paragraph becomes several.
LONGEST = 700  # Of a sentence. Where nobody made a full stop it's cut between words.
PASSAGE = 750  # Characters of a passage: about three quarters of a minute of talk.
PAUSE = 45.0  # Seconds without a word: what comes after is another subject.
AHEAD = 40  # How many spoken words may be missing from the text in one place.
WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
SPEAKER = re.compile(r"^([^\n:]{1,40}): ")
SENTENCE = re.compile(r"(?<=[.!?…])\s+")


@dataclass(frozen=True)
class Line:
    n: int
    text: str
    speaker: str = ""
    start: float | None = None
    end: float | None = None


@dataclass(frozen=True)
class Stretch:
    """A few lines that belong together: what a search finds and an answer cites."""

    ord: int
    first: int  # Its lines.
    last: int
    text: str
    start: float | None = None
    end: float | None = None


def called(recording: Recording) -> str:
    """What a recording is about: its notes' title, or its file name without the date and time
    in it, which stand beside it everywhere. A recorder that numbers its files ("2026-12-14
    100500_000") leaves nothing that names it."""
    if recording.about:
        return recording.about
    name = " ".join(STAMP.sub(" ", recording.title).replace("_", " ").split()).strip(" -–—.,")
    if re.search(r"[^\W\d_]", name):
        return name
    at = recording.moment
    time = f", {at.hour % 12 or 12}:{at:%M %p}" if recording.exact else ""
    return f"Recording, {at:%b} {at.day}{time}"


def clock(seconds: float) -> str:
    """12:34, or 1:02:03 from an hour on."""
    whole = max(0, int(seconds))
    hours, minutes = whole // 3600, whole // 60 % 60
    return f"{hours}:{minutes:02}:{whole % 60:02}" if hours else f"{minutes}:{whole % 60:02}"


def words(text: str) -> list[str]:
    return [found.replace("’", "'") for found in WORD.findall(text.casefold())]


def spoken(segments: Iterable[TranscriptSegment]) -> list[tuple[str, float]]:
    """Every word in the order it was said, with about when."""
    out: list[tuple[str, float]] = []
    for segment in segments:
        said = words(segment.text)
        length = max(0.0, segment.end - segment.start)
        out += [
            (word, segment.start + length * index / len(said)) for index, word in enumerate(said)
        ]
    return out


def matched(text: Sequence[str], said: Sequence[tuple[str, float]]) -> list[float | None]:
    """When each word of the text was said. Both run in the same order and differ in few
    words: where they part, the next place where they agree again is close by."""
    out: list[float | None] = []
    at = 0
    for index, word in enumerate(text):
        if at < len(said) and said[at][0] == word:
            out.append(said[at][1])
            at += 1
            continue
        ahead = text[index : index + 3]
        found = next(
            (
                step
                for step in range(at + 1, min(at + AHEAD, len(said) - len(ahead) + 1))
                if all(said[step + k][0] == other for k, other in enumerate(ahead))
            ),
            None,
        )
        if found is None:
            out.append(None)
        else:
            out.append(said[found][1])
            at = found + 1
    return out


def sentences(paragraph: str) -> list[str]:
    """A paragraph's sentences; talk without a full stop is cut between words."""
    out: list[str] = []
    for sentence in SENTENCE.split(" ".join(paragraph.split())):
        while len(sentence) > LONGEST:
            space = sentence.rfind(" ", 0, LONG)
            space = space if space > 0 else LONG
            out.append(sentence[:space])
            sentence = sentence[space:].strip()
        if sentence:
            out.append(sentence)
    return out


def lines(value: Transcript, split: bool = False) -> list[Line]:
    """The best version of a transcript, line by line. `split`: its speakers are labelled."""
    text = value.cleaned_text if value.cleaned_text is not None else value.text
    drafts: list[tuple[int, Line]] = []
    for paragraph, body in enumerate(re.split(r"\n\s*\n", text)):
        body, speaker = body.strip(), ""
        if split and (label := SPEAKER.match(body)):
            speaker, body = label[1].strip(), body[label.end() :]
        drafts += [(paragraph, Line(0, sentence, speaker)) for sentence in sentences(body)]
    times = iter(
        matched([w for _, draft in drafts for w in words(draft.text)], spoken(value.segments))
    )
    out: list[Line] = []
    latest, before = 0.0, -1
    for paragraph, draft in drafts:
        known = [time for time in (next(times) for _ in words(draft.text)) if time is not None]
        start = max(latest, known[0]) if known else None
        end = max(start, known[-1]) if known and start is not None else None
        paused = start is not None and start - latest > PAUSE
        latest = end if end is not None else latest
        last = out[-1] if out else None
        if (
            last is not None
            and paragraph == before
            and not paused
            and len(last.text) + 1 + len(draft.text) <= LONG
        ):
            out[-1] = replace(
                last,
                text=f"{last.text} {draft.text}",
                start=last.start if last.start is not None else start,
                end=end if end is not None else last.end,
            )
        else:
            out.append(replace(draft, n=len(out), start=start, end=end))
        before = paragraph
    return out


def stretches(found: Sequence[Line]) -> list[Stretch]:
    """Neighbouring lines put together into passages, each a self-contained bit of talk."""
    groups: list[list[Line]] = []
    size, until = 0, 0.0
    for line in found:
        paused = line.start is not None and line.start - until > PAUSE
        if not groups or paused or size + len(line.text) > PASSAGE:
            groups.append([])
            size = 0
        groups[-1].append(line)
        size += len(line.text) + 1
        until = line.end if line.end is not None else until
    # A short tail says little by itself.
    if len(groups) > 1 and sum(len(line.text) for line in groups[-1]) < PASSAGE // 5:
        before, tail = groups[-2][-1], groups[-1][0]
        if before.end is None or tail.start is None or tail.start - before.end <= PAUSE:
            groups[-2] += groups.pop()
    out = []
    for number, group in enumerate(groups):
        starts = [line.start for line in group if line.start is not None]
        ends = [line.end for line in group if line.end is not None]
        out.append(
            Stretch(
                number,
                group[0].n,
                group[-1].n,
                worded(group),
                starts[0] if starts else None,
                ends[-1] if ends else None,
            )
        )
    return out


def worded(group: Sequence[Line]) -> str:
    """Lines as text, with who speaks named when it changes."""
    out: list[str] = []
    speaker = ""
    for line in group:
        if line.speaker and line.speaker != speaker:
            out.append(f"{line.speaker}: {line.text}")
        elif out:
            out[-1] = f"{out[-1]} {line.text}"
        else:
            out.append(line.text)
        speaker = line.speaker
    return "\n".join(out)
