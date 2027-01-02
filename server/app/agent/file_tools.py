"""The tools that change files (SPEC §F23): `open_file` shows one with its lines or cells
numbered, `edit_file` and `edit_cells` draft changes to it. Nothing changes in a file before
Jake applies a draft; what they do to it is `edits/`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import Field

from ..edits import cells
from ..edits.cells import CellChange
from ..edits.reach import WORDS, Editable, closest
from ..edits.service import Page
from ..edits.text import LineChange, Refused
from ..errors import AppError
from ..schemas import FileChange, FileDraft
from .outcome import Arguments, Outcome, clean, part_size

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


async def opened(agent: AgentRun, file: Editable, kind: str = "") -> Page | Outcome:
    assert agent.agent.edits is not None
    try:
        return await agent.agent.edits.page(file.ref, kind)
    except AppError as exc:
        return Outcome(f"Couldn't open the file: {exc.message}", "failed", "Couldn't open")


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


def shown(agent: AgentRun, page: Page, args: OpenFileArgs, size: int) -> tuple[str, str]:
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
        head = f'"{name}", sheet "{sheet.name}": the first empty row is {sheet.rows + 1}.'
        if others:
            head += f" Its other sheets: {', '.join(others)}."
        if sheet.truncated:
            head += " It's larger than what can be changed here: the rest is left out."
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
        text, detail = shown(agent, page, args, part_size(agent))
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
    return await add(agent, page, list(args.changes))


async def edit_cells(agent: AgentRun, args: EditCellsArgs) -> Outcome:
    file = pick(agent, args.file)
    page = await opened(agent, file) if isinstance(file, Editable) else file
    if isinstance(page, Outcome):
        return page
    if page.kind != "sheet":
        return Outcome("That isn't a spreadsheet: use edit_file.", "failed", "Not a spreadsheet")
    try:
        sheet = cells.find_sheet(page.sheets, args.sheet)
    except Refused as exc:
        return Outcome(str(exc)[0].upper() + str(exc)[1:] + ".", "failed", "No such sheet")
    if (page.opened.ref, sheet.name.casefold()) not in agent.opened:
        return await unseen(agent, page, sheet.name)
    return await add(agent, page, list(args.changes), sheet.name)


async def unseen(agent: AgentRun, page: Page, sheet: str) -> Outcome:
    """Numbers of a file it hasn't seen with its numbers are guesses: it gets them first."""

    text, _ = shown(agent, page, OpenFileArgs(sheet=sheet), part_size(agent))
    return Outcome(
        "Nothing is drafted yet: this is the file with its numbers. Check them, and send your "
        f"changes again.\n{text}",
        "failed",
        "Opened it first",
        label=page.opened.called,
    )


async def add(
    agent: AgentRun, page: Page, changes: list[LineChange] | list[CellChange], sheet: str = ""
) -> Outcome:
    assert agent.agent.edits is not None
    message = agent.run.message
    draft, problems, fresh = await agent.agent.edits.add(
        page, message.chat_id, message.id, changes, sheet
    )
    name = page.opened.called
    trouble = "; ".join(problems[:20])
    if draft is None or not fresh:
        return Outcome(
            f"Nothing drafted. {trouble}." if trouble else "Nothing drafted.",
            "failed",
            "Nothing to change",
            label=name,
        )
    new = [change for change in draft.changes if change.id in fresh]
    count = f"{len(new)} change{'s' if len(new) != 1 else ''}"
    text = f'Drafted {count} to "{name}":\n' + "\n".join(said(new, draft))
    if trouble:
        text += f"\nNot drafted: {trouble}. Correct these and send only them again."
    text += (
        "\nThe file is unchanged until the user applies these, under your answer. Say in a "
        "sentence or two what you drafted (not that it's done), without listing it all."
    )
    return Outcome(clean(text), detail=f"{count} to review", label=name)


def said(changes: list[FileChange], draft: FileDraft) -> list[str]:
    """What was drafted, as the file will have it, for the model to check and tell."""
    out = []
    for change in changes[:SAID]:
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
