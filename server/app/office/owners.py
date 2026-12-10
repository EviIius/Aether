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
FIRST_CELL = re.compile(r"^(\s*\|\s*)([^|]*?)(\s*\|)")


def rows(text: str) -> list[str]:
    """The data rows of the notes' Action items table."""
    found: list[str] = []
    inside = False
    for line in text.split("\n"):
        if line.startswith("#"):
            inside = line.lstrip("#").strip().lower().startswith("action items")
            continue
        if inside and line.lstrip().startswith("|"):
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if cells and cells[0].lower() == "owner" or all(set(c) <= set("-: ") for c in cells):
                continue
            found.append(line)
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
    table = rows(text)
    changed = 0
    for fix in parse(raw):
        line, fixed = fix.get("line"), fix.get("fixed")
        if not isinstance(line, str) or not isinstance(fixed, str):
            continue
        old, new = _cells(line), _cells(fixed)
        owner = " ".join(new[0].split()) if new else ""
        target = next(
            (row for row in table if _key(_cells(row)) == _key(old) and len(old) > 1), None
        )
        if (
            target is None
            or len(old) != len(new)
            or _key(old[1:]) != _key(new[1:])
            or not owner
            or owner.casefold() == old[0].casefold()
            or len(owner) > OWNER_LIMIT
        ):
            continue
        match = FIRST_CELL.match(target)
        if not match:
            continue
        row = match.group(1) + owner + match.group(3) + target[match.end() :]
        text = text.replace(target, row, 1)
        table[table.index(target)] = row
        changed += 1
    return text, changed
