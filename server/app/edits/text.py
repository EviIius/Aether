"""Changes to a document's lines: from what a model asks for to drafted changes, each checked
(the line is there, the words it quotes are in it, something is different afterwards), to what
Jake sees, to the file's own edits."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from ..schemas import FileCell, FileChange, FileLook, FilePiece
from .lines import Line, Listing, short
from .marks import Run, locate, marked, parse, pieces, plain, rebuilt, same_letters

Change = dict[str, Any]
BULLET = re.compile(r"^(\s*)(?:[-*•◦▪–]|\d{1,3}[.)])\s+")
TITLE = re.compile(r"^(#{1,6})\s+")
WORDS = re.compile(r"\w+|[^\w\s]")
# What the numbered lines show in front of the words, copied along by mistake.
COPIED = re.compile(r"^\s*(?:L\d+\s+)?(?:\[(?:heading \d|bullet|title|\w{1,4}[.)])\]\s*)?")


class LineChange(BaseModel):
    line: int | None = Field(
        default=None,
        ge=0,
        description="The line's number from open_file, such as 12. For replace it can be left "
        "out when the words in find are in only one line of the file.",
    )
    action: Literal[
        "replace",
        "insert_after",
        "delete",
        "add_row_after",
        "delete_row",
        "add_slide_after",
        "delete_slide",
    ] = "replace"
    find: str = Field(
        default="",
        max_length=4000,
        description="For replace: the exact words of that line to replace. Leave empty to "
        "replace the whole line.",
    )
    text: str = Field(
        default="",
        max_length=40_000,
        description="The new words. For insert_after each new paragraph is a line of its own: "
        'put "# " in front of a heading and "- " in front of a bullet. For add_row_after the '
        "row's cells have | between them; for add_slide_after the first line is the title and "
        "each line after it a point.",
    )

    @field_validator("line", mode="before")
    @classmethod
    def number(cls, value: Any) -> Any:
        return value.strip().lstrip("Ll") if isinstance(value, str) else value


class Refused(Exception):
    """A change that can't be drafted, and why, in words a model can act on."""


class Already(Refused):
    """The file says so already: worth saying only when nothing else was drafted."""


def troubles(found: list[Refused], drafted: bool) -> list[str]:
    return [str(one) for one in found if not (drafted and isinstance(one, Already))]


def draft(listing: Listing, asked: list[LineChange], known: list[Change]) -> list[str]:
    """Add what's asked for to the changes there are. Gives what couldn't be."""
    problems: list[Refused] = []
    done = 0
    for one in asked:
        try:
            if not revised(listing, known, one):
                for change in changes(listing, one):
                    known[:] = [old for old in known if not overlap(old, change)]
                    known.append(change)
            done += 1
        except Refused as exc:
            problems.append(exc)
    return troubles(problems, done > 0)


def revised(listing: Listing, known: list[Change], asked: LineChange) -> bool:
    """A model reads its own draft again and corrects it: the words it quotes are in what it
    drafted, and not in the file."""
    wanted = plain(asked.find).strip()
    if asked.action != "replace" or not wanted or listing.kind == "text":
        return False
    if any(locate(line.text, wanted) for line in listing.lines):
        return False
    for change in known:
        if change["do"] == "words":
            line = next(line for line in listing.lines if line.id == change["line"])
            swaps = [one for one in known if one["do"] == "words" and one["line"] == line.id]
            fresh = composed(line, swaps)
            if spot := locate("".join(run["text"] for run in fresh), wanted):
                whole = Line(line.n, line.id, "".join(run["text"] for run in fresh), fresh)
                told = marked(asked.text) or marked(asked.find)
                swap = {"start": spot[0][0], "end": spot[0][1], "runs": parse(asked.text)}
                runs = composed(whole, [{**swap, "told": told}])
                known[:] = [one for one in known if one not in swaps or one is change]
                change.update(start=0, end=len(line.text), runs=runs, told=False)
                return True
        for one in change.get("lines", []):
            if spot := locate(one["text"], wanted):
                whole = Line(0, "", one["text"], one["runs"])
                swap = {"start": spot[0][0], "end": spot[0][1], "runs": parse(asked.text)}
                one["runs"] = composed(whole, [{**swap, "told": marked(asked.text)}])
                one["text"] = "".join(run["text"] for run in one["runs"])
                return True
    return False


