"""The tools for pictures and PDFs (SPEC §F28): `edit_picture` and `edit_pdf` draft steps on one,
`look_at_file` shows it again. A model gets back what its steps came to, as a picture where it
sees, so it can put right what went wrong. Nothing changes in a file before Jake applies a draft;
what a step is and does is `edits/`."""

from __future__ import annotations

import asyncio
import re
from typing import TYPE_CHECKING, Any

from pydantic import Field, model_validator

from ..edits import looks, making, pages, photo
from ..edits.pages import PageStep
from ..edits.photo import PictureStep
from ..edits.reach import Editable, closest
from ..edits.service import Edits, Page
from ..edits.text import Change, Refused
from ..errors import AppError
from ..files.service import Opened, suffix
from ..schemas import FileDraft, FileResult
from .file_tools import OpenFileArgs, open_file, opened
from .outcome import Arguments, Outcome, clean, part_size, steps_of

if TYPE_CHECKING:
    from .loop import AgentRun

OVER = "Begin again from the file itself, without the steps drafted before."


class LookAtFileArgs(Arguments):
    file: str = Field(
        default="", max_length=300, description="Its name, when there are several files."
    )
    pages: str = Field(
        default="", max_length=60, description='Of a PDF: "3" or "2-5". Empty for the first ones.'
    )


class EditPictureArgs(Arguments):
    steps: list[PictureStep] = Field(min_length=1, max_length=20, description="In order.")
    file: str = Field(
        default="",
        max_length=300,
        description="The picture's name, when there are several. Otherwise it's the newest one.",
    )
    start_over: bool = Field(default=False, description=OVER)

    @model_validator(mode="before")
    @classmethod
    def listed(cls, data: Any) -> Any:
        return steps_of(data, {"file", "start_over"})


class EditPdfArgs(Arguments):
    steps: list[PageStep] = Field(max_length=40, description="In order.")
    file: str = Field(
        default="",
        max_length=300,
        description="The PDF's name, when there are several. Otherwise it's the newest one. "
        "For a new PDF out of several files, leave it empty and add each of them.",
    )
    name: str = Field(
        default="",
        max_length=120,
        description="What the new PDF is called, when it's put together from several files or has "
        "only some of the pages.",
    )
    start_over: bool = Field(default=False, description=OVER)

    @model_validator(mode="before")
    @classmethod
    def listed(cls, data: Any) -> Any:
        return steps_of(data, {"file", "name", "start_over"})


def mine(agent: AgentRun) -> Edits:
    assert agent.agent.edits is not None
    return agent.agent.edits


# Which file --------------------------------------------------------------------------------------

NTH = re.compile(r"^(?:image|picture|photo|img|pic)?[\s_-]*(\d{1,2})(?:\.\w+)?$", re.I)


def choose(agent: AgentRun, name: str, kinds: tuple[str, ...]) -> Editable | Outcome:
    """The file a model means. With no name it's the newest of these kinds, the first kind before
    the others. Names it makes up count where there's no doubt: "image 2", or the only one."""
    files = agent.context.files
    some = [file for file in files if file.kind in kinds]
    if name.strip():
        if found := closest(name, files):
            return found
        photos = [file for file in files if file.kind == "image" and not file.draft][::-1]
        if (nth := NTH.match(name.strip())) and 0 < int(nth[1]) <= len(photos):
            return photos[int(nth[1]) - 1]
        if len(some) == 1:
            return some[0]
    for kind in kinds if not name.strip() else ():
        if newest := next((file for file in some if file.kind == kind), None):
            return newest
    names = ", ".join(dict.fromkeys(f'"{file.name}"' for file in some[:12])) or "none"
    return Outcome(f"There's no file by that name here. The files are: {names}.", "failed", "")


async def reached(
    agent: AgentRun, file: Editable, kind: str = ""
) -> tuple[Page, list[Change]] | Outcome:
    """A file, and the steps there are for it already."""
    if file.draft:
        try:
            return await mine(agent).stepped(file.draft)
        except AppError as exc:
            return Outcome(f"Couldn't open the file: {exc.message}", "failed", "Couldn't open")
    page = await opened(agent, file, kind)
    return page if isinstance(page, Outcome) else (page, [])


def key(file: Editable) -> str:
    return file.draft or file.ref


def unseen(agent: AgentRun, file: Editable, page: Page, known: list[Change], placed: bool) -> bool:
    """Whether places or page numbers are told of a file it hasn't seen as it is: steps of an
    earlier answer, or of a call beside this one, have moved them."""
    at, moved = agent.looked.get(key(file), (-1, False))
    if not placed or at >= 0:
        return placed and moved and at == agent.info.model_calls
    moving = photo.GEOMETRY if page.kind == "image" else pages.ORDERING
    return any(change["action"] in moving for change in known)


