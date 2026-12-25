"""A Word document, a deck or a text file as numbered lines: what a model reads before it drafts
changes, and what its changes name. A line is a paragraph, or a line of a text file."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from ..files.word_runs import seen
from .marks import Run, show

SHORT = 60
MARKDOWN = re.compile(r"^(#{1,6})\s+(.+)$")


@dataclass
class Line:
    n: int
    id: str
    text: str
    runs: list[Run] = field(default_factory=list)
    tag: str = ""
    locked: bool = False
    place: str = ""  # What's said to Jake about where it is.
    heading: int = 0
    listed: bool = False  # A bullet or a numbered point.
    row: tuple[int, int] | None = None  # The table and the row it stands in.
    slide: int | None = None
    box: int = 0  # The text box it stands in, on a slide.

    @property
    def shown(self) -> str:
        return show(self.runs) if self.runs else self.text


@dataclass
class Listing:
    kind: str  # word, slides, text
    lines: list[Line]
    slides: list[str] = field(default_factory=list)  # Each slide's title.
    others: dict[int, list[str]] = field(default_factory=dict)  # A slide's tables, pictures…
    notes: dict[int, str] = field(default_factory=dict)

    def line(self, number: int) -> Line | None:
        return next((line for line in self.lines if line.n == number), None)

    def cells(self, line: Line) -> list[Line]:
        """The lines of a table row, a cell's first one for each cell."""
        found: dict[str, Line] = {}
        for other in self.lines:
            if other.row is not None and other.row == line.row:
                found.setdefault(other.tag, other)
        return list(found.values())

    def told(self) -> list[str]:
        """The lines as a model gets them. The empty ones are left out, except a table's cells:
        those are there to be filled."""
        out: list[str] = []
        slide, row = -1, None
        filled = {(line.row, line.tag) for line in self.lines if line.row and line.text.strip()}
        for line in self.lines:
            if line.slide is not None and line.slide != slide:
                out += [self.head(index) for index in range(slide + 1, line.slide + 1)]
                slide = line.slide
            words = line.shown.replace("\n", " / ")
            if not line.text.strip():
                if line.row is None or (line.row, line.tag) in filled:
                    continue
                filled.add((line.row, line.tag))
                words = "(empty)"
            if line.locked:
                words += " (can't be changed here)"
            if line.row is not None:
                cell = f"L{line.n} {words}"
                if line.row == row:
                    out[-1] += f" | {cell}"
                else:
                    out.append(f"[table {line.row[0]}, row {line.row[1]}] {cell}")
                row = line.row
                continue
            row = None
            out.append(f"L{line.n} " + (f"[{line.tag}] " if line.tag else "") + words)
        return out + [self.head(index) for index in range(slide + 1, len(self.slides))]

    def head(self, slide: int) -> str:
        """A slide's number, and what's on it besides its text."""
        also = ", ".join(self.others.get(slide, []))
        return f"--- Slide {slide + 1} ---" + (f" (also here, not as text: {also})" if also else "")


def listing(model: dict[str, Any]) -> Listing:
    kind = str(model["kind"])
    if kind == "word":
        return Listing(kind, placed(list(word(model["blocks"], [0], None))))
    if kind == "slides":
        return deck(model)
    lines = str(model["text"]).split("\n")
    return Listing("text", placed([text_line(n, line) for n, line in enumerate(lines, 1)]))


def text_line(n: int, text: str) -> Line:
    text = text.removesuffix("\r")
    title = MARKDOWN.match(text)
    return Line(n, f"l{n - 1}", text, heading=len(title[1]) if title else 0)


def runs_of(paragraph: dict[str, Any]) -> list[Run]:
    """Its words, and what's seen of what's kept among them: not what a tracked change took out,
    nor the signs of notes."""
    return [
        run
        for run in seen(paragraph["runs"])
        if run.get("text") and not run.get("gone") and run.get("note") is None
    ]