def overlap(old: Change, new: Change) -> bool:
    """Whether a new change takes the place of an earlier one."""
    if old["do"] == new["do"] == "words":
        if old["line"] != new["line"]:
            return False
        return bool(
            old["start"] < new["end"] and new["start"] < old["end"] or old["start"] == new["start"]
        )
    if "words" in (old["do"], new["do"]):
        other = new if old["do"] == "words" else old
        return bool(other["do"] in ("remove", "remove_row") and old["line"] == new["line"])
    keys = {k for k in new if k not in ("place", "was")}
    return all(old.get(k) == new.get(k) for k in keys)


def changes(listing: Listing, asked: LineChange) -> list[Change]:
    line = the_line(listing, asked)
    if asked.action in ("add_row_after", "delete_row") and line.row is None:
        raise Refused(f"L{line.n} isn't in a table")
    if asked.action in ("add_slide_after", "delete_slide") and line.slide is None:
        raise Refused(f"{asked.action} is only for presentations")
    match asked.action:
        case "replace":
            return replace(listing, line, asked)
        case "insert_after":
            fresh = lines_of(asked.text, listing.kind)
            return insert(listing, line if asked.line != 0 else None, fresh)
        case "delete":
            return remove(line)
        case "add_row_after":
            return row(listing, line, asked.text)
        case "delete_row":
            old = [cell.text for cell in listing.cells(line)]
            labels = [] if line.row and line.row[1] == 1 else heads(listing, line)
            return [at(line, "remove_row", old=old, labels=labels)]
        case "add_slide_after":
            return slide(line, asked.text)
    if len(listing.slides) < 2:
        raise Refused("a deck keeps at least one slide")
    old = [other.text for other in listing.lines if other.slide == line.slide]
    first = next(other for other in listing.lines if other.slide == line.slide)
    return [at(first, "remove_slide", slide=line.slide, old=[t for t in old if t.strip()])]


def at(line: Line, do: str, **more: Any) -> Change:
    return {"do": do, "line": line.id, "was": line.text, "place": line.place, **more}


def the_line(listing: Listing, asked: LineChange) -> Line:
    if asked.line == 0 and listing.lines:
        return listing.lines[0]
    if asked.line is not None:
        found = listing.line(asked.line)
        if found is None:
            raise Refused(f"there is no L{asked.line}")
        return found
    if asked.action != "replace" or not asked.find.strip():
        raise Refused("say which line, with its number from open_file")
    holds = [line for line in listing.lines if locate(line.text, plain(asked.find))]
    if not holds:
        raise Refused(f'"{short(asked.find)}" isn\'t in the file: open it and quote it exactly')
    if len(holds) > 1:
        where = ", ".join(f"L{line.n}" for line in holds[:8])
        raise Refused(f'"{short(asked.find)}" is in more than one line ({where}): say which')
    return holds[0]


def remove(line: Line) -> list[Change]:
    if line.locked:
        raise Refused(f"L{line.n} can't be changed here")
    return [at(line, "remove")]


def replace(listing: Listing, line: Line, asked: LineChange) -> list[Change]:
    words = listing.kind != "text"  # In a text file stars are just stars.
    wanted = (plain(asked.find) if words else asked.find).strip()
    start, end = 0, len(line.text)
    if wanted:
        found = locate(line.text, wanted)
        if not found:  # The number is off by one more often than the words are wrong.
            others = [other for other in listing.lines if locate(other.text, wanted)]
            if len(others) != 1:
                raise Refused(
                    f'L{line.n} doesn\'t say "{short(wanted)}", it says "{short(line.text)}"'
                )
            line, found = others[0], locate(others[0].text, wanted)
        start, end = found[0]
    elif not asked.text.strip():
        return remove(line)
    if line.locked:
        raise Refused(f"L{line.n} can't be changed here")
    fresh = lines_of(asked.text, listing.kind) or [""]
    first = bare(fresh[0], line, words) if not wanted or start == 0 else fresh[0]
    if wanted:
        said = plain(first) if words else first
        start, end = widened(line.text, start, end, said, len(fresh) == 1)
    change = at(
        line,
        "words",
        start=start,
        end=end,
        runs=parse(first) if words else [{"text": first}],
        told=words and (marked(first) or marked(asked.find)),
    )
    out = [change] if differs(line, change) else []
    if len(fresh) > 1:
        out += insert(listing, line, fresh[1:])
    if not out:
        raise Already(f"L{line.n} says that already")
    return out


