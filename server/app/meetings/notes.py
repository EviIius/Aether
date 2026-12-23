"""What was written down about a recording: the notes an answer gave, by Aether itself (SPEC §F12)
or because Jake asked in the recording's chat, and what stands in their registers (§F14)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

from ..db.core import Store
from ..office import intent
from ..office.days import undated
from ..office.naming import OPENING

GIST = 240
LISTED = re.compile(r"(?m)^\s*(?:[-*+]|\d+[.)])\s+(.*)$")
NOBODY = re.compile(r"(?i)(?:not (?:stated|said|given)|none|n/a|tbd|[-–—]*)$")
# Every answer in a chat with a recording that could be notes, and the recordings sent before it.
ASKED = """
SELECT m.id AS message_id, m.chat_id, m.content, json_extract(m.document_json, '$.notes') AS notes,
       p.content AS asked, a.id AS recording, a.message_id AS sent_with
FROM attachments a
JOIN messages u ON u.id=a.message_id
JOIN messages p ON p.chat_id=u.chat_id AND p.role='user' AND p.created_at>=u.created_at
JOIN messages m ON m.parent_id=p.id AND m.role='assistant' AND m.status='complete'
WHERE a.kind='audio' AND m.content LIKE '%#%'
ORDER BY m.created_at, u.created_at
"""
MADE = """
SELECT n.attachment_id AS recording, m.id AS message_id, m.chat_id, m.content
FROM meeting_notes n JOIN messages m ON m.id=n.message_id WHERE n.status='ready'
"""


@dataclass
class Action:
    owner: str
    what: str
    when: str = ""


@dataclass
class Written:
    chat_id: str
    message_id: str
    text: str
    title: str = ""
    gist: str = ""
    decisions: list[str] = field(default_factory=list)
    actions: list[Action] = field(default_factory=list)


async def written(store: Store) -> dict[str, Written]:
    """The latest notes of each recording that has some."""
    found: dict[str, Written] = {}
    for row in await store.rows(MADE):
        found[row["recording"]] = of(row["chat_id"], row["message_id"], row["content"])
    answers: dict[str, dict[str, list[str]]] = {}
    texts: dict[str, tuple[str, str]] = {}
    for row in await store.rows(ASKED):
        # Answers from before they said so themselves were notes when notes were asked for.
        if not (row["notes"] or "notes" in intent.guides(row["asked"])):
            continue
        # Sent with the request, or else the last ones sent before it.
        sent = answers.setdefault(row["message_id"], {})
        sent.setdefault(row["sent_with"], []).append(row["recording"])
        texts[row["message_id"]] = (row["chat_id"], row["content"])
    for message_id, sent in answers.items():
        chat_id, text = texts[message_id]
        for recording in list(sent.values())[-1]:
            found[recording] = of(chat_id, message_id, text)
    return found


def of(chat_id: str, message_id: str, text: str) -> Written:
    return Written(
        chat_id,
        message_id,
        text,
        title_of(text),
        gist_of(text),
        [row[0] for row in register(text, "decisions")[1] if row[0]],
        actions_of(text),
    )


def plain(text: str) -> str:
    """Words without their marks."""
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(\*\*|__|`|~~)", "", text)
    return " ".join(re.sub(r"(?<!\w)[*_]|[*_](?!\w)", "", text).split())


def title_of(text: str) -> str:
    """The notes' title without a date, which the list shows anyway, and without "Detailed
    notes:", which older ones begin with."""
    match = re.search(r"(?m)^#\s+(.+)$", text)
    title = plain(match[1]) if match else ""
    return (undated(OPENING.sub("", title)) or title).strip(" -–—:")[:120]


def sections(text: str) -> Iterator[tuple[str, list[str]]]:
    """Each heading's words with the lines under it, without figures."""
    title, fenced = "", False
    lines: list[str] = []
    for line in text.split("\n"):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if fenced:
            continue
        if heading := re.match(r"^#{1,6}\s+(?:\d+(?:\.\d+)*[.)]?\s+)?(.*)$", line):
            yield title, lines
            title, lines = plain(heading[1]).casefold(), []
        else:
            lines.append(line)
    yield title, lines


def gist_of(text: str) -> str:
    """What it came to: the first points of the notes' summary, the paragraph that older ones
    begin with, or the first one there is."""
    first = ""
    for title, lines in sections(text):
        about = "summary" in title or "at a glance" in title
        for paragraph in "\n".join(lines).split("\n\n"):
            words = paragraph.strip()
            if about and (points := LISTED.findall(words)):
                one = plain(points[0])
                more = len(points) > 1 and len(one) < GIST // 2
                return short(f"{one} {plain(points[1])}" if more else one)
            if not words or re.match(r"^[|>]", words) or LISTED.match(words):
                continue
            if about:
                return short(plain(words))
            first = first or plain(words)
            break
    return short(first)


def short(text: str) -> str:
    if len(text) <= GIST:
        return text
    cut = text[:GIST]
    end = max(cut.rfind(". "), cut.rfind("? "))
    return cut[: end + 1] if end > GIST // 3 else cut.rsplit(" ", 1)[0].rstrip(",;:") + "…"


def register(text: str, name: str) -> tuple[list[str], list[list[str]]]:
    """One of the notes' tables: its column names in lower case, and its rows. A list counts as
    rows with one cell."""
    names: list[str] = []
    out: list[list[str]] = []
    for title, lines in sections(text):
        if not title.startswith(name):
            continue
        table = [line for line in lines if line.lstrip().startswith("|")]
        if not table:
            out += [[plain(point)] for point in LISTED.findall("\n".join(lines))]
            continue
        rows = [
            [plain(cell) for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
            for line in table
        ]
        names = [cell.casefold() for cell in rows[0]]
        out += [row for row in rows[1:] if not all(set(cell) <= set("-: ") for cell in row)]
    return names, out


def actions_of(text: str) -> list[Action]:
    """Who does what, whichever way round the table is: "Action | Owner | When" now, "Owner |
    Action | When" in older notes."""
    names, rows = register(text, "action items")

    def column(*called: str) -> int:
        return next((n for n, name in enumerate(names) if name in called), -1)

    who, what = column("owner", "who"), column("action", "what", "task")
    when = column("when", "due", "by when", "deadline")
    if names and (who < 0 or what < 0):
        return []
    out = []
    for row in rows:
        cells = [*row, *[""] * (len(names) - len(row))]
        if not names:  # A list: nobody said who.
            out.append(Action("", cells[0]))
        elif cells[what]:
            due = cells[when] if when >= 0 else ""
            out.append(Action(cells[who], cells[what], "" if NOBODY.match(due) else due))
    return out
