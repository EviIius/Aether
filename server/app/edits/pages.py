"""A model's steps on a PDF (SPEC §F28): what it may ask for, how that's done, and how it's said
on the card. PdfCraft does the work.

Pages are told by their numbers, which change as pages come and go. So each step is kept by the
pages themselves ("p3" is the third one of the file, "a7.2" the second one that step 7 brought
along), and any step can be left out without the others landing somewhere else."""

from __future__ import annotations

import io
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from PIL import Image
from pydantic import Field

from ..agent.outcome import Step
from ..craft.tool import NotDone, Tools
from ..errors import AppError
from .text import Change, Refused

MOST = 2000  # Pages of a file that's changed here.
LOOKED = 200  # Pages that are read again for what's left of blacked-out names.
FULL = 1000  # Places on a page are told in thousandths of it.
LETTER = (612.0, 792.0)
EDGE = 36.0  # Around a picture that gets a page, in points.
SORTS = {
    "phone": "phone numbers",
    "email": "email addresses",
    "card": "card numbers",
    "ssn": "Social Security numbers",
    "date": "dates",
    "iban": "account numbers (IBAN)",
}
# PdfCraft knows these kinds itself. Its phone numbers need an area code, which isn't always said.
PHONE = (
    r"\+\d{1,3}(?:[-. ]?\(?\d{1,5}\)?){2,6}"
    r"|(?:\b1[-. ])?(?:\(\d{3}\) ?|\b\d{3}[-. ])\d{3}[-. ]?\d{4}\b(?: ?(?:x|ext\.?) ?\d{1,5}\b)?"
    r"|\b\d{3}[-.]\d{4}\b"
)
KNOWN = {
    "phone": {"regex": PHONE},
    "card": {"pattern": "credit-card"},
    **{one: {"pattern": one} for one in ("email", "ssn", "date", "iban")},
}

Ids = list[str]


Act = Literal[
    "delete", "keep", "move", "rotate", "add", "replace", "black_out", "highlight", "number",
    "stamp", "searchable", "clean", "shrink",
]  # fmt: skip


class PageStep(Step):
    """One step. Page numbers are those of the file as it is before this call."""

    action: Act
    pages: str = Field(
        default="",
        max_length=300,
        description='Which pages: "3", "1-4, 7", "last", "odd". Empty for all of them. For keep '
        "they stay in the order you give. For add, which pages of the other file.",
    )
    after: str = Field(
        default="",
        max_length=10,
        description='For move and add: the page they go behind, "0" for the front. Empty for the '
        "end.",
    )
    file: str = Field(
        default="",
        max_length=300,
        description="For add, always: the name of the PDF or picture whose pages are added.",
    )
    degrees: Literal[0, 90, 180, 270] = Field(default=0, description="For rotate, clockwise.")
    find: list[str] = Field(
        default_factory=list,
        max_length=60,
        description="The exact words to replace, black out or highlight, wherever they stand.",
    )
    text: str = Field(
        default="",
        max_length=300,
        description="For replace, the new words. For stamp, what's written across the pages.",
    )
    sorts: list[Literal["phone", "email", "card", "ssn", "date", "iban"]] = Field(
        default_factory=list, description="For black_out: every number or address of these kinds."
    )
    box: list[float] = Field(
        default_factory=list,
        max_length=4,
        description="For black_out on one page, when it isn't words (a signature, a photo): "
        "[left, top, right, bottom], each from 0 to 1000 across and down the page.",
    )
    what: str = Field(default="", max_length=80, description="What's in the box.")
    where: Literal["bottom", "bottom_right", "top", "top_right"] = Field(
        default="bottom", description="For number."
    )


@dataclass
class Along:
    """Another file whose pages are added: a PDF, or a picture that gets a page of its own."""

    ref: str
    name: str
    version: str
    count: int
    data: bytes
    picture: bool = False


