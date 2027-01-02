"""Pictures and PDFs in a draft (SPEC §F28): a model's steps on one, tried on the file, and what
comes of those Jake leaves ticked. What a step is, and how it's done, is photo.py's and pages.py's
business."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import PurePath
from typing import TYPE_CHECKING, Any

from ..craft.tool import Tools
from ..errors import AppError
from ..schemas import FileChange
from . import pages, photo
from .pages import PageStep
from .photo import PictureStep
from .text import Change, Refused

if TYPE_CHECKING:
    from .service import Page

KINDS = {"image": "photocraft", "pdf": "pdfcraft"}  # And what it's done with.
WORDED = ("replace", "black_out", "highlight")  # Steps that are about words that must be there.
SHOWN = 24  # Pages and steps that are told one by one.


@dataclass
class Done:
    """A file after its steps."""

    data: bytes
    name: str
    about: dict[str, Any]
    found: dict[int, dict[str, Any]] = field(default_factory=dict)


@dataclass
class Tried:
    changes: list[Change]
    shown: list[FileChange]
    problems: list[str]
    done: Done | None
    left: list[str] = field(default_factory=list)  # Where parts of blacked-out names still stand.


def make(page: Page, changes: list[Change], tools: Tools) -> Done:
    name = page.title or PurePath(page.name).stem
    if page.kind == "image":
        was = PurePath(page.opened.name).suffix
        picture = photo.render(page.opened.data, was.lower(), changes, tools, photo.front)
        about: dict[str, Any] = {"width": picture.width, "height": picture.height}
        about["note"] = picture.note
        about["still"] = not any(photo.moves(change) for change in changes)
        # ".jpeg" and ".JPG" stay what they are.
        same = photo.KINDS.get(was.lower()) == photo.KINDS[picture.ending]
        return Done(picture.data, name + (was if same else picture.ending), about)
    assert page.book is not None
    done = pages.render(page.book, changes, tools)
    about = {"count": len(done.pages), "pages": different(changes, done), "note": page.book.note}
    return Done(done.data, f"{name}.pdf", about, done.found)


def different(changes: list[Change], done: pages.Made) -> list[dict[str, Any]]:
    """The pages that are new or look different, or the first ones when none does."""
    touched: dict[int, None] = {}
    for change in changes:
        act, found = change["action"], done.found.get(change["id"], {})
        for n, one in enumerate(done.pages, 1):
            if act in (*WORDED, "delete", "keep"):
                mine = n in found.get("at", ())
            elif act == "shrink":
                mine = False
            else:
                mine = pages.on(change, one) and (act != "move" or one in change["pages"])
            if mine:
                touched[n] = None
    numbers = sorted(touched) or list(range(1, min(3, len(done.pages)) + 1))
    return [
        {"n": n, "was": int(one[1:]) if one[0] == "p" else None}
        for n in numbers[:SHOWN]
        for one in [done.pages[n - 1]]
    ]


def draft(
    page: Page,
    asked: Sequence[PictureStep | PageStep],
    known: list[Change],
    first: int,
    tools: Tools,
) -> Tried:
    """What's asked for, added to the steps there are, and done. What can't be is left out and
    said. All of it is about the file as the steps before this leave it."""
    changes, problems, old = [dict(change) for change in known], [], len(known)
    if page.first and not known:  # It's the first page already when it's asked about.
        changes.append(pages.brought(page.first, first))
        known, first = [dict(changes[0])], first + 1
    for step in asked:
        try:
            change = drafted(page, step, known)
        except Refused as exc:
            problems.append(f"{step.action}: {exc}")
            continue
        change["id"] = first
        if change["action"] == "add":
            change["pages"] = pages.named(first, change)
        first += 1
        changes.append(change)
        if page.fresh and not old and change["action"] == "add":
            known = [dict(one) for one in changes]  # A new one begins with what's put into it.
    done: Done | None = None
    while len(changes) > old:
        try:
            done = make(page, changes, tools)
        except AppError as exc:  # The newest is the likeliest not to go.
            problems.append(f"{changes.pop()['action']}: {exc.message}")
            continue
        if not missing(changes[old:], done, problems):
            break
        changes = [change for change in changes if not change.pop("gone", False)]
        done = None
    for n, change in enumerate(changes[old:], old):
        change["label"] = told(page, change, changes[:n], known)
    gone = [one for c in changes[old:] if c["action"] == "black_out" for one in c["find"]]
    left = pages.left(done.data, gone) if done and gone else []
    return Tried(changes, [said(change) for change in changes], problems, done, left)


def drafted(page: Page, step: PictureStep | PageStep, known: list[Change]) -> Change:
    if isinstance(step, PictureStep):
        assert page.size is not None
        view = photo.looked(page.size, known)
        if step.action == "straighten":
            step = photo.leveled(step, photo.laid(photo.upright(page.opened.data), view))
        return photo.drafted(step, page.size, view)
    assert page.book is not None
    return pages.drafted(step, page.book, known, page.names.get(step.file))


def missing(changes: list[Change], done: Done, problems: list[str]) -> bool:
    """Words that weren't found are said, and aren't looked for again. Whether any step has nothing
    left to do for it."""
    again = False
    for change in changes:
        found = done.found.get(change["id"], {})
        change |= {key: found[key] for key in ("places", "was", "less", "too") if found.get(key)}
        if change["action"] not in WORDED:
            continue
        none = [one for one in change["find"] if not found.get("words", {}).get(one)]
        if none:
            quoted = ", ".join(f'"{one}"' for one in none)
            are = "isn't" if len(none) == 1 else "aren't"
            problems.append(f"{change['action']}: {quoted} {are} in the file as text")
        for sort in change.get("sorts", []):
            if not found.get("sorts", {}).get(sort):
                problems.append(f"black_out: no {pages.SORTS[sort]} were found")
        left = [one for one in change["find"] if one not in none]
        sorts = [one for one in change.get("sorts", []) if found.get("sorts", {}).get(one)]
        if left != change["find"] or sorts != change.get("sorts", sorts):
            change["find"] = left
            if "sorts" in change:
                change["sorts"] = sorts
            change["gone"] = not left and not sorts and not change.get("box")
            again = True
    return again


def told(page: Page, change: Change, before: list[Change], known: list[Change]) -> str:
    """A step in words. Pages have the numbers the model and Jake know them by."""
    if page.kind == "image":
        assert page.size is not None
        return photo.told(change, page.size, before)
    assert page.book is not None
    return pages.told(change, page.book, known)


def said(change: Change) -> FileChange:
    return FileChange(id=change["id"], kind="change", text=change.get("label", ""))


def spoken(one: dict[str, Any]) -> str:
    """A drafted change in a few words."""
    if one.get("text"):
        return str(one["text"])
    cells = one.get("cells") or []
    few = ", ".join(f"{cell['cell']} {cell['after'] or cell['before']}" for cell in cells[:4])
    few += f" and {len(cells) - 4} more cells" if len(cells) > 4 else ""
    does = {"add": "add", "remove": "remove"}.get(one["kind"], "type")
    return f"{does} {few}"


def record(row: dict[str, Any], shown: list[dict[str, Any]]) -> str:
    """What a model is told of steps it drafted earlier, or nothing where the usual words do. Those
    are what later ones are added to (`Edits.begun`)."""
    if row["kind"] not in (*KINDS, "sheet"):
        return ""
    if row["status"] == "pending":
        what = "not applied yet"
    elif row["made_ref"]:
        what = "kept by the user as a new file"
    else:
        return ""
    steps = "; ".join(spoken(one) for one in shown[:SHOWN])
    steps += f"; and {len(shown) - SHOWN} more" if len(shown) > SHOWN else ""
    more = "" if row["next_id"] or row["made_ref"] else " A new call goes on from there."
    return f'\n\n[The steps drafted here for "{row["filename"]}", {what}: {steps}.{more}]'