def widened(text: str, start: int, end: int, fresh: str, last: bool) -> tuple[int, int]:
    """Asked to replace one word, a model often writes out more of its line. What the new words
    repeat of the words around it is part of what they replace: "in the hosue" with "hosue" to
    replace doesn't become "in the in the house"."""
    new = [match[0] for match in WORDS.finditer(same_letters(fresh))]
    before = list(WORDS.finditer(same_letters(text[:start])))
    after = list(WORDS.finditer(same_letters(text[end:])))
    left = next(
        (
            n
            for n in range(min(len(before), len(new) - 1), 0, -1)
            if [match[0] for match in before[-n:]] == new[:n]
        ),
        0,
    )
    right = next(
        (
            n
            for n in range(min(len(after), len(new) - 1 - left), 0, -1)
            if [match[0] for match in after[:n]] == new[-n:]
        ),
        0,
    )
    if left:
        start = before[-left].start()
    if right and last:
        end += after[right - 1].end()
    return start, end


def lines_of(text: str, kind: str) -> list[str]:
    """New text line by line. In a document blank lines are only space between paragraphs."""
    lines = text.replace("\r\n", "\n").removesuffix("\n").split("\n")
    return lines if kind == "text" else [line.rstrip() for line in lines if line.strip()]


def bare(text: str, line: Line, words: bool) -> str:
    """New words for a whole line, without what only shows what kind of line it is."""
    text = COPIED.sub("", text, count=1) if words else re.sub(r"^L\d+ ", "", text)
    if words and line.heading:
        text = TITLE.sub("", text)
    if words and line.listed:
        text = BULLET.sub("", text)
    return text


def composed(line: Line, swaps: list[Change]) -> list[Run]:
    return rebuilt(
        line.runs or [{"text": line.text}],
        [(swap["start"], swap["end"], swap["runs"], swap["told"]) for swap in swaps],
    )


def differs(line: Line, change: Change) -> bool:
    def look(runs: list[Run]) -> list[tuple[str, bool, bool]]:
        return [(char, bool(r.get("b")), bool(r.get("i"))) for r in runs for char in r["text"]]

    return look(composed(line, [change])) != look(line.runs or [{"text": line.text}])


def uniform(line: Line | None) -> Run:
    """The marks all of a line has: a new line like it has them too."""
    runs = [run for run in (line.runs if line else []) if run["text"].strip()]
    return {key: True for key in ("b", "i", "u") if runs and all(run.get(key) for run in runs)}


def insert(listing: Listing, line: Line | None, fresh: list[str]) -> list[Change]:
    if not any(one.strip() for one in fresh):
        raise Refused("insert_after needs the new text")
    if line is not None and line.row is not None and any("|" in one for one in fresh):
        return [change for one in fresh for change in row(listing, line, one)]
    anchor = line or (listing.lines[0] if listing.lines else None)
    if anchor is None:
        raise Refused("this file is empty: give line 0")
    if listing.kind == "text" and line is not None and apart(listing, line, fresh[0]):
        fresh = ["", *fresh]
    lines: list[dict[str, Any]] = []
    before = line
    for one in fresh:
        if listing.kind == "text":
            lines.append({"text": one})
            continue
        one = re.sub(r"^\s*L\d+ ", "", one)
        like, words = model_for(listing, one, before or anchor)
        flags = uniform(like if like is not None else before or anchor)
        runs = [{**flags, **run} for run in parse(words)]
        lines.append({"text": plain(words), "runs": runs, "like": like.id if like else None})
        before = like or before
    change = at(anchor, "add", lines=lines, top=line is None)
    return [change]


def apart(listing: Listing, line: Line, text: str) -> bool:
    """Whether a new paragraph needs a blank line before it, as the others there have."""
    after = listing.line(line.n + 1)
    joined = (BULLET, re.compile(r"^\s*\|"))
    return bool(
        line.text.strip()
        and text.strip()
        and after is not None
        and not after.text.strip()
        and not any(sign.match(line.text) and sign.match(text) for sign in joined)
    )


def model_for(listing: Listing, text: str, after: Line) -> tuple[Line | None, str]:
    """The line a new one should look like, and its words without the sign that says so."""
    around = sorted(
        (line for line in listing.lines if line.row is None and not line.locked and line.text),
        key=lambda line: abs(line.n - after.n),
    )
    if title := TITLE.match(text):
        level = len(title[1])
        heads = sorted(
            (line for line in around if line.heading), key=lambda line: abs(line.heading - level)
        )
        return (heads[0] if heads else None), text[title.end() :]
    if point := BULLET.match(text):
        listed = after if after.listed else next((line for line in around if line.listed), None)
        return listed, text[point.end() :] if listed else "• " + text[point.end() :]
    if after.heading or after.tag == "title":
        same = [line for line in around if not line.heading and line.tag != "title"]
        if after.slide is not None:
            same = [line for line in same if line.slide == after.slide] or same
        text_line = next(
            (line for line in same if not line.listed or after.slide is not None), None
        )
        return text_line, text
    return after, text


