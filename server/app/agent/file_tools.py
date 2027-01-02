"""The tools that change files (SPEC §F23): `open_file` shows one with its lines or cells
numbered, `edit_file`, `edit_cells` and `edit_sheet` draft changes to it. Nothing changes in a file
before Jake applies a draft; what they do to it is `edits/`."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from pydantic import Field, model_validator

from ..edits import board, cells
from ..edits.cells import CellChange
from ..edits.desk import SheetStep
from ..edits.reach import WORDS, Editable, closest
from ..edits.service import PLAIN, Edits, Page
from ..edits.text import LineChange, Refused
from ..errors import AppError
from ..files.service import suffix
from ..schemas import FileChange, FileDraft
from .outcome import Arguments, Outcome, clean, part_size, steps_of

if TYPE_CHECKING:
    from .loop import AgentRun

FILE = "The file's name. Leave empty for the newest one in this chat."
NEAR = 2  # Lines shown on each side of one that was looked for.
SAID = 12  # Changes said back one by one.


class OpenFileArgs(Arguments):
    file: str = Field(default="", max_length=300, description=FILE)
    sheet: str = Field(
        default="",
        max_length=100,
        description="For a spreadsheet, the sheet's name. Leave empty for the first one.",
    )
    find: str = Field(
        default="",
        max_length=200,
        description="Only the lines or rows with these words and the ones around them. For "
        "finding a place in a long file.",
    )
    part: int = Field(default=1, ge=1, le=999, description="A long file comes in parts.")


class EditFileArgs(Arguments):
    file: str = Field(default="", max_length=300, description=FILE)
    changes: list[LineChange] = Field(min_length=1, max_length=300)


class EditCellsArgs(Arguments):
    file: str = Field(default="", max_length=300, description=FILE)
    sheet: str = Field(
        default="", max_length=100, description="The sheet's name. Leave empty for the first one."
    )
    changes: list[CellChange] = Field(
        min_length=1,
        max_length=300,
        description="In order: each change is made on the sheet as the ones before leave it.",
    )


class EditSheetArgs(Arguments):
    steps: list[SheetStep] = Field(min_length=1, max_length=40, description="In order.")
    file: str = Field(default="", max_length=300, description=FILE)
    sheet: str = Field(
        default="",
        max_length=100,
        description="The name of the sheet they're about. Leave empty for the first one.",
    )

    @model_validator(mode="before")
    @classmethod
    def listed(cls, data: Any) -> Any:
        return steps_of(data, {"file", "sheet"})


def pick(agent: AgentRun, name: str) -> Editable | Outcome:
    files = [file for file in agent.context.files if file.kind in WORDS]
    found = closest(name, files)
    if found is not None:
        return found
    other = closest(name, agent.context.files)
    if other is not None:
        what, tool = ("picture", "edit_picture") if other.kind == "image" else ("PDF", "edit_pdf")
        use = f": use {tool}" if tool in agent.names else " and can't be changed here"
        return Outcome(f'"{other.name}" is a {what}{use}.', "failed", f"A {what}")
    names = ", ".join(f'"{file.name}"' for file in files[:12]) or "none"
    return Outcome(f"There's no file by that name here. The files are: {names}.", "failed", "")


def mine(agent: AgentRun) -> Edits:
    assert agent.agent.edits is not None
    return agent.agent.edits


async def opened(agent: AgentRun, file: Editable, kind: str = "") -> Page | Outcome:
    try:
        return await mine(agent).page(file.ref, kind)
    except AppError as exc:
        return Outcome(f"Couldn't open the file: {exc.message}", "failed", "Couldn't open")


async def seen(agent: AgentRun, file: Editable, page: Page) -> tuple[Page, bool]:
    """A file as a model is to see it: a spreadsheet with what's drafted for it so far, which the
    next changes come on top of. And whether there's anything of that."""
    if page.kind != "sheet":
        return page, False
    return await mine(agent).so_far(page, agent.run.message.id, file.draft)


def around(lines: list[str], words: str) -> list[str]:
    """The lines with these words, and their neighbours."""
    wanted = words.casefold().split()
    hits = [n for n, line in enumerate(lines) if all(w in line.casefold() for w in wanted)]
    keep = {m for n in hits for m in range(n - NEAR, n + NEAR + 1)}
    out: list[str] = []
    for n, line in enumerate(lines):
        if n in keep:
            out.append(line)
        elif out and out[-1] != "…":
            out.append("…")
    return out


def parts_of(lines: list[str], size: int) -> list[list[str]]:
    parts: list[list[str]] = [[]]
    used = 0
    for line in lines:
        if used + len(line) > size and parts[-1]:
            parts.append([])
            used = 0
        parts[-1].append(line)
        used += len(line) + 1
    return parts