# Showing one -------------------------------------------------------------------------------------


async def look_at_file(agent: AgentRun, args: LookAtFileArgs) -> Outcome:
    file = choose(agent, args.file, ("image", "pdf"))
    if isinstance(file, Outcome):
        return file
    if file.kind not in making.KINDS:
        return await open_file(agent, OpenFileArgs(file=args.file))
    found = await reached(agent, file)
    if isinstance(found, Outcome):
        return found
    agent.looked[key(file)] = (agent.info.model_calls, False)
    return await shown(agent, file, *found, args.pages)


async def shown(
    agent: AgentRun, file: Editable, page: Page, known: list[Change], wanted: str = ""
) -> Outcome:
    """A file as it is with the steps drafted for it so far."""
    from .tools import shingles

    now, so_far = page.opened, " as it is."
    if known:
        every = [change["id"] for change in known]
        made = await mine(agent).result(file.draft, every)
        now, so_far = await mine(agent).files.open(made.ref), ", with the steps drafted so far."
    if now.kind == "image":
        text = about(now, *photo.size_of(now.data)) + so_far
        small = [await asyncio.to_thread(looks.picture, now.data)] if agent.sees else []
        return Outcome(clean(text), label=file.name, images=small)
    try:
        book = await asyncio.to_thread(pages.opened, now.data)
        numbers = pages.chosen(wanted, book.count)
    except Refused as exc:
        return Outcome(str(exc)[0].upper() + str(exc)[1:] + ".", "failed", "No such page")
    texts = await asyncio.to_thread(pages.texts, now.data, numbers)
    size, parts = part_size(agent), [about(now, count=book.count) + so_far]
    for number in numbers:
        said = texts[number].strip() or "(No words that can be read: empty, a scan or a picture.)"
        part = f"[Page {number}]\n{said}"
        if size < len(part) and len(parts) > 1:
            parts.append(f"(The pages from {number} on didn't fit: ask for them by number.)")
            break
        parts.append(part[: max(size, 200)])
        size -= len(part)
    text = clean("\n\n".join(parts))
    agent.private |= shingles(text)
    picture = await pictured(agent, now.data, numbers)
    if picture:
        text += f"\n\nThe picture shows {pages.paged(numbers[: looks.MOST])}."
    return Outcome(text, label=file.name, images=picture)


def about(opened: Opened, width: int = 0, height: int = 0, count: int = 0) -> str:
    size = pages.megabytes(len(opened.data))
    if count:
        return f'"{opened.name}": {pages.counted(count, "page")}, {size}'
    return f'"{opened.name}": {width:,} × {height:,} pixels, {suffix(opened.name)[1:]}, {size}'


async def pictured(agent: AgentRun, data: bytes, numbers: list[int]) -> list[bytes]:
    if not agent.sees or not numbers:
        return []
    try:
        return [await asyncio.to_thread(looks.sheet, data, numbers, mine(agent).tools)]
    except AppError:
        return []  # The words still say what's there.


# Changing one ------------------------------------------------------------------------------------


async def edit_picture(agent: AgentRun, args: EditPictureArgs) -> Outcome:
    file = choose(agent, args.file, ("image",))
    if isinstance(file, Outcome):
        return file
    if file.kind != "image":
        other = "edit_pdf" if file.kind == "pdf" else "edit_file"
        return Outcome(f'"{file.name}" isn\'t a picture: use {other}.', "failed", "Not a picture")
    found = await reached(agent, file)
    if isinstance(found, Outcome):
        return found
    placed = any(step.box for step in args.steps)
    return await stepped(agent, file, *found, args.steps, args.start_over, placed)


async def edit_pdf(agent: AgentRun, args: EditPdfArgs) -> Outcome:
    steps, names = list(args.steps), {}
    for step in steps:
        if step.action != "add":
            continue
        if not step.file.strip():
            return Outcome(
                "Nothing drafted. add needs file, the name of what's added.", "failed", "No name"
            )
        other = choose(agent, step.file, ("pdf", "image"))
        if isinstance(other, Outcome):
            return other
        names[step.file] = other
    base = based(agent, args, list(names.values()))
    if isinstance(base, Outcome):
        return base
    file, fresh = base
    if file.kind not in making.KINDS:
        return Outcome(f'"{file.name}" isn\'t a PDF: use edit_file.', "failed", "Not a PDF")
    known: list[Change] = []
    try:
        along = {name: await mine(agent).along(other.ref) for name, other in names.items()}
        if fresh:
            page = await mine(agent).page(file.ref, "pdf", True)
            file = Editable(file.ref, file.name, "pdf")
        else:
            found = await reached(agent, file, "pdf")
            if isinstance(found, Outcome):
                return found
            page, known = found
    except AppError as exc:
        return Outcome(f"Couldn't open the file: {exc.message}", "failed", "Couldn't open")
    page.names = along
    page.title = args.name.strip().removesuffix(".pdf") or page.title
    numbered = any((s.pages and s.action != "add") or s.after not in ("", "0") for s in steps)
    return await stepped(agent, file, page, known, steps, args.start_over, numbered)