def row(listing: Listing, line: Line, text: str) -> list[Change]:
    cells = [cell.strip() for cell in text.strip().strip("|").split("|")]
    here = listing.cells(line)
    if not any(cells):
        raise Refused("add_row_after needs the row's cells, with | between them")
    if len(cells) > len(here):
        raise Refused(f"that table has {len(here)} columns, not {len(cells)}")
    assert line.row is not None
    table, number = line.row
    model = here
    if number == 1:  # After the header a row looks like the ones below it.
        below = next((other for other in listing.lines if other.row == (table, 2)), None)
        model = listing.cells(below) if below else here
    flags = [uniform(cell) for cell in model] + [{}] * len(cells)
    runs = [[{**flags[index], **run} for run in parse(cell)] for index, cell in enumerate(cells)]
    texts = [plain(cell) for cell in cells]
    return [at(line, "add_row", cells=runs, texts=texts, labels=heads(listing, line))]


def heads(listing: Listing, line: Line) -> list[str]:
    """The words of the first row of a line's table: what its columns are about."""
    assert line.row is not None
    first = (line.row[0], 1)
    head = next((other for other in listing.lines if other.row == first), None)
    return [cell.text for cell in listing.cells(head)] if head else []


def slide(line: Line, text: str) -> list[Change]:
    lines = [one.rstrip() for one in text.strip("\n").split("\n") if one.strip()]
    if not lines:
        raise Refused("add_slide_after needs a title and points")
    title = plain(TITLE.sub("", COPIED.sub("", lines[0], count=1))).strip()
    points = []
    for one in lines[1:]:
        point = BULLET.match(one)
        indent = len(one) - len(one.lstrip())
        words = one[point.end() :] if point else one.strip()
        points.append(("  " if indent >= 2 else "") + plain(words))
    return [at(line, "add_slide", slide=line.slide, title=title, points=points)]


# What Jake sees ---------------------------------------------------------------------------


def different(line: Line, swaps: list[Change]) -> list[FilePiece]:
    """What goes from a line's words and what comes; where only their look changes, those."""
    found = pieces(line.text, "".join(run["text"] for run in composed(line, swaps)))
    if len(found) == 1 and found[0].kind == "same":
        found, at = [], 0
        for swap in sorted(swaps, key=lambda swap: int(swap["start"])):
            found.append(FilePiece(kind="same", text=line.text[at : swap["start"]]))
            found.append(FilePiece(kind="in", text=line.text[swap["start"] : swap["end"]]))
            at = swap["end"]
        found.append(FilePiece(kind="same", text=line.text[at:]))
    return [piece for piece in found if piece.text]


def seen(listing: Listing, change: Change) -> FileChange:
    """A change as its row on the card."""
    do, place = change["do"], str(change["place"])
    line = next((line for line in listing.lines if line.id == change["line"]), None)
    if do == "words" and line is not None:
        return FileChange(id=0, kind="change", place=place, pieces=different(line, [change]))
    if do == "add":
        lines = {line.id: line for line in listing.lines}
        return FileChange(
            id=0,
            kind="add",
            place=place,
            pieces=[FilePiece(kind="in", text="\n".join(one["text"] for one in change["lines"]))],
            looks=[look(lines.get(one.get("like") or "")) for one in change["lines"]],
        )
    if do == "add_row":
        labels = [*change["labels"], *[""] * len(change["texts"])]
        cells = [
            FileCell(cell="", label=label, head=label, after=text)
            for label, text in zip(labels, change["texts"], strict=False)
        ]
        return FileChange(id=0, kind="add", place=place, cells=cells)
    if do == "remove_row":
        labels = [*change["labels"], *[""] * len(change["old"])]
        cells = [
            FileCell(cell="", label=label, head=label, before=text)
            for label, text in zip(labels, change["old"], strict=False)
        ]
        return FileChange(id=0, kind="remove", place=place, cells=cells)
    if do == "add_slide":
        words = "\n".join([change["title"], *change["points"]])
        return FileChange(
            id=0,
            kind="add",
            place=f"New slide after slide {change['slide'] + 1}",
            pieces=[FilePiece(kind="in", text=words)],
            looks=slide_looks(change["points"]),
        )
    gone = "\n".join(change["old"]) if do == "remove_slide" else str(change["was"])
    return FileChange(
        id=0,
        kind="remove",
        place=place,
        pieces=[FilePiece(kind="out", text=gone)],
        looks=slide_looks(change["old"][1:]) if do == "remove_slide" else [look(line)],
    )


