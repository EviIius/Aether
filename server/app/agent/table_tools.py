"""`query_table` answers questions about the spreadsheets in a chat with SQL (SPEC §F23): totals are
worked out over every row, and the user sees what was asked. It only reads."""

from __future__ import annotations

import asyncio
import re
from typing import TYPE_CHECKING

from pydantic import ConfigDict, Field

from ..edits import asking
from ..edits.asking import Rows, Tables
from ..edits.reach import Editable
from ..edits.text import Refused
from ..errors import AppError
from ..files.earlier import version
from .file_tools import opened, pick, seen
from .outcome import Arguments, Outcome, clean

if TYPE_CHECKING:
    from .loop import AgentRun

MOST = 6  # Files whose tables can be asked together.


class QueryTableArgs(Arguments):
    model_config = ConfigDict(extra="ignore")  # A sheet's name beside the SQL is no slip.

    sql: str = Field(
        max_length=6000,
        description="One SELECT, as SQLite has it: names with spaces in double quotes, words in "
        "single ones, dates as '2027-01-31', strftime('%Y-%m', \"Date\") for the month.",
    )
    file: str = Field(
        default="",
        max_length=300,
        description="Only to ask the tables of one file. Leave empty for all spreadsheets here.",
    )


async def query_table(agent: AgentRun, args: QueryTableArgs) -> Outcome:
    from .tools import shingles

    files = among(agent, args.file)
    if isinstance(files, Outcome):
        return files
    found = await tables(agent, files)
    if isinstance(found, Outcome):
        return found
    base, names, drafted = found
    label = names[0] if len(names) == 1 else f"{len(names)} spreadsheets"
    if not args.sql.strip():
        return Outcome(clean(f"The tables are:\n{base.told()}"), detail="Its columns", label=label)
    try:
        answer = await asyncio.to_thread(base.ask, args.sql)
    except Refused as exc:
        text = f"That didn't work: {exc}.\nThe tables are:\n{base.told()}"
        return Outcome(clean(text), "failed", "Asked again", label=label, code=args.sql.strip())
    text = asking.told(answer)
    if answer.nothing and (first := base.first(answer.sql)):
        text += f"\nNothing matches the conditions. Check how they're written.\n{first}"
    agent.private |= shingles(text)
    so_far = ", with the changes drafted so far" if drafted else ""
    head = f"Worked out over all rows{so_far}. Use these numbers as they are:\n"
    detail = f"= {answer.single}" if answer.single else asking.counted(answer.count)
    return Outcome(clean(head + text), detail=detail, label=label, code=answer.sql)


def among(agent: AgentRun, name: str) -> list[Editable] | Outcome:
    """The spreadsheets that are meant, each once: as the newest draft leaves it."""
    if name.strip():
        file = pick(agent, name)
        if isinstance(file, Outcome):
            return file
        if file.kind != "sheet":
            return Outcome(f'"{file.name}" isn\'t a spreadsheet.', "failed", "Not a spreadsheet")
        return [file]
    once = dict[str, Editable]()
    for file in agent.context.files:
        if file.kind == "sheet":
            once.setdefault(file.ref, file)
    return list(once.values())[:MOST]


async def tables(
    agent: AgentRun, files: list[Editable]
) -> tuple[Tables, list[str], bool] | Outcome:
    """Their tables in one database, which is kept as long as the files are as they were."""
    views, names, drafted, trouble = [], [], False, Outcome("There's no spreadsheet.", "failed")
    for file in files:
        page = await opened(agent, file)
        if isinstance(page, Outcome):
            trouble = page
            continue
        view, changed = await seen(agent, file, page)
        drafted = drafted or changed
        views.append(view.opened)
        names.append(page.opened.name)
    if not views:
        return trouble
    key = " ".join(f"{one.ref}:{version(one.data)}" for one in views)
    if key not in agent.tables:
        try:
            rows = await asyncio.to_thread(read, [(one.data, one.name) for one in views])
            agent.tables = {key: await asyncio.to_thread(Tables, rows)}
        except AppError as exc:
            return Outcome(f"Couldn't read the tables: {exc.message}", "failed", "Couldn't read")
    return agent.tables[key], names, drafted


def read(files: list[tuple[bytes, str]]) -> list[Rows]:
    """What's in some files, the first of them first. A name that two sheets have says which file
    it's of."""
    out = list[Rows]()
    for data, name in files:
        there = asking.tables_of(data, name)
        taken = {one.name.casefold() for one in out}
        for one in there:
            if one.name.casefold() in taken:
                one.name = f"{re.sub(r'[.][^.]+$', '', name)} {one.name}"
        out += there
    if not out:
        raise AppError("bad_input", "There are no tables in it.", 422)
    return out