@dataclass
class Book:
    """A PDF as it's drafted on."""

    data: bytes
    count: int  # None of its own yet: a picture becomes a PDF.
    sizes: list[tuple[float, float]]  # Of each page as it's seen, in points.
    along: dict[str, Along] = field(default_factory=dict)  # By their ref.
    note: str = ""  # What's to be known about a changed copy of it.


# Which pages -------------------------------------------------------------------------------------


def chosen(said: str, count: int, *, usual: bool = True) -> list[int]:
    """Page numbers out of words: "1-3, 7, last"."""
    said = said.strip().lower()
    if not said or said == "all":
        if not usual:
            raise Refused("say which pages")
        return list(range(1, count + 1))
    out: list[int] = []
    for part in re.split(r"[,;]|\band\b", said):
        part = re.sub(r"^(?:pages?|p\.?)\s*", "", part.strip())
        if not part:
            continue
        if part in ("odd", "even"):
            out += range(1 if part == "odd" else 2, count + 1, 2)
            continue
        ends = re.split(r"\s*(?:-|–|—|\bto\b)\s*", part)
        try:
            found = [count if one in ("last", "end", "") else int(one) for one in ends]
        except ValueError:
            raise Refused(f'"{part}" isn\'t a page: say "3" or "2-5"') from None
        if len(found) > 2:
            raise Refused(f'"{part}" isn\'t a page: say "3" or "2-5"')
        first, last = found[0], found[-1]
        if not 1 <= first <= count or not 1 <= last <= count:
            raise Refused(f'there\'s no page "{part}": it has {counted(count, "page")}')
        out += range(first, last + 1) if first <= last else range(first, last - 1, -1)
    return list(dict.fromkeys(out))


def counted(count: int, one: str) -> str:
    return f"{count:,} {one}{'' if count == 1 else 's'}"


def spans(numbers: Sequence[int]) -> str:
    """ "1–3 and 7", as it's said of page numbers."""
    parts: list[str] = []
    for number in numbers:
        first, _, last = parts[-1].partition("–") if parts else ("", "", "")
        if parts and int(last or first) == number - 1:
            parts[-1] = f"{first}–{number}"
        else:
            parts.append(str(number))
    parts = [
        f"{a} and {b}" if b and int(b) == int(a) + 1 and len(parts) == 1 else part
        for part in parts
        for a, _, b in [part.partition("–")]
    ]
    return listed(parts)


def listed(parts: Sequence[str]) -> str:
    return " and ".join([", ".join(parts[:-1]), parts[-1]]) if len(parts) > 1 else "".join(parts)


def paged(numbers: Sequence[int]) -> str:
    return f"page{'' if len(numbers) == 1 else 's'} {spans(numbers)}"


ORDERING = ("delete", "keep", "move", "add")


def arranged(count: int, changes: list[Change]) -> Ids:
    """Which pages there are after these steps, in their order."""
    pages: Ids = [f"p{n}" for n in range(1, count + 1)]
    for change in changes:
        act = change["action"]
        if act not in ORDERING:
            continue
        mine = set(change["pages"])
        if act == "delete":
            pages = [one for one in pages if one not in mine]
        elif act == "keep":
            pages = [one for one in change["pages"] if one in pages]
        else:
            new = [one for one in change["pages"] if act == "add" or one in pages]
            pages = [one for one in pages if one not in mine]
            pages[(at := behind(pages, change)) : at] = new
    return pages


def behind(pages: Ids, change: Change) -> int:
    """Where pages go: behind the one that was named, or the nearest before it that's there."""
    if change["after"] == "end":
        return len(pages)
    for one in reversed(change["before"]):
        if one in pages:
            return pages.index(one) + 1
    return 0


# What's drafted ----------------------------------------------------------------------------------