def shown(
    agent: AgentRun, page: Page, args: OpenFileArgs, size: int, drafted: bool = False
) -> tuple[str, str]:
    """A file as the model gets it, and a word about how much of it that is."""
    name = page.opened.called
    if page.kind == "sheet":
        sheet = cells.find_sheet(page.sheets, args.sheet)
        agent.opened.add((page.opened.ref, sheet.name.casefold()))
        lines, count = cells.told(sheet, 1 if args.find else args.part, size)
        if args.find:
            every, _ = cells.told(sheet, 1, 10**9)
            lines = [every[0], *around(every[1:], args.find)]
        others = [f'"{other.name}"' for other in page.sheets if other is not sheet]
        so_far = " as the changes drafted so far leave it" if drafted else ""
        head = f'"{name}", sheet "{sheet.name}"{so_far}: the first empty row is {sheet.rows + 1}.'
        if others:
            head += f" Its other sheets: {', '.join(others)}."
        if sheet.truncated:
            head += " It's larger than what can be changed here: the rest is left out."
        if suffix(page.opened.name) in (".xlsx", ".xlsm"):
            besides = board.there(page.opened.data, sheet.index)
            head += f" On it there's also {'; '.join(besides)}." if besides else ""
    else:
        assert page.lines is not None
        agent.opened.add((page.opened.ref, ""))
        every = page.lines.told()
        found = parts_of(around(every, args.find) if args.find else every, size)
        count = len(found)
        lines = found[min(args.part, count) - 1]
        head = f'"{name}" as it is now. L and a number in front of a line is its number.'
    if not any(lines):
        head += f' Nothing in it says "{args.find}".' if args.find else " It's empty."
    more = (
        f"\n(Part {min(args.part, count)} of {count}. Open part {min(args.part, count) + 1} when "
        "you need the rest.)"
        if args.part < count
        else ""
    )
    detail = f"Part {args.part} of {count}" if count > 1 else ""
    return clean(head + "\n\n" + "\n".join(lines) + more), detail


async def open_file(agent: AgentRun, args: OpenFileArgs) -> Outcome:
    file = pick(agent, args.file)
    page = await opened(agent, file) if isinstance(file, Editable) else file
    if isinstance(page, Outcome):
        return page
    from .tools import shingles

    try:
        view, drafted = (
            await seen(agent, file, page) if isinstance(file, Editable) else (page, False)
        )
        text, detail = shown(agent, view, args, part_size(agent), drafted)
    except Refused as exc:
        return Outcome(str(exc)[0].upper() + str(exc)[1:] + ".", "failed", "No such sheet")
    agent.private |= shingles(text)
    return Outcome(text, detail=detail, label=page.opened.called)


async def edit_file(agent: AgentRun, args: EditFileArgs) -> Outcome:
    file = pick(agent, args.file)
    page = await opened(agent, file) if isinstance(file, Editable) else file
    if isinstance(page, Outcome):
        return page
    if page.kind == "sheet":
        return Outcome("That's a spreadsheet: use edit_cells.", "failed", "A spreadsheet")
    numbered = any(change.line for change in args.changes)
    if numbered and (page.opened.ref, "") not in agent.opened:
        return await unseen(agent, page, "")
    assert isinstance(file, Editable)
    return await add(agent, file, page, list(args.changes))


async def edit_cells(agent: AgentRun, args: EditCellsArgs) -> Outcome:
    file = pick(agent, args.file)
    page = await opened(agent, file) if isinstance(file, Editable) else file
    if isinstance(page, Outcome):
        return page
    if page.kind != "sheet":
        return Outcome("That isn't a spreadsheet: use edit_file.", "failed", "Not a spreadsheet")
    assert isinstance(file, Editable)
    view, drafted = await seen(agent, file, page)
    try:
        sheet = cells.find_sheet(view.sheets, args.sheet)
    except Refused as exc:
        return Outcome(str(exc)[0].upper() + str(exc)[1:] + ".", "failed", "No such sheet")
    if (page.opened.ref, sheet.name.casefold()) not in agent.opened:
        return await unseen(agent, view, sheet.name, drafted)
    return await add(agent, file, page, list(args.changes), sheet.name)


PLACED = re.compile(r"(?<![\w\"])\$?[A-Za-z]{1,3}\$?\d+(?!\w)")


async def edit_sheet(agent: AgentRun, args: EditSheetArgs) -> Outcome:
    """Everything that's done to a spreadsheet besides typing into it. Columns go by their
    headings, which stand in the chat; who names cells by their places has to have seen them."""
    file = pick(agent, args.file)
    page = await opened(agent, file) if isinstance(file, Editable) else file
    if isinstance(page, Outcome):
        return page
    if page.kind != "sheet":
        return Outcome("That isn't a spreadsheet: use edit_file.", "failed", "Not a spreadsheet")
    assert isinstance(file, Editable)
    steps = list(args.steps)
    placed = {
        n
        for n, step in enumerate(steps)
        if step.action != "freeze"
        and PLACED.search(f"{step.cells} {step.when if step.when[:1] == '=' else ''}")
    }
    if placed and not any(ref == page.opened.ref for ref, _ in agent.opened):
        view, drafted = await seen(agent, file, page)
        try:
            for n in placed:
                known = board.settled(view.opened.data, steps[n], args.sheet)
                if known is None:
                    return await unseen(agent, view, args.sheet, drafted)
                steps[n] = known
        except Refused as exc:
            return Outcome(str(exc)[0].upper() + str(exc)[1:] + ".", "failed", "No such sheet")
    return await add(agent, file, page, steps, args.sheet)


