"""A second look at who owns each action item, after the notes are written.

Transcripts carry no speaker labels, so the owner of an action is the part of local notes most
likely to be wrong. One extra call to the same model gets only that job: find where each action
was taken on, quote it, and say who said it. The host then changes only the Owner cell of a row
the model names (spacing aside), so the check can fix an owner but can't rewrite the notes.
Measured on five real meetings (SPEC §F14): four owners fixed, none made wrong.
"""

from __future__ import annotations

import json
import re

CHECK = """You check the owners of action items in meeting notes against the meeting's \
transcript. The transcript has no speaker labels.

You get the transcript and the draft notes written from it. Look only at the rows of the \
draft's Action items table.

For each row, find the moment in the transcript where someone takes the action on or is \
given it, and quote that sentence. Then work out who said it, from the turns around it:
- "I'll take that", "I'll follow up", "I'll get you access": the speaker owns it. The speaker \
is whoever was talking just before, carrying on, not the person they are talking to.
- "Priya, can you take this one?" followed by "Yeah, that's fine": Priya owns it.
- A name inside a sentence is usually the person being spoken to, not the speaker.
- Someone who needs the thing done ("we don't have access") does not own the action to get it.

Reply with only a JSON array, one entry per row whose owner is wrong:
[{"line": "<the table row, copied exactly>", "fixed": "<the same row with the right owner>", \
"quote": "<the sentence from the transcript>", "why": "<under 20 words>"}]
Change only the Owner cell. Use "Not assigned" when the transcript doesn't show who took it. \
If every owner is right, reply []."""
ASK = "The transcript:\n\n{source}\n\nThe draft notes:\n\n{draft}"
OWNER_LIMIT = 80


def rows(text: str) -> list[str]:
    """The data rows of the notes' Action items table."""
    return [row for row, _ in _table(text)]


def _table(text: str) -> list[tuple[str, int]]:
    """Those rows, each with the place of its Owner cell."""
    found: list[tuple[str, int]] = []
    inside, owner = False, None
    for line in text.split("\n"):
        if line.startswith("#"):
            title = re.sub(r"^#+\s*(?:\d+(?:\.\d+)*[.)]?\s+)?", "", line).strip().casefold()
            inside, owner = title.startswith("action items"), None
        elif inside and line.lstrip().startswith("|"):
            cells = _cells(line)
            named = [place for place, cell in enumerate(cells) if cell.casefold() == "owner"]
            if owner is None:
                owner = named[0] if named else None
            elif not all(set(cell) <= set("-: ") for cell in cells) and owner < len(cells):
                found.append((line, owner))
    return found


def _cells(row: str) -> list[str]:
    return [cell.strip() for cell in row.strip().strip("|").split("|")]


def parse(raw: str) -> list[dict[str, object]]:
    """The model's corrections, or none when its reply isn't the JSON asked for."""
    start, end = raw.find("["), raw.rfind("]")
    if start < 0 or end < start:
        return []
    try:
        value = json.loads(raw[start : end + 1])
    except ValueError:
        return []
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _key(cells: list[str]) -> tuple[str, ...]:
    """Cells compared the way a model copies them: spacing and case don't count."""
    return tuple(" ".join(cell.split()).casefold() for cell in cells)


def apply(text: str, raw: str) -> tuple[str, int]:
    """The notes with corrected owners, and how many changed. A correction counts only when
    its row is in the Action items table, whatever the spacing the model copied it with, and
    nothing but the Owner cell differs."""
    table = _table(text)
    changed = 0
    for fix in parse(raw):
        line, fixed = fix.get("line"), fix.get("fixed")
        if not isinstance(line, str) or not isinstance(fixed, str):
            continue
        old, new = _cells(line), _cells(fixed)
        found = next(
            ((n, row, at) for n, (row, at) in enumerate(table) if _key(_cells(row)) == _key(old)),
            None,
        )
        if found is None or len(old) != len(new) or len(old) < 2:
            continue
        number, row, at = found
        owner = " ".join(new[at].split())
        others = (_key(old[:at] + old[at + 1 :]), _key(new[:at] + new[at + 1 :]))
        if (
            others[0] != others[1]
            or not owner
            or owner.casefold() == old[at].casefold()
            or len(owner) > OWNER_LIMIT
        ):
            continue
        cells = _cells(row)
        cells[at] = owner
        fresh = "| " + " | ".join(cells) + " |"
        text = text.replace(row, fresh, 1)
        table[number] = (fresh, at)
        changed += 1
    return text, changed