def drafted(step: PageStep, book: Book, before: list[Change], along: Along | None = None) -> Change:
    """A step as it's kept."""
    now = arranged(book.count, before)
    change: Change = {"action": step.action}
    act = step.action
    if act == "add":
        if along is None:
            raise Refused("add needs the name of the other file")
        change |= {"ref": along.ref, "file": along.name, "version": along.version}
        change["from"] = chosen(step.pages, along.count)
        change["pages"] = []  # They get their names once the step has its number.
    elif act in ("searchable", "clean", "shrink"):
        change["pages"] = []
    else:
        numbers = chosen(step.pages, len(now), usual=act not in ("delete", "keep", "move"))
        change["pages"] = [now[n - 1] for n in numbers] if step.pages.strip() else []
    if act in ("move", "add"):
        place(step, change, now)
    if act == "delete" and len(change["pages"]) >= len(now):
        raise Refused("that would leave no page")
    if act == "rotate":
        if not step.degrees:
            raise Refused("rotate needs 90, 180 or 270 degrees, clockwise")
        change["degrees"] = step.degrees
    if act in ("replace", "black_out", "highlight"):
        worded(step, change, book, before)
    if act == "number":
        change["where"] = step.where
    if act == "stamp":
        if not step.text.strip():
            raise Refused("stamp needs the text")
        change["text"] = " ".join(step.text.split())
    return change


def brought(picture: Along, ident: int) -> Change:
    """The picture that a PDF is made of, as its first page."""
    about = {"ref": picture.ref, "file": picture.name, "version": picture.version}
    change = {"id": ident, "action": "add", **about, "from": [1], "after": "end", "before": []}
    return {**change, "pages": named(ident, change)}


def named(ident: int, change: Change) -> Ids:
    """What the pages that a step brings along are called here."""
    return [f"a{ident}.{n}" for n in range(1, len(change["from"]) + 1)]


def place(step: PageStep, change: Change, now: Ids) -> None:
    said = step.after.strip().lower()
    change |= {"after": "", "before": []}
    if said in ("", "end", "last"):
        change["after"] = "end"
        return
    try:
        number = int(said)
    except ValueError:
        raise Refused(f'after is a page number, not "{step.after}"') from None
    if not 0 <= number <= len(now):
        raise Refused(f"there's no page {number}: it has {counted(len(now), 'page')}")
    change["before"] = now[:number]


def worded(step: PageStep, change: Change, book: Book, before: list[Change]) -> None:
    words = list(dict.fromkeys(" ".join(one.split()) for one in step.find if one.strip()))
    act = step.action
    if act == "replace":
        if len(words) != 1:
            raise Refused("replace needs the one thing to find, and the new text")
        change |= {"find": words, "text": step.text}
        return
    change["find"] = words
    if act == "black_out":
        change["sorts"] = list(dict.fromkeys(step.sorts))
        if step.box:
            change["box"] = boxed(step, change, book, before)
    if not words and not change.get("sorts") and not change.get("box"):
        raise Refused(f"{act} needs the words, or for a place on a page its box")


def boxed(step: PageStep, change: Change, book: Book, before: list[Change]) -> list[float]:
    if len(change["pages"]) != 1:
        raise Refused("a box is on one page: say which")
    if len(step.box) != 4 or step.box[2] - step.box[0] < 2 or step.box[3] - step.box[1] < 2:
        raise Refused("a box has four numbers with room between: [left, top, right, bottom]")
    if step.what.strip():
        change["what"] = " ".join(step.what.split())
    now = tuple(max(0.0, min(1.0, one / FULL)) for one in step.box)
    lies = spin(before, change["pages"][0])
    return [round(one, 5) for one in spun(now, -lies)]  # type: ignore[arg-type]


def spin(changes: list[Change], page: str) -> int:
    """How far these steps have turned a page."""
    turned = (int(c["degrees"]) for c in changes if c["action"] == "rotate" and on(c, page))
    return sum(turned) % 360


def on(change: Change, page: str) -> bool:
    return not change["pages"] or page in change["pages"]


