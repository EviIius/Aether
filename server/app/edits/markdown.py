"""Changes to Markdown: notes and documents that a model wrote in a chat, and .md files. A model
changes the text itself, line by line; Jake sees the words of the document, without the signs,
and an answer's changes in the Word file that's made from it."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from typing import Literal

from ..office import template
from ..office.markdown import (
    ALERT,
    ALERT_KINDS,
    ALERT_TITLES,
    DIVIDER,
    FENCE,
    HEADING,
    ITEM,
    QUOTE,
    hide,
    inline,
    plain,
)
from ..office.markdown import cells as cells_of
from ..schemas import FileCell, FileChange, FileLook, FilePiece
from .lines import Line, Listing, short
from .marks import pieces
from .preview import Told
from .text import Change, composed

NUMBERED_ITEM = re.compile(r"^(\s*)(\d{1,3})([.)]\s+)(?=\S)")
WORDY = 24  # Characters of a cell that's more than a value.


@dataclass(frozen=True)
class Said:
    """A line of Markdown as the document says it."""

    words: str
    look: FileLook = ""
    row: tuple[str, ...] = ()  # The cells of a table's row.

    @property
    def shown(self) -> str:
        return " · ".join(cell for cell in self.row if cell) if self.row else self.words


def words(text: str) -> str:
    return " ".join(plain(inline(hide(text))).split())


def said(text: str) -> Said:
    line = text.strip()
    if quote := QUOTE.match(line):
        line = quote[1].strip()
    if FENCE.match(line) or (DIVIDER.match(line) and "|" in line):
        return Said("")
    if alert := ALERT.match(line):
        kind = alert[1].lower()
        return Said(words(alert[2]) or ALERT_TITLES[ALERT_KINDS.get(kind, kind)], "heading")
    if line.startswith("|"):
        row = tuple(words(cell) for cell in cells_of(line))
        return Said(" ".join(row).strip(), row=row)
    if heading := HEADING.match(line):
        return Said(words(heading[2] or ""), "heading")
    if item := ITEM.match(line):
        return Said(words(item[4] or ""), "bullet")
    return Said(words(line))


def after(line: Line, change: Change) -> str:
    return "".join(run["text"] for run in composed(line, [change]))


def columns(listing: Listing, line: Line) -> list[str]:
    """What the columns of the table a line stands in are called."""
    index = listing.lines.index(line)
    while index > 0 and listing.lines[index - 1].text.lstrip().startswith("|"):
        index -= 1
    return list(said(listing.lines[index].text).row)


def row(heads: list[str], before: Iterable[str], fresh: Iterable[str]) -> list[FileCell]:
    old, new = list(before), list(fresh)
    size = max(len(old), len(new))
    heads, old, new = ([*one, *[""] * size][:size] for one in (heads, old, new))
    return [
        FileCell(cell="", label=head or "Cell", head=head, before=a, after=b)
        for head, a, b in zip(heads, old, new, strict=True)
    ]


def seen(listing: Listing, change: Change) -> FileChange | None:
    """A change as its row on the card; None where only signs change, which it can't show."""
    line = next(line for line in listing.lines if line.id == change["line"])
    place = template.NUMBERED.sub("", str(change["place"]))
    if change["do"] == "words":
        was, now = said(line.text), said(after(line, change))
        if was.row and len(was.row) == len(now.row):
            found = [
                cell
                for cell in row(columns(listing, line), was.row, now.row)
                if cell.before != cell.after
            ]
            first, title = short(was.row[0]), HEADING.match(listing.lines[0].text)
            if title and place == short(title[2] or ""):
                place = ""  # Above the first section: the row says enough.
            place = f"{place} · {first}" if place and first else place or first
            if len(found) == 1 and min(len(found[0].before), len(found[0].after)) > WORDY:
                told = pieces(found[0].before, found[0].after)  # A sentence, word by word.
                return FileChange(id=0, kind="change", place=place, pieces=told)
            return FileChange(id=0, kind="change", place=place, cells=found) if found else None
        if was.shown == now.shown:
            return None
        return FileChange(id=0, kind="change", place=place, pieces=pieces(was.shown, now.shown))
    kind: Literal["add", "remove"] = "add" if change["do"] == "add" else "remove"
    texts = [one["text"] for one in change["lines"]] if kind == "add" else [line.text]
    lines = [one for one in map(said, texts) if one.words]
    if not lines:
        return None
    if len(lines) == 1 and lines[0].row:
        cells = lines[0].row
        found = row(columns(listing, line), *(((), cells) if kind == "add" else (cells, ())))
        return FileChange(id=0, kind=kind, place=place, cells=found)
    return FileChange(
        id=0,
        kind=kind,
        place=place,
        pieces=[
            FilePiece(
                kind="in" if kind == "add" else "out", text="\n".join(one.shown for one in lines)
            )
        ],
        looks=[one.look for one in lines],
    )


def finished(text: str, notes: bool) -> str:
    """An answer after changes to it: no holes where lines went, its numbered lists counting on,
    and in notes the headings numbered as they stand now."""
    text = re.sub(r"\n{3,}", "\n\n", text.replace("\r\n", "\n")).strip() + "\n"
    text = counted(text)
    return template.renumbered(text) if notes else text


def counted(text: str) -> str:
    """Numbered lists as they count now: 1, 2, 4 is 1, 2, 3."""
    out: list[str] = []
    numbers: dict[int, int] = {}  # The last number at each depth of the list we're in.
    fenced = False
    for line in text.split("\n"):
        if FENCE.match(line):
            fenced = not fenced
        item = None if fenced else NUMBERED_ITEM.match(line)
        if item:
            depth = len(item[1])
            numbers = {deep: number for deep, number in numbers.items() if deep <= depth}
            number = numbers.get(depth, int(item[2]) - 1) + 1
            numbers[depth] = number
            line = f"{item[1]}{number}{item[3]}{line[item.end() :]}"
        elif line.strip() and not line.startswith((" ", "\t")):
            numbers = {}
        out.append(line)
    return "\n".join(out)


# In the Word file --------------------------------------------------------------------------


def planned(
    listing: Listing, plan: Iterable[Told | tuple[Line, Change]]
) -> Iterator[Told | tuple[Line, Change]]:
    """The lines of the Markdown as the Word file's paragraphs: a table's row is one for each
    of its cells, and what only draws the page is none."""
    before = {line.id: line.text for line in listing.lines}
    fenced = False
    for one in plan:
        text = one.text if isinstance(one, Told) else one[0].text
        if FENCE.match(text):
            fenced = not fenced
            continue
        now = said(text)
        if fenced or not now.words:
            continue
        if not isinstance(one, Told):
            # A row that goes leaves no paragraph of its own to show it at.
            yield replace(one[0], text=now.words, row=(1, 1) if now.row else None), one[1]
            continue
        was = said(before[one.line]) if one.pieces and one.line else Said("")
        if not now.row:
            yield replace(one, text=now.words, pieces=marked(one, was.words, now.words))
            continue
        for index, cell in enumerate(now.row):
            old = was.row[index] if index < len(was.row) else ""
            line = one.line if index == 0 else ""
            yield replace(one, text=cell, line=line, pieces=marked(one, old, cell))


def marked(one: Told, was: str, now: str) -> list[FilePiece] | None:
    if one.pieces is None or was == now:
        return None
    return [FilePiece(kind="in", text=now)] if one.new and now else pieces(was, now)