def word(
    blocks: list[dict[str, Any]], tables: list[int], row: tuple[int, int] | None, cell: str = ""
) -> Iterator[Line]:
    for block in blocks:
        if block["type"] == "table":
            if row is None:
                tables[0] += 1
            number = tables[0]
            for at, line in enumerate(block["rows"], 1):
                for index, inner in enumerate(line["cells"]):
                    if not inner["merged"]:
                        yield from word(
                            inner["blocks"], tables, row or (number, at), cell or f"cell {index}"
                        )
            continue
        runs = runs_of(block)
        marker = str(block["marker"])
        tag = (
            cell
            or (f"heading {block['heading']}" if block["heading"] else "")
            or ("" if not marker else "bullet" if not re.search(r"\w", marker) else marker)
        )
        yield Line(
            int(block["id"][1:]) + 1,
            block["id"],
            "".join(run["text"] for run in runs),
            runs,
            tag,
            # What's kept among its words would be lost with a model's.
            bool(block["locked"]) or any("kept" in run for run in block["runs"]),
            heading=0 if row else int(block["heading"]),
            listed=bool(marker),
            row=row,
        )


def deck(model: dict[str, Any]) -> Listing:
    lines: list[Line] = []
    titles: list[str] = []
    others: dict[int, list[str]] = {}
    tables = 0
    for slide in model["slides"]:
        index, title = int(slide["index"]), ""
        here = [shape for shape in slide["shapes"] if not shape.get("fixed")]
        kinds = [
            "picture" if shape["type"] == "picture" else str(shape.get("label") or "").lower()
            for shape in here
            if shape["type"] in ("picture", "other", "chart")
        ]
        others[index] = [
            f"{'an' if kind[0] in 'aeiou' else 'a'} {kind}"
            if (many := kinds.count(kind)) == 1
            else f"{many} {kind}s"
            for kind in dict.fromkeys(kinds)
            if kind
        ]
        # Its paragraphs with the row and the cell they stand in, if they're in a table.
        written: list[tuple[int, dict[str, Any], tuple[int, int] | None, str]] = []
        for box, shape in enumerate(here):
            written += [(box, one, None, "") for one in shape.get("paragraphs", [])]
            tables += "rows" in shape
            for at, row in enumerate(shape.get("rows", []), 1):
                for number, cell in enumerate(row["cells"], 1):
                    written += [
                        (box, one, (tables, at), f"cell {number}") for one in cell["paragraphs"]
                    ]
        for box, paragraph, in_row, cell_name in written:
            if paragraph["id"]:
                runs = runs_of(paragraph)
                text = "".join(run["text"] for run in runs)
                if paragraph["title"] and text.strip():
                    title = title or text.strip()
                tag = "title" if paragraph["title"] else "bullet" if paragraph["bullet"] else ""
                lines.append(
                    Line(
                        len(lines) + 1,
                        paragraph["id"],
                        text,
                        runs,
                        cell_name or tag,
                        bool(paragraph["locked"]),
                        f"Slide {index + 1}" + (f", table row {in_row[1]}" if in_row else ""),
                        listed=bool(paragraph["bullet"]) and not in_row,
                        row=in_row,
                        slide=index,
                        box=box,
                    )
                )
        titles.append(title)
    return Listing("slides", lines, titles, others)


def placed(lines: list[Line]) -> list[Line]:
    """Each line with the heading it stands under, or its number when there are none."""
    under = ""
    for line in lines:
        if line.heading:
            title = MARKDOWN.match(line.text)
            under = short(title[2] if title else line.text)
        if line.row is not None:
            table = f"table row {line.row[1]}"
            line.place = f"{under}, {table}" if under else table.capitalize()
        else:
            line.place = under or f"Line {line.n}"
    return lines


def short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= SHORT else text[: SHORT - 1].rsplit(" ", 1)[0] + "…"