def based(
    agent: AgentRun, args: EditPdfArgs, added: list[Editable]
) -> tuple[Editable, bool] | Outcome:
    """What the steps are done to, and whether that's a new PDF, put together from the files that
    are added."""
    if args.file.strip():
        file = choose(agent, args.file, ("pdf", "image"))
        if isinstance(file, Outcome):
            return file
        return file, file in added
    others = [file for file in agent.context.files if file not in added and file.kind == "pdf"]
    going = next((file for file in others if file.draft), None)
    if added and (not others or len(added) > 1 and (args.name.strip() or not going)):
        return added[0], True
    if going or others:
        return going if going and len(added) > 1 else others[0], False
    found = choose(agent, "", ("pdf", "image"))
    return found if isinstance(found, Outcome) else (found, False)


async def stepped(
    agent: AgentRun,
    file: Editable,
    page: Page,
    known: list[Change],
    steps: list[PictureStep] | list[PageStep],
    over: bool,
    placed: bool,
) -> Outcome:
    """Drafts them, on top of the ones there are, and gives back what came of it."""
    edits, message = mine(agent), agent.run.message
    if over:
        known = []
    elif unseen(agent, file, page, known, placed):
        agent.looked[key(file)] = (agent.info.model_calls, False)
        outcome = await shown(agent, file, page, known)
        outcome.text = (
            "Nothing is drafted yet: the steps before this moved what was there. This is how it "
            f"is now. Look where things are, and send this again.\n{outcome.text}"
        )
        outcome.status, outcome.detail = "failed", "Looked first"
        return outcome
    draft, tried = await edits.steps(page, message.chat_id, message.id, steps, known, file.draft)
    trouble = "; ".join(tried.problems[:20])
    if draft is None or draft.result is None:
        text = f"Nothing drafted. {trouble}." if trouble else "Nothing drafted."
        return Outcome(clean(text), "failed", "Nothing to change", label=page.name)
    moving = photo.GEOMETRY if page.kind == "image" else pages.ORDERING
    moved = over or any(step.action in moving for step in steps)
    if agent.looked.get(key(file)) == (agent.info.model_calls, True):
        moved = True  # By a call beside this one.
    of = "" if page.fresh else page.opened.name
    now = Editable(file.ref, draft.result.name, page.kind, draft=draft.id, of=of)
    agent.looked[draft.id] = agent.looked[key(file)] = (agent.info.model_calls, moved)
    rest = [one for one in agent.context.files if one.draft not in (draft.id, file.draft or "-")]
    agent.context.files = [now, *rest]
    made = await edits.files.open(draft.result.ref)
    images = []
    if agent.sees and page.kind == "image":
        images = [await asyncio.to_thread(looks.picture, made.data)]
    elif agent.sees:
        numbers = [one.n for one in draft.result.pages[: looks.MOST]]
        images = await pictured(agent, made.data, numbers)
    return Outcome(
        clean(told(draft, draft.result, made, trouble, tried.left, bool(images))),
        detail=f"{pages.counted(len(draft.changes), 'step')} to review",
        label=page.name,
        images=images,
    )


def told(
    draft: FileDraft,
    result: FileResult,
    made: Opened,
    trouble: str,
    left: list[str],
    sees: bool,
) -> str:
    steps = "\n".join(f"{n}. {change.text}" for n, change in enumerate(draft.changes, 1))
    text = f'Drafted for "{draft.filename}", all steps together:\n{steps}\n'
    text += "Result: " + about(made, result.width, result.height, result.count) + "."
    if trouble:
        text += f"\nNot done: {trouble}."
    if left:
        text += f"\nStill readable: {'; '.join(left)}. Black that out too if the user means it."
    if result.note:
        text += f"\nTell the user: {result.note}"
    if sees:
        numbers = pages.paged([one.n for one in result.pages[: looks.MOST]])
        what = "the result" if draft.kind == "image" else f"{numbers} of the result"
        text += (
            f"\nThe picture shows {what}. Check it: if something isn't as the user wanted, put it "
            "right with another call, whose steps come on top of these."
        )
    return text + (
        "\nThe file is unchanged until the user applies this, under your answer, where they see "
        "the result. Say in a sentence what you did, without listing the steps."
    )