def spun(box: tuple[float, float, float, float], degrees: int) -> tuple[float, ...]:
    """A place on a page, once the page is turned."""
    left, top, right, bottom = box
    for _ in range(degrees % 360 // 90):
        left, top, right, bottom = 1 - bottom, left, 1 - top, right
    return left, top, right, bottom


# How it's done -----------------------------------------------------------------------------------


@dataclass
class Made:
    data: bytes
    pages: Ids
    # What came of each step, by its number: how often its words were there, and on which pages.
    found: dict[int, dict[str, Any]]


Call = tuple[int, str, dict[str, Any]]  # The step it's for, the tool, and what it's told.
OPEN: Call = (0, "doc_open", {"path": "in.pdf"})
SAVE = {"doc": 1, "path": "out.pdf", "full": True}
LOOK = "doc_audit_redactions"
# Where words that were blacked out can stand as well, and what that's called when it's removed.
ELSEWHERE = {
    "bookmarks": ("bookmarks",),
    "comments": ("comments",),
    "attachments": ("attachments",),
    "xmp": ("metadata", "private-data"),
}
BEFORE, AFTER = -1, -2  # Not for a step: what was covered before places were blacked out, and is.


def turns(changes: list[Change], pages: Ids) -> dict[int, list[str]]:
    """Which pages are turned how far, all steps together."""
    out: dict[int, list[str]] = {}
    for page in pages:
        if degrees := spin(changes, page):
            out.setdefault(degrees, []).append(page)
    return out


def script(book: Book, changes: list[Change], folder: Path) -> tuple[list[Call], Ids]:
    """Everything PdfCraft is told, in the order in which it's right."""
    calls = [OPEN]
    # A PDF can't be without a page: a new one has an empty one until its own are there.
    here: Ids = [f"p{n}" for n in range(1, book.count + 1)] or ["empty"]
    final = arranged(book.count, changes)
    doc = 1  # Each one that's made on the way has the next number.
    for change in changes:
        if change["action"] != "add":
            continue
        name, along = f"add{change['id']}.pdf", book.along[change["ref"]]
        if along.picture:
            calls += sheet(along, name, folder, doc := doc + 1)
        else:
            (folder / name).write_bytes(along.data)
        where = {"at": len(here) + 1, "pages": change["from"]}
        calls.append((change["id"], "page_insert_file", {"doc": 1, "path": name, **where}))
        here += change["pages"]
    for degrees, turned in turns(changes, here).items():
        numbers = sorted(here.index(one) + 1 for one in turned)
        calls.append((0, "page_rotate", {"doc": 1, "degrees": degrees, "pages": numbers}))
    if gone := [n for n, one in enumerate(here, 1) if one not in final]:
        calls.append((0, "page_delete", {"doc": 1, "pages": gone}))
        here = [one for one in here if one in final]
    for to, one in enumerate(final, 1):
        if (at := here.index(one) + 1) != to:
            calls.append((0, "page_move", {"doc": 1, "pages": [at], "to": to}))
            here.insert(to - 1, here.pop(at - 1))
    for act in ("clean", "searchable", "replace", "black_out", "number", "stamp"):
        same = [change for change in changes if change["action"] == act]
        marks = [call for change in same for call in lettered(change, changes, final, book)]
        if act == "black_out" and marks:  # Nothing under a black place may still be read.
            look: Call = (BEFORE, LOOK, {"doc": 1})
            done = (AFTER, "redact_apply", {"doc": 1})
            marks = [look, *marks, done, (AFTER, *look[1:])]
        calls += marks
    return calls, final


def sheet(along: Along, name: str, folder: Path, doc: int) -> list[Call]:
    """A page for a picture: a sheet of paper, as it would be printed on."""
    from .photo import upright

    image = upright(along.data)
    clear = image.mode == "RGBA"
    file = name.replace(".pdf", ".png" if clear else ".jpg")
    image.save(folder / file, quality=92)
    wide, high = LETTER if image.height >= image.width else LETTER[::-1]
    part = min((wide - 2 * EDGE) / image.width, (high - 2 * EDGE) / image.height)
    w, h = image.width * part, image.height * part
    rect = [(wide - w) / 2, (high - h) / 2, (wide + w) / 2, (high + h) / 2]
    return [
        (0, "doc_create", {"from": "blank", "pages": 1, "width": wide, "height": high}),
        (0, "page_add_image", {"doc": doc, "page": 1, "path": file, "rect": rect}),
        (0, "doc_save", {"doc": doc, "path": name}),
        (0, "doc_close", {"doc": doc}),
    ]


def lettered(change: Change, changes: list[Change], final: Ids, book: Book) -> list[Call]:
    """What's done to the pages' words and looks, once they're in their order."""
    numbers = [n for n, one in enumerate(final, 1) if on(change, one)]
    ident, act = change["id"], change["action"]
    if not numbers:
        return []
    some = {} if len(numbers) == len(final) else {"pages": numbers}
    about: dict[str, Any] = {"doc": 1, **some}
    if act == "clean":
        return [(ident, "page_enhance_scan", about)]
    if act == "searchable":
        return [(ident, "ocr_recognize", {**about, "deskew": True})]
    if act == "replace":
        (find,) = change["find"]
        how = {"find": find, "replace": change["text"], "whole_words": whole(find)}
        return [(ident, "text_replace", {**about, **how})]
    if act == "number":
        side = "header" if change["where"].startswith("top") else "footer"
        part = "right" if change["where"].endswith("right") else "center"
        how = {f"{side}_{part}": "<<1>>", "font_size": 10, "color": "#333333"}
        return [(ident, "doc_header_footer", {**about, **how})]
    if act == "stamp":
        how = {"text": change["text"], "color": "#c0392b", "opacity": 0.22}
        return [(ident, "doc_watermark", {**about, **how})]
    out: list[Call] = []
    black = {"fill": "#000000"}
    for exact in (True, False):
        if words := [one for one in change["find"] if whole(one) is exact]:
            how = {"words": words, "whole_words": exact}
            out.append((ident, "redact_mark", {**about, **how, **black}))
    for sort in change.get("sorts", []):
        out.append((ident, "redact_mark", {**about, **KNOWN[sort], **black}))
    if change.get("box"):
        (page,) = change["pages"]
        lies = spin(changes, page)
        wide, high = measured(page, book, lies)
        left, top, right, bottom = spun(tuple(change["box"]), lies)
        rect = [left * wide, top * high, right * wide, bottom * high]
        out.append((ident, "redact_mark", {"doc": 1, "page": numbers[0], "rect": rect, **black}))
    return out


def measured(page: str, book: Book, lies: int) -> tuple[float, float]:
    """How large a page is as it lies, in points."""
    wide, high = book.sizes[int(page[1:]) - 1] if page[0] == "p" else LETTER
    return (high, wide) if lies % 180 else (wide, high)


def whole(words: str) -> bool:
    """Whether it's looked for as words of its own: "Ann" isn't meant in "Annual"."""
    return bool(re.match(r"\w", words) and re.search(r"\w$", words))


def render(book: Book, changes: list[Change], tools: Tools) -> Made:
    """The PDF with these steps done."""
    found: dict[int, dict[str, Any]] = {}
    with tools.job() as folder:
        (folder / "in.pdf").write_bytes(book.data or blank())
        calls, final = script(book, changes, folder)
        if not final:
            raise AppError("bad_input", "That would leave no page.", 422)
        ran([*calls, (0, "doc_save", SAVE)], folder, tools, found)
        out = folder / "out.pdf"
        if held := found.get(AFTER, {}).get("held"):
            out.replace(folder / "in.pdf")
            emptied(held, folder, tools)
            for change in changes:
                if change["action"] == "black_out":
                    found.setdefault(change["id"], {})["too"] = held
        if marked := [change for change in changes if change["action"] == "highlight"]:
            # It marks nothing on a page that hasn't got the words, and stops there: so where
            # they are is asked first.
            out.replace(folder / "in.pdf")
            calls = highlighted(marked, final, folder, tools, found)
            ran([*calls, (0, "doc_save", SAVE)], folder, tools, found)
        data = out.read_bytes()
        for change in changes:
            if change["action"] == "shrink":
                out.replace(folder / "in.pdf")
                small = (change["id"], "doc_reduce", {"doc": 1, "path": "small.pdf"})
                ran([OPEN, small], folder, tools, found)
                less = (folder / "small.pdf").read_bytes()
                found[change["id"]] = {"was": len(data), "less": min(len(less), len(data))}
                data = min(data, less, key=len)
                break
    if found.get(AFTER, {}).get("covered", 0) > found.get(BEFORE, {}).get("covered", 0):
        raise AppError("not_done", "Something under a black place could still be read.", 422)
    return Made(data, final, found)


def emptied(held: list[str], folder: Path, tools: Tools) -> None:
    """Takes away the bookmarks, comments and so on that still say what was blacked out."""
    said = ran([OPEN, (0, "doc_hidden_info", {"doc": 1})], folder, tools, {})
    there = said[1]["result"][0]
    counts_of = {one["category"]: one["count"] for one in there.get("categories") or []}
    kinds = [kind for one in held for kind in ELSEWHERE[one] if counts_of.get(kind)]
    clear: Call = (0, "doc_remove_hidden", {"doc": 1, "categories": kinds})
    ran([OPEN, *([clear] if kinds else []), (0, "doc_save", SAVE)], folder, tools, {})


def ran(
    calls: list[Call], folder: Path, tools: Tools, found: dict[int, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Has PdfCraft do all that, and takes in what it says about each step. It stops where words to
    be blacked out aren't there: that one is left out, and it starts again."""
    while True:
        told = [{"tool": tool, "args": args} for _, tool, args in calls]
        (folder / "steps.json").write_text(json.dumps(told))
        try:
            said = done(
                tools.run("pdfcraft", ["run", "--script", "steps.json", "--report"], folder)
            )
            break
        except NotDone as exc:
            at = exc.step - 1
            if not (0 <= at < len(calls) and calls[at][1] == "redact_mark"):
                raise
            if "nothing matched" not in exc.message.lower():
                raise
            calls = calls[:at] + calls[at + 1 :]
            if not any(tool == "redact_mark" for _, tool, _ in calls):
                calls = [one for one in calls if one[1] not in ("redact_apply", LOOK)]
    for (ident, tool, args), one in zip(calls, said, strict=False):
        gather(found.setdefault(ident, {}), tool, args, one.get("result") or [])
    return said


def highlighted(
    changes: list[Change],
    final: Ids,
    folder: Path,
    tools: Tools,
    found: dict[int, dict[str, Any]],
) -> list[Call]:
    asked = [(change, words) for change in changes for words in change["find"]]
    looks: list[Call] = [
        (0, "text_find", {"doc": 1, "query": words, "limit": 500}) for _, words in asked
    ]
    said = ran([OPEN, *looks], folder, tools, {})[1:]
    calls = [OPEN]
    for (change, words), one in zip(asked, said, strict=True):
        about = (one.get("result") or [{}])[0]
        there = [int(match["page"]) for match in about.get("matches") or []]
        there = [page for page in there if on(change, final[page - 1])]
        out = found.setdefault(change["id"], {})
        placed(out, len(there), there)
        counts(out, "words", words, len(there))
        how = {"doc": 1, "type": "highlight", "find": words, "all": True}
        calls += [
            (change["id"], "comment_add", {**how, "page": page}) for page in sorted(set(there))
        ]
    return calls


def done(printed: str) -> list[dict[str, Any]]:
    try:
        steps = json.loads(printed)["steps"]
    except (ValueError, KeyError, TypeError):
        raise AppError("not_done", "PdfCraft's answer can't be read.", 502) from None
    return list(steps)


def gather(out: dict[str, Any], tool: str, args: dict[str, Any], result: list[Any]) -> None:
    """How often something was found and on which pages, out of what it says."""
    about = result[0] if result and isinstance(result[0], dict) else {}
    if tool == "redact_mark":
        for one in about.get("matched_words") or []:
            counts(out, "words", one["word"], int(one["marked"]))
        for sort, how in KNOWN.items():
            if how.items() <= args.items():
                counts(out, "sorts", sort, int(about.get("marked") or 0))
        placed(out, int(about.get("marked") or 0), about.get("pages_marked") or [])
    elif tool == "text_replace":
        counts(out, "words", args["find"], int(about.get("replaced") or 0))
        placed(out, int(about.get("replaced") or 0), about.get("pages") or [])
    elif tool == LOOK:
        out["covered"] = int(about.get("count") or 0)
    elif tool == "redact_apply":
        holding = about.get("still_holding") or {}
        out["held"] = [one for one in ELSEWHERE if holding.get(one)]


def counts(out: dict[str, Any], what: str, one: str, times: int) -> None:
    there = out.setdefault(what, {})
    there[one] = there.get(one, 0) + times


def placed(out: dict[str, Any], times: int, numbers: list[int]) -> None:
    out["places"] = out.get("places", 0) + times
    out["at"] = sorted({*out.get("at", []), *(int(one) for one in numbers)})


def blank() -> bytes:
    from pypdf import PdfWriter

    out, writer = io.BytesIO(), PdfWriter()
    writer.add_blank_page(*LETTER)
    writer.write(out)
    return out.getvalue()


SIGNED = "It was signed digitally. A changed copy no longer carries a valid signature."


def opened(data: bytes) -> Book:
    """A PDF, if it's one that can be changed."""
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise AppError("locked", "This PDF has a password. Open it there first.", 422)
        if len(reader.pages) > MOST:
            raise AppError("file_too_large", f"This PDF has more than {MOST:,} pages.", 413)
        sizes = []
        for page in reader.pages:
            wide, high = float(page.cropbox.width), float(page.cropbox.height)
            sizes.append((high, wide) if (page.rotation or 0) % 180 else (wide, high))
        form = reader.root_object.get("/AcroForm")
        about = form.get_object() if form is not None else {}
        signed = isinstance(about, dict) and int(about.get("/SigFlags", 0)) & 1
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, OSError):
        raise AppError("file_unreadable", "This PDF can't be read.", 422) from None
    if not sizes:
        raise AppError("file_unreadable", "This PDF has no pages.", 422)
    return Book(data, len(sizes), sizes, note=SIGNED if signed else "")


def texts(data: bytes, numbers: Sequence[int]) -> dict[int, str]:
    """What these pages say."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return {number: reader.pages[number - 1].extract_text() or "" for number in numbers}


def left(data: bytes, phrases: list[str]) -> list[str]:
    """Where parts of names that were blacked out still stand alone: "Avery", once "Avery Birch"
    is gone. At most a few."""
    parts = [
        word
        for phrase in phrases
        if len(words := re.findall(r"[\w'’-]+", phrase)) > 1
        for word in words
        if len(word) > 2 and (word[0].isupper() or word.isdigit())
    ]
    if not parts:
        return []
    some = re.compile(r"\b(?:" + "|".join(map(re.escape, dict.fromkeys(parts))) + r")\b")
    out: list[str] = []
    count = min(opened(data).count, LOOKED)
    for number, text in texts(data, range(1, count + 1)).items():
        for line in text.splitlines():
            if some.search(line):
                out.append(f"page {number}: “{' '.join(line.split())[:120]}”")
            if len(out) == 5:
                return out
    return out


def drawn(data: bytes, numbers: Sequence[int], wide: int, tools: Tools) -> list[Image.Image]:
    """Pages as pictures, so many pixels wide."""
    sizes, out = opened(data).sizes, []
    with tools.job() as folder:
        (folder / "in.pdf").write_bytes(data)
        for number in numbers:
            if not 1 <= number <= len(sizes):
                raise AppError("not_found", "That page isn't in this file.", 404)
            dpi = max(18.0, min(300.0, round(wide / sizes[number - 1][0] * 72, 4)))
            told = ["--page", str(number), "--dpi", str(dpi), "--out", "page.png"]
            tools.run("pdfcraft", ["render", "in.pdf", *told], folder)
            with Image.open(folder / "page.png") as image:
                out.append(image.convert("RGB"))
    return out


# How it's said -----------------------------------------------------------------------------------


def told(change: Change, book: Book, before: list[Change]) -> str:
    """A step, as it stands on the card. Pages have the numbers they had before it."""
    act = change["action"]
    now = arranged(book.count, before)
    numbers = [now.index(one) + 1 for one in change["pages"] if one in now]
    some = f" on {paged(numbers)}" if change["pages"] and numbers else ""
    times = change.get("places")
    often = f" ({counted(times, 'place')})" if times else ""
    if act == "delete":
        return f"Delete {paged(numbers)}"
    if act == "keep":
        return f"Keep only {paged(numbers)}"
    if act == "move":
        return f"Move {paged(numbers)} {whereto(change, now)}"
    if act == "add":
        count = len(change["from"])
        whole_file = count == book.along[change["ref"]].count if change["ref"] in book.along else 0
        part = "" if whole_file else f" ({paged(change['from'])})"
        # In a new PDF they come one after the other.
        where = "" if not book.count and change["after"] == "end" else f" {whereto(change, now)}"
        return f"Add “{change['file']}”{part}{where}"
    if act == "rotate":
        turn = {90: "to the right", 180: "upside down", 270: "to the left"}[change["degrees"]]
        return f"Turn {paged(numbers) if change['pages'] else 'all pages'} {turn}"
    if act == "replace":
        new = f"“{change['text']}”" if change["text"] else "nothing"
        return f"Replace “{change['find'][0]}” with {new}{some}{often}"
    if act in ("black_out", "highlight"):
        quoted = [f"“{one}”" for one in change["find"]]
        quoted += [SORTS[one] for one in change.get("sorts", [])]
        if change.get("box"):
            quoted.append(change.get("what") or "a place")
        name = "Black out" if act == "black_out" else "Highlight"
        too = [one.replace("xmp", "hidden notes") for one in change.get("too", [])]
        also = f", without its {listed(too)}, which say it too" if too else ""
        return f"{name} {', '.join(quoted)}{some}{often}{also}"
    if act == "number":
        where = change["where"].replace("_", " ")
        return f"Number {paged(numbers) if change['pages'] else 'the pages'}, {where}"
    if act == "stamp":
        return (
            f"Write “{change['text']}” across {paged(numbers) if change['pages'] else 'every page'}"
        )
    if act == "shrink":
        was, less = change.get("was"), change.get("less")
        sizes = f" ({megabytes(was)} → {megabytes(less)})" if was and less else ""
        return f"Make the file smaller{sizes}"
    return {
        "searchable": "Recognize the words, so that they can be searched and copied",
        "clean": "Clean up the scanned pages",
    }[act]


def megabytes(size: int | None) -> str:
    size = size or 0
    return f"{size / 1e6:.1f} MB" if size >= 1e6 else f"{max(1, round(size / 1e3))} KB"


def whereto(change: Change, now: Ids) -> str:
    if change["after"] == "end":
        return "to the end" if change["action"] == "move" else "at the end"
    there = [one for one in change["before"] if one in now]
    if not there:
        return "to the front" if change["action"] == "move" else "at the front"
    return f"behind page {now.index(there[-1]) + 1}"