def slide_looks(points: list[str]) -> list[FileLook]:
    looks: list[FileLook] = ["bullet" for _ in points]
    return ["heading", *looks]


def look(line: Line | None) -> FileLook:
    """What a line is, to show it so: a text file's signs are in its words."""
    if line is None or not line.runs:
        return ""
    return "heading" if line.heading or line.tag == "title" else "bullet" if line.listed else ""


# Into the file ------------------------------------------------------------------------------


def operations(listing: Listing, kept: list[Change]) -> list[dict[str, Any]]:
    """The changes as the Word and PowerPoint editors' own edits."""
    ops: list[dict[str, Any]] = []
    swaps: dict[str, list[Change]] = {}
    for change in kept:
        if change["do"] == "words":
            swaps.setdefault(change["line"], []).append(change)
    for line in listing.lines:
        if line.id in swaps:
            ops.append({"op": "set", "id": line.id, "runs": composed(line, swaps[line.id])})
    made = 0
    last: dict[str, str] = {}  # The newest line after each one: what's added stays in order.
    for change in kept:
        anchor = change["line"]
        if change["do"] == "add":
            key = f"top {anchor}" if change["top"] else anchor
            for one in change["lines"]:
                made += 1
                op: dict[str, Any] = {"op": "insert", "id": f"n{made}", "runs": one["runs"]}
                if one["like"]:
                    op["like"] = one["like"]
                if change["top"] and key not in last:
                    op["before"] = anchor
                else:
                    op["after"] = last.get(key, anchor)
                last[key] = f"n{made}"
                ops.append(op)
        elif change["do"] == "add_row":
            made += 1
            key = row_key(listing, anchor)
            ops.append(
                {"op": "add_row", "after": last.get(key, anchor), "id": f"n{made}",
                 "cells": change["cells"]}
            )  # fmt: skip
            last[key] = f"n{made}"
    for change in kept:
        if change["do"] == "remove":
            ops.append({"op": "delete", "id": change["line"]})
        elif change["do"] == "remove_row":
            ops.append({"op": "delete_row", "id": change["line"]})
    slides = [c for c in kept if c["do"] in ("add_slide", "remove_slide")]
    # From the last slide to the first, so the numbers of those still to come stay right.
    for change in sorted(reversed(slides), key=lambda c: (-c["slide"], c["do"] != "add_slide")):
        if change["do"] == "add_slide":
            ops.append({"op": "add_slide", "after": change["slide"], "title": change["title"],
                        "points": change["points"]})  # fmt: skip
        else:
            ops.append({"op": "delete_slide", "slide": change["slide"]})
    return ops


def row_key(listing: Listing, anchor: str) -> str:
    line = next((line for line in listing.lines if line.id == anchor), None)
    return f"row {line.row}" if line and line.row else anchor


def written(text: str, listing: Listing, kept: list[Change]) -> str:
    """A text file with the changes made."""
    ending = "\r\n" if "\r\n" in text else "\n"
    out: list[str] = []
    for index, old in enumerate(text.split("\n")):
        old = old.removesuffix("\r")
        ident = f"l{index}"
        mine = [change for change in kept if change["line"] == ident]
        for change in mine:
            if change["do"] == "add" and change["top"]:
                out += [one["text"] for one in change["lines"]]
        swaps = [change for change in mine if change["do"] == "words"]
        if not any(change["do"] == "remove" for change in mine):
            for swap in sorted(swaps, key=lambda swap: -swap["start"]):
                words = "".join(run["text"] for run in swap["runs"])
                old = old[: swap["start"]] + words + old[swap["end"] :]
            out.append(old)
        for change in mine:
            if change["do"] == "add" and not change["top"]:
                out += [one["text"] for one in change["lines"]]
    return ending.join(out)


def moved(listing: Listing, change: Change) -> Change | None:
    """A change on a file that isn't as it was when it was drafted: on the line that says what
    its line said, or nowhere."""
    same = [line for line in listing.lines if line.text == change["was"] and not line.locked]
    if not same:
        return None
    by_id = next((line for line in same if line.id == change["line"]), None)
    number = int(re.sub(r"^.*?(\d+)$", r"\1", change["line"]))
    line = by_id or min(same, key=lambda line: abs(line.n - 1 - number))
    fresh = {**change, "line": line.id, "place": line.place}
    if "slide" in change:
        fresh["slide"] = line.slide
    if change["do"] == "add":
        lines = {line.id for line in listing.lines}
        fresh["lines"] = [
            {**one, "like": one["like"] if one.get("like") in lines else None}
            for one in change["lines"]
        ]
    return fresh