async def unseen(agent: AgentRun, page: Page, sheet: str, drafted: bool = False) -> Outcome:
    """Numbers of a file it hasn't seen with its numbers are guesses: it gets them first."""
    text, _ = shown(agent, page, OpenFileArgs(sheet=sheet), part_size(agent), drafted)
    return Outcome(
        "Nothing is drafted yet: this is the file with its numbers. Check them, and send your "
        f"changes again.\n{text}",
        "failed",
        "Opened it first",
        label=page.opened.called,
    )


async def add(
    agent: AgentRun,
    file: Editable,
    page: Page,
    changes: list[LineChange] | list[CellChange] | list[SheetStep],
    sheet: str = "",
) -> Outcome:
    message = agent.run.message
    done = await mine(agent).add(page, message.chat_id, message.id, changes, sheet, file.draft)
    draft, name = done.draft, page.opened.called
    trouble = "; ".join(done.problems[:20])
    gone = "".join(f'\nNo longer drafted: "{one}".' for one in done.gone)
    if done.same:
        gone += f"\nThe file is like that already, so these are left out: {'; '.join(done.same)}."
    if draft is not None and draft.kind == "sheet" and draft.status == "pending":
        # What comes next goes on from there, also with a call that names no file.
        now = Editable(file.ref, name, "sheet", draft=draft.id)
        ours = {draft.id, file.draft or "-"}
        rest = [one for one in agent.context.files if one.draft not in ours]
        agent.context.files = [now, *rest]
    if draft is None or not done.fresh:
        text = f"Nothing drafted. {trouble}." if trouble else "Nothing drafted."
        if done.gone and not trouble:
            text = f'Changed the draft for "{name}".'
        detail = "" if done.gone else "Nothing to change"
        return Outcome(clean(text + gone), "done" if done.gone else "failed", detail, label=name)
    new = [change for change in draft.changes if change.id in done.fresh]
    count = f"{len(new)} change{'s' if len(new) != 1 else ''}"
    text = f'Drafted {count} to "{name}":\n' + "\n".join(said(new, draft, done.notes)) + gone
    if before := len(draft.changes) - len(new):
        text += (
            f"\nWith {before} drafted before, which {'is' if before == 1 else 'are'} still there."
        )
    if trouble:
        text += f"\nNot drafted: {trouble}. Correct these and send only them again."
    then = "The file is unchanged until the user applies these, under your answer."
    if draft.result and suffix(name) in PLAIN:
        text += (
            f"\nA {suffix(name)[1:].upper()} file can't hold this, so it's drafted as a new Excel "
            f'file made of it, "{draft.result.name}".'
        )
        then = "It isn't saved until the user does that, under your answer."
    text += (
        f"\n{then} Say in a sentence or two what you drafted (not that it's done), without "
        "listing it all."
    )
    return Outcome(clean(text), detail=f"{count} to review", label=name)


def said(changes: list[FileChange], draft: FileDraft, notes: dict[int, str]) -> list[str]:
    """What was drafted, as the file will have it, for the model to check and tell."""
    out = []
    for change in changes[:SAID]:
        if change.text:
            where = f" ({change.place})" if change.place else ""
            out.append(f"- {change.text}{where}")
            if note := notes.get(change.id):
                out.append("  " + note.replace("\n", "\n  "))
            continue
        if change.cells:
            one = "; ".join(
                f"{cell.cell or cell.label} {cell.before or 'empty'} → {cell.after or 'empty'}"
                for cell in change.cells[:SAID]
            )
            rest = len(change.cells) - SAID
            one += f"; and {rest} more cells" if rest > 0 else ""
        else:
            before = "".join(p.text for p in change.pieces if p.kind != "in")
            after = "".join(p.text for p in change.pieces if p.kind != "out")
            one = " → ".join(short(text) for text in (before, after) if text.strip())
        where = f" ({change.place})" if change.place else ""
        out.append(f"- {change.kind}{where}: {one}")
    if len(changes) > SAID:
        out.append(f"- and {len(changes) - SAID} more")
    if draft.effects:
        totals = "; ".join(
            f"{cell.cell}{f' ({cell.label})' if cell.label else ''} {cell.before or 'empty'} → "
            f"{cell.after or 'empty'}"
            for cell in draft.effects[:8]
        )
        out.append(f"Results that change with it: {totals}")
    return out


def short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= 160 else text[:159] + "…"
