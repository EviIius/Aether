"""A Word document, a deck or a text file as numbered lines: what a model reads before it drafts
changes, and what its changes name. A line is a paragraph, or a line of a text file."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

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
        """The lines as a model gets them; the empty ones are left out."""
        out: list[str] = []
        slide, row = -1, None
        for line in self.lines:
            if line.slide is not None and line.slide != slide:
                out += [self.head(index) for index in range(slide + 1, line.slide + 1)]
                slide = line.slide
            if not line.text.strip():
                continue
            words = line.shown.replace("\n", " / ")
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
        return f"--- Slide {slide + 1} ---" + (
            f" (also here, not readable: {also})" if also else ""
        )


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
    return [run for run in paragraph["runs"] if run.get("text")]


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
            bool(block["locked"]),
            heading=0 if row else int(block["heading"]),
            listed=bool(marker),
            row=row,
        )


def deck(model: dict[str, Any]) -> Listing:
    lines: list[Line] = []
    titles: list[str] = []
    others: dict[int, list[str]] = {}
    for slide in model["slides"]:
        index, title = int(slide["index"]), ""
        kinds = [
            "picture" if shape["type"] == "picture" else str(shape.get("label") or "").lower()
            for shape in slide["shapes"]
            if shape["type"] != "text"
        ]
        others[index] = [
            f"{'an' if kind[0] in 'aeiou' else 'a'} {kind}"
            if (many := kinds.count(kind)) == 1
            else f"{many} {kind}s"
            for kind in dict.fromkeys(kinds)
            if kind
        ]
        for box, shape in enumerate(slide["shapes"]):
            for paragraph in shape.get("paragraphs", []):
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
                        tag,
                        bool(paragraph["locked"]),
                        f"Slide {index + 1}",
                        listed=bool(paragraph["bullet"]),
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
