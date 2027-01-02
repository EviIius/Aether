"""Drafted changes to files: made by a tool while an answer is written, kept with the answer,
applied by Jake (all of them or the ones he leaves ticked), and taken back again.

What a file is and where its changes go is the reader's business (files/service.py): one of
Aether's own files changes in place, of any other an edited copy is kept."""

from __future__ import annotations

import asyncio
import hashlib
import json
import shutil
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import PurePath
from typing import Any

from ..craft.tool import Tools
from ..db import messages
from ..db.connections import now, uid
from ..db.core import Store
from ..errors import AppError
from ..files import from_csv
from ..files.earlier import version
from ..files.service import (
    TEXT_OF_ANSWER,
    Files,
    Opened,
    free,
    mime_of,
    model_of,
    safe_name,
    suffix,
    write,
)
from ..files.sheet import Delimited
from ..files.sheet_steps import Came
from ..files.slides import Deck
from ..files.word import Word
from ..office import docx, naming
from ..schemas import FileCell, FileChange, FileDraft, FilePreview, FileResult
from . import board, cells, making, markdown, pages, photo, preview, text
from .cells import CellChange, Sheet
from .desk import SheetStep
from .lines import Listing, listing
from .pages import Along, Book, PageStep
from .photo import PictureStep
from .text import Change, LineChange, Refused

KINDS = ("word", "sheet", "slides", "text")
PLAIN = (".csv", ".tsv")  # Spreadsheets that hold words and nothing else.
LOOKS = 6  # Results of one draft that are kept, as ticks come and go.


@dataclass
class Page:
    """A file opened for changing: what its changes are drafted on."""

    opened: Opened
    lines: Listing | None = None  # A document, a deck or a text file.
    sheets: list[Sheet] = field(default_factory=list)  # A spreadsheet.
    text: str = ""
    notes: bool = False  # An answer that's notes: its sections are numbered.
    size: tuple[int, int] | None = None  # A picture: how large it's seen.
    book: Book | None = None  # A PDF.
    fresh: bool = False  # A new PDF, put together from files. `opened` is the first of them.
    first: Along | None = None  # A picture that becomes one, which is its first page by itself.
    names: dict[str, Along] = field(default_factory=dict)  # Other files, as they were named.
    title: str = ""  # What the result is called once it's a file of its own.
    csv: Opened | None = None  # What `opened`, a workbook, is made of: a CSV can't hold a chart.

    @property
    def kind(self) -> str:
        return "pdf" if self.fresh else self.opened.kind

    @property
    def name(self) -> str:
        """What it's called on its card."""
        name = self.opened.name
        return f"{self.title or name.removesuffix(suffix(name))}.pdf" if self.fresh else name

    @property
    def version(self) -> str:
        return version((self.csv or self.opened).data)

    @property
    def answer(self) -> str:
        """The id of the answer whose own text this is, if it is one's."""
        match = TEXT_OF_ANSWER.match(self.opened.ref)
        return match[1] if match else ""


def page_of(opened: Opened, kind: str = "", fresh: bool = False) -> Page:
    """`kind` is what a picture is opened for, when that's to be a PDF, and `fresh` whether a new
    one is put together, of which this file is the first, or a workbook made of a CSV."""
    if kind == "pdf" and (fresh or opened.kind == "image"):
        it = Along(opened.ref, opened.name, version(opened.data), 1, opened.data, True)
        first = None if fresh else it
        return Page(opened, book=Book(b"", 0, [], {it.ref: it}), fresh=True, first=first)
    if opened.kind == "image":
        return Page(opened, size=photo.size_of(opened.data))
    if opened.kind == "pdf":
        return Page(opened, book=pages.opened(opened.data))
    if opened.kind not in KINDS:
        raise AppError("not_editable", "Only Word, Excel, PowerPoint and text files.", 422)
    if fresh and suffix(opened.name) in PLAIN:
        name = PurePath(opened.name).stem
        data = from_csv.workbook_of(opened.data, suffix(opened.name), name)
        book = replace(opened, name=f"{name}.xlsx", mime=mime_of(f"{name}.xlsx"), data=data)
        return Page(book, sheets=cells.sheets(model_of(book)), csv=opened)
    model = model_of(opened)
    if opened.kind == "sheet":
        return Page(opened, sheets=cells.sheets(model))
    return Page(opened, listing(model), text=str(model.get("text") or ""))


def changed(page: Page, changes: list[Change], keep: set[int]) -> bytes:
    """The file with the kept changes made."""
    data = page.opened.data
    kept = [change for change in changes if change["id"] in keep]
    if page.kind == "sheet":
        return in_sheet(page, changes, keep)[0]
    assert page.lines is not None
    if page.kind == "text":
        fresh = text.written(page.text, page.lines, kept)
        return (markdown.finished(fresh, page.notes) if page.answer else fresh).encode("utf-8")
    ops = text.operations(page.lines, kept)
    return Word(data).apply(ops) if page.kind == "word" else Deck(data).apply(ops)


def in_sheet(page: Page, changes: list[Change], keep: set[int]) -> tuple[bytes, list[Came]]:
    """A spreadsheet with the kept changes made, and where its steps are to be seen."""
    data, ending = page.opened.data, suffix(page.opened.name)
    ops = cells.edits(changes, keep)
    if ending in PLAIN:
        return Delimited(data, ending).apply(ops), []
    return board.made(data, ops)


@dataclass
class Drafted:
    changes: list[Change]
    shown: list[FileChange]
    effects: list[FileCell]
    problems: list[str]
    notes: dict[int, str] = field(default_factory=dict)  # What's told of a step to a model.
    gone: list[str] = field(default_factory=list)  # Steps that were only drafted, taken out again.
    same: list[str] = field(default_factory=list)  # Steps that would change nothing.


@dataclass
class Added:
    """What came of asking for changes."""

    draft: FileDraft | None
    problems: list[str]  # What couldn't be done.
    fresh: list[int] = field(default_factory=list)  # The numbers of the new changes.
    notes: dict[int, str] = field(default_factory=dict)
    gone: list[str] = field(default_factory=list)
    same: list[str] = field(default_factory=list)


Wanted = Sequence[LineChange | CellChange | SheetStep]


def drafted(page: Page, asked: Wanted, known: list[Change], sheet: str = "") -> Drafted:
    """What's asked for, added to the changes there are, tried on the file, and as Jake sees
    it. A change the file won't take is left out and said."""
    changes, notes = [dict(change) for change in known], dict[int, str]()
    gone, same = list[str](), list[str]()
    before = len(changes)
    if page.answer and page.lines:  # Its empty lines follow by themselves (markdown.finished).
        empty = {line.n for line in page.lines.lines if not line.text.strip()}
        asked = [
            one
            for one in asked
            if not (isinstance(one, LineChange) and one.action == "delete" and one.line in empty)
        ]
    stepping = any(isinstance(one, SheetStep) for one in asked)
    try:
        if page.kind == "sheet" and (stepping or any(one["do"] == "step" for one in known)):
            wanted = [one for one in asked if isinstance(one, SheetStep | CellChange)]
            tried = board.draft(page.opened.data, wanted, changes, sheet)
            problems, notes, gone, same = tried.problems, tried.notes, tried.gone, tried.same
        elif page.kind == "sheet":
            problems = cells.draft(
                page.sheets, sheet, [one for one in asked if isinstance(one, CellChange)], changes
            )
        else:
            assert page.lines is not None
            problems = text.draft(
                page.lines, [one for one in asked if isinstance(one, LineChange)], changes
            )
    except Refused as exc:
        return Drafted(known, [], [], [str(exc)])
    number = max((int(change.get("id") or 0) for change in known), default=0)
    for change in changes:
        if not change.get("id"):
            number += 1
            change["id"] = number
    after = None
    while changes:
        try:
            after = changed(page, changes, {change["id"] for change in changes})
            break
        except AppError as exc:  # Take out the one that doesn't go: the newest is the likeliest.
            culprit = next((c for c in reversed(changes) if refused(page, c)), changes[-1])
            changes.remove(culprit)
            problems.append(exc.message)
            if len(problems) > before + len(asked) + 5:
                break
    if after is None:
        return Drafted([], [], [], problems, gone=gone, same=same)
    if page.kind != "sheet":
        assert page.lines is not None
        plain = suffix(page.opened.name) != ".md"
        shown = [
            (None if plain else markdown.seen(page.lines, change)) or text.seen(page.lines, change)
            for change in changes
        ]
        found: list[FileCell] = []
    else:
        done = page_of(replace(page.opened, data=after)).sheets
        shown = cells.seen(changes, page.sheets, done)
        ops = cells.edits(changes, {change["id"] for change in changes})
        found = cells.effects(cells.trail(ops), page.sheets, done, cells.numbered(ops, done))
        for one in shown:
            wrong = [c for c in one.cells if c.formula and c.after.startswith("#")]
            problems += [f"{c.cell} {c.formula} gives {c.after}" for c in wrong]
    for change, one in zip(changes, shown, strict=True):
        one.id = change["id"]
    return Drafted(changes, shown, found, problems, notes, gone, same)


def refused(page: Page, change: Change) -> bool:
    try:
        changed(page, [change], {change["id"]})
    except AppError:
        return True
    return False


# Kept with the answer -------------------------------------------------------------------------


def build(row: dict[str, Any]) -> FileDraft:
    ref, kind = str(row["ref"]), row["kind"]
    if TEXT_OF_ANSWER.match(ref):  # What Jake opens and downloads is the Word file made of it.
        ref, kind = f"{ref.removesuffix('md')}docx", "word"
    return FileDraft(
        id=str(row["id"]),
        ref=ref,
        filename=str(row["filename"]),
        kind=kind,
        message_id=str(row["message_id"]),
        status=row["status"],
        changes=[FileChange(**item) for item in json.loads(row["shown_json"])],
        effects=[FileCell(**item) for item in json.loads(row["effects_json"])],
        undoable=row["status"] == "applied" and bool(row["applied_version"]),
        result=FileResult(**json.loads(row["result_json"])) if row["result_json"] else None,
        owned=ref.startswith(("doc:", "library:")),
        made=str(row["made_ref"] or ""),
        went_on=row["status"] == "pending" and row["next_status"] in ("pending", "applied"),
        goes_on_from=row["before_id"],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


# A draft, what became of the one that goes on from it, and the one it goes on from itself.
DRAFT = (
    "SELECT d.*, n.status AS next_status, (SELECT b.id FROM file_drafts b WHERE b.next_id=d.id "
    "ORDER BY b.updated_at DESC LIMIT 1) AS before_id FROM file_drafts d "
    "LEFT JOIN file_drafts n ON n.id=d.next_id "
)


def packed(items: list[Any]) -> str:
    return json.dumps([item.model_dump() for item in items], ensure_ascii=False)


class Edits:
    """The drafts of every answer, and what applying them does."""

    def __init__(self, store: Store, files: Files, tools: Tools) -> None:
        self.store, self.files, self.tools = store, files, tools
        self.folder = files.folder / "undo"

    def can(self, kind: str) -> bool:
        """Whether files of this kind can be changed here: pictures and PDFs take a program."""
        needs = making.KINDS.get(kind)
        return kind in KINDS if needs is None else self.tools.there(needs)

    async def page(self, ref: str, kind: str = "", fresh: bool = False) -> Page:
        page = await asyncio.to_thread(page_of, await self.files.open(ref), kind, fresh)
        if page.answer:
            page.notes = naming.is_notes(await messages.message(self.store, page.answer))
        return page

    async def row(self, identifier: str) -> dict[str, Any]:
        row = await self.store.one(DRAFT + "WHERE d.id=?", (identifier,))
        if not row:
            raise AppError("not_found", "Those changes no longer exist.", 404)
        return dict(row)

    async def draft(self, identifier: str) -> FileDraft:
        return await self.named(build(await self.row(identifier)))

    async def named(self, draft: FileDraft) -> FileDraft:
        """With what the file is called that it was kept as."""
        if draft.made:
            ident = draft.made.removeprefix("doc:")
            doc = await self.store.one("SELECT name FROM docs WHERE id=?", (ident,))
            draft.made_name = str(doc["name"]) if doc else ""
        return draft

    async def of(self, message_id: str) -> list[FileDraft]:
        rows = await self.store.rows(
            DRAFT + "WHERE d.message_id=? ORDER BY d.created_at,d.id", (message_id,)
        )
        return [await self.named(build(dict(row))) for row in rows]

    async def begun(
        self, page: Page, message_id: str, draft: str = "", stepping: bool = False
    ) -> tuple[Page, dict[str, Any] | None, list[Change]]:
        """What more changes to a file are added to: the draft this answer has begun, or `draft`,
        the one of an earlier answer that a spreadsheet goes on from as long as he hasn't applied
        it. With its changes as they fit the file now. A CSV that gets steps is a workbook."""
        row = (
            await self.row(draft)
            if draft
            else await self.store.one(
                DRAFT + "WHERE d.message_id=? AND d.ref=? AND d.status='pending'",
                (message_id, page.opened.ref),
            )
        )
        if row is None or row["status"] != "pending":
            row = None
        plain = page.csv is None and suffix(page.opened.name) in PLAIN
        if plain and (stepping or row and row["result_json"]):
            page, plain = await asyncio.to_thread(page_of, page.opened, "sheet", True), False
        if row is None:
            return page, None, []
        there, changes = dict(row), json.loads(row["changes_json"])
        if row["version"] == page.version:
            return page, there, changes
        if page.kind == "sheet" and not plain:
            every = {change["id"] for change in changes}
            kept, _ = await asyncio.to_thread(board.again, page.opened.data, changes, every)
            return page, there, kept
        return page, (there if row["message_id"] == message_id else None), []

    async def so_far(self, page: Page, message_id: str, draft: str = "") -> tuple[Page, bool]:
        """A spreadsheet as what's drafted for it so far leaves it, for a model to see, and whether
        that's anything."""
        page, _, known = await self.begun(page, message_id, draft)
        if not known:
            return page, False
        every = {change["id"] for change in known}
        data = await asyncio.to_thread(changed, page, known, every)
        seen = await asyncio.to_thread(page_of, replace(page.opened, data=data))
        return seen, True

    async def add(
        self,
        page: Page,
        chat_id: str,
        message_id: str,
        asked: Wanted,
        sheet: str = "",
        draft: str = "",
    ) -> Added:
        """What an answer asks to change, added to what there is for this file (`begun`)."""
        stepping = any(isinstance(one, SheetStep) for one in asked)
        page, there, known = await self.begun(page, message_id, draft, stepping)
        had = {change["id"] for change in known}
        found = await asyncio.to_thread(drafted, page, asked, known, sheet)
        out = Added(
            build(there) if there else None, found.problems, [], found.notes, found.gone, found.same
        )
        if found.gone and not found.changes:  # There's nothing left of it.
            assert there is not None
            out.draft = await self.dismiss(str(there["id"]))
            return out
        out.fresh = [change["id"] for change in found.changes if change["id"] not in had]
        if not out.fresh and not (known and found.changes != known):
            return out
        if page.answer:
            docx.prepare(page.text)  # Seeing the changes in the file comes next.
        stamp, result = now(), None
        if page.csv:
            size = len(page.opened.data)
            result = FileResult(ref="", name=page.opened.name, bytes=size, same=False, fresh=True)
        values = (
            page.version, json.dumps(found.changes, ensure_ascii=False), packed(found.shown),
            packed(found.effects), result and result.model_dump_json(), stamp,
        )  # fmt: skip
        if there and there["message_id"] == message_id:
            identifier = str(there["id"])
            await self.store.execute(
                "UPDATE file_drafts SET version=?,changes_json=?,shown_json=?,effects_json=?,"
                "result_json=?,updated_at=? WHERE id=?",
                (*values, identifier),
            )
        else:
            identifier = uid()
            about = (page.opened.ref, (page.csv or page.opened).called, page.kind)
            await self.store.execute(
                "INSERT INTO file_drafts(version,changes_json,shown_json,effects_json,result_json,"
                "updated_at,id,ref,filename,kind,chat_id,message_id,created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (*values, identifier, *about, chat_id, message_id, stamp),
            )
            if there:
                await self.store.execute(
                    "UPDATE file_drafts SET next_id=? WHERE id=?", (identifier, there["id"])
                )
        out.draft = await self.draft(identifier)
        return out

    async def apply(self, identifier: str, keep: list[int], new_file: bool = False) -> FileDraft:
        """Make the changes Jake left ticked. On a file that was changed since they were
        drafted, those that still fit."""
        row = await self.row(identifier)
        if row["status"] != "pending":
            raise AppError("already_done", "These changes were applied or discarded already.", 409)
        changes: list[Change] = json.loads(row["changes_json"])
        kept = {change["id"] for change in changes} & set(keep)
        if row["kind"] == "sheet":
            kept = cells.met(changes, kept)
        if row["kind"] in making.KINDS:
            return await self.settle(row, changes, kept, new_file)
        if build(row).went_on:
            raise AppError(
                "already_done", "These are part of the changes further below by now.", 409
            )
        async with self.files.alone(str(row["ref"])):
            page = await self.page(str(row["ref"]), row["kind"], bool(row["result_json"]))
            if page.version != row["version"]:
                changes, kept = await asyncio.to_thread(still_fitting, page, changes, kept)
            if not kept:
                raise AppError(
                    "file_changed",
                    "The file was changed since these were drafted, and they no longer fit. "
                    "Ask again for the file as it is now.",
                    409,
                )
            data = await asyncio.to_thread(changed, page, changes, kept)
            before, made = page.opened, None
            if page.csv:
                made, left = await self.kept_new(page.opened.name, data), version(data)
            else:
                await asyncio.to_thread(self.keep, identifier, before.data)
                # What it was stays to go back to, also once it's changed again after this.
                left = version((await self.files.save(before, data, over=True)).data)
        shown = [FileChange(**item) for item in json.loads(row["shown_json"])]
        for change in shown:
            change.applied = change.id in kept
        await self.store.execute(
            "UPDATE file_drafts SET status='applied',shown_json=?,applied_version=?,had_copy=?,"
            "made_ref=?,updated_at=? WHERE id=?",
            (packed(shown), left, int(before.edited), made, now(), identifier),
        )
        return await self.draft(identifier)

    async def kept_new(self, name: str, data: bytes) -> str:
        """A new file in Files, under a name that's free."""
        names = [str(doc["name"]) for doc in await self.files.docs()]
        return str((await self.files.keep(free(name, names), data))["ref"])

    # Pictures and PDFs (SPEC §F28) ----------------------------------------------------------

    async def along(self, ref: str) -> Along:
        """Another file whose pages are to be added."""
        opened = await self.files.open(ref)
        picture = opened.kind == "image"
        if not picture and opened.kind != "pdf":
            raise AppError("unsupported_type", f"{opened.name} isn't a PDF or a picture.", 422)
        book = None if picture else await asyncio.to_thread(pages.opened, opened.data)
        count = book.count if book else 1
        return Along(ref, opened.name, version(opened.data), count, opened.data, picture)

    async def brought(self, page: Page, changes: list[Change]) -> None:
        """The files that steps add pages of."""
        for change in changes:
            if page.book and change["action"] == "add" and change["ref"] not in page.book.along:
                along = await self.along(change["ref"])
                if max(change["from"]) > along.count:
                    raise AppError("file_changed", f"{along.name} has fewer pages now.", 409)
                page.book.along[along.ref] = along

    async def stepped(self, identifier: str) -> tuple[Page, list[Change]]:
        """What a draft is about, and its steps, as long as the file is the one it's of."""
        row = await self.row(identifier)
        told = json.loads(row["result_json"])
        page = await self.page(str(row["ref"]), row["kind"], told["fresh"])
        page.title = str(PurePath(told["name"]).stem) if told["fresh"] else ""
        changes: list[Change] = json.loads(row["changes_json"])
        return page, changes if page.version == row["version"] else []

    async def steps(
        self,
        page: Page,
        chat_id: str,
        message_id: str,
        asked: Sequence[PictureStep | PageStep],
        known: list[Change],
        draft: str = "",
    ) -> tuple[FileDraft | None, making.Tried]:
        """What an answer asks to do to a picture or a PDF, done on a copy, on top of the steps
        there are. `draft` is the one they're of: this answer's own, or an earlier one's that it
        goes on from. Gives the draft, and what couldn't be done."""
        there = await self.row(draft) if draft else None
        every: list[Change] = json.loads(there["changes_json"]) if there else []
        first = max((int(change["id"]) for change in every), default=0) + 1
        await self.brought(page, known)
        if page.book:
            page.book.along |= {one.ref: one for one in page.names.values()}
        tried = await asyncio.to_thread(making.draft, page, asked, known, first, self.tools)
        if tried.done is None:
            return None, tried
        same = there is not None and there["message_id"] == message_id
        identifier, stamp = draft if same else uid(), now()
        result = await asyncio.to_thread(self.held, identifier, page, tried.changes, tried.done)
        values = (
            page.version, json.dumps(tried.changes, ensure_ascii=False), packed(tried.shown),
            result.model_dump_json(), page.name, stamp,
        )  # fmt: skip
        if same:
            await self.store.execute(
                "UPDATE file_drafts SET version=?,changes_json=?,shown_json=?,result_json=?,"
                "filename=?,updated_at=? WHERE id=?",
                (*values, identifier),
            )
        else:
            about = (page.opened.ref, page.kind, chat_id, message_id, stamp)
            await self.store.execute(
                "INSERT INTO file_drafts(version,changes_json,shown_json,result_json,filename,"
                "updated_at,id,ref,kind,chat_id,message_id,created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (*values, identifier, *about),
            )
            if draft:
                await self.store.execute(
                    "UPDATE file_drafts SET next_id=? WHERE id=?", (identifier, draft)
                )
        return await self.draft(identifier), tried

    def held(
        self, identifier: str, page: Page, changes: list[Change], done: making.Done
    ) -> FileResult:
        """Keeps what came of some steps, to be looked at, and says how it's asked for."""
        key = self.key(page, changes)
        folder = self.files.results / identifier
        target = folder / key / safe_name(done.name)
        write(target, done.data)
        others = sorted(
            (one for one in folder.iterdir() if one.name != key),
            key=lambda one: one.stat().st_mtime,
        )
        for old in others[: max(0, len(others) - LOOKS)]:
            shutil.rmtree(old, ignore_errors=True)
        same = not page.fresh and suffix(done.name) == suffix(page.opened.name)
        about: dict[str, Any] = {"ref": f"made:{identifier}:{key}", "name": done.name}
        about["bytes"] = len(done.data)
        return FileResult(**about, same=same, fresh=page.fresh, **done.about)

    @staticmethod
    def key(page: Page, changes: list[Change]) -> str:
        said = json.dumps([page.version, changes], ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(said.encode()).hexdigest()[:16]

    async def result(self, identifier: str, keep: list[int]) -> FileResult:
        """What comes of the steps Jake leaves ticked. Nothing changes in the file."""
        row = await self.row(identifier)
        if row["kind"] not in making.KINDS:
            raise AppError("bad_input", "That's for pictures and PDFs.", 422)
        every: list[Change] = json.loads(row["changes_json"])
        changes = [one for one in every if one["id"] in set(keep)]
        whole = FileResult(**json.loads(row["result_json"]))
        if len(changes) == len(every):
            try:
                await self.files.open(whole.ref)
                return whole
            except AppError:
                pass  # It's made again.
        page = await self.page(str(row["ref"]), row["kind"], whole.fresh)
        done = await self.made(row, page, changes)
        return await asyncio.to_thread(self.held, identifier, page, changes, done)

    async def made(self, row: dict[str, Any], page: Page, changes: list[Change]) -> making.Done:
        if page.version != row["version"]:
            raise AppError(
                "file_changed",
                "The file was changed since this was drafted. Ask again for it as it is now.",
                409,
            )
        await self.brought(page, changes)
        page.title = str(PurePath(json.loads(row["result_json"])["name"]).stem)
        return await asyncio.to_thread(making.make, page, changes, self.tools)

    async def settle(
        self, row: dict[str, Any], changes: list[Change], kept: set[int], new_file: bool
    ) -> FileDraft:
        """Does the steps Jake left ticked: to the file, or in a new one in Files."""
        identifier, ref = str(row["id"]), str(row["ref"])
        async with self.files.alone(ref):
            fresh = json.loads(row["result_json"])["fresh"]
            page = await self.page(ref, row["kind"], fresh)
            done = await self.made(row, page, [one for one in changes if one["id"] in kept])
            before, made = page.opened, None
            if new_file:
                made, left = await self.kept_new(done.name, done.data), version(done.data)
            elif fresh or suffix(done.name) != suffix(before.name):
                raise AppError("bad_input", "This is a new file: save it to Files.", 422)
            else:
                await asyncio.to_thread(self.keep, identifier, before.data)
                left = version((await self.files.save(before, done.data, over=True)).data)
        shown = [FileChange(**item) for item in json.loads(row["shown_json"])]
        for change in shown:
            change.applied = change.id in kept
        await self.store.execute(
            "UPDATE file_drafts SET status='applied',shown_json=?,applied_version=?,had_copy=?,"
            "made_ref=?,updated_at=? WHERE id=?",
            (packed(shown), left, int(before.edited), made, now(), identifier),
        )
        return await self.draft(identifier)

    async def unmake(self, row: dict[str, Any]) -> FileDraft:
        """The new file goes again, if it's as it was made."""
        made = str(row["made_ref"])
        try:
            opened = await self.files.open(made)
        except AppError:
            opened = None  # He has deleted it himself.
        if opened and version(opened.data) != row["applied_version"]:
            raise AppError(
                "file_changed",
                f"{opened.name} was changed since. Delete it under Files if you don't want it.",
                409,
            )
        if opened:
            await self.files.delete(made.removeprefix("doc:"))
        shown = [FileChange(**item) for item in json.loads(row["shown_json"])]
        for change in shown:
            change.applied = None
        await self.store.execute(
            "UPDATE file_drafts SET status='pending',shown_json=?,applied_version=NULL,"
            "made_ref=NULL,updated_at=? WHERE id=?",
            (packed(shown), now(), str(row["id"])),
        )
        return await self.draft(str(row["id"]))

    async def preview(self, identifier: str, keep: list[int], brief: bool = False) -> FilePreview:
        """The file as these changes would leave it, with what's different marked. Nothing is
        kept of it. `brief` is for the card: of a spreadsheet only what its steps are about."""
        row = await self.row(identifier)
        page = await self.page(str(row["ref"]), row["kind"], bool(row["result_json"]))
        changes: list[Change] = json.loads(row["changes_json"])
        kept = {change["id"] for change in changes} & set(keep)
        if page.version != row["version"]:
            changes, kept = await asyncio.to_thread(still_fitting, page, changes, kept)
        if page.answer:
            after = changed(page, changes, kept).decode() if kept else page.text
            name, mime, data = await self.files.answer(page.answer, "docx", after)
            made = Opened(build(row).ref, name, mime, data, False, None)
            return await asyncio.to_thread(in_word, page, made, changes, kept)
        return await asyncio.to_thread(previewed, page, changes, kept, brief)

    async def undo(self, identifier: str) -> FileDraft:
        """The file as it was before they were applied; the changes wait again."""
        row = await self.row(identifier)
        if row["status"] == "applied" and row["made_ref"]:
            return await self.unmake(row)
        kept = self.folder / identifier
        if row["status"] != "applied" or not kept.is_file():
            raise AppError("not_found", "There's nothing to take back.", 404)
        async with self.files.alone(str(row["ref"])):
            opened = await self.files.open(str(row["ref"]))
            if version(opened.data) != row["applied_version"]:
                back = (
                    "How it was before is in its menu, under Earlier versions."
                    if opened.owned
                    else "Open it to change it back."
                )
                raise AppError(
                    "file_changed",
                    "The file was changed again after this, so it can't be taken back in one go. "
                    + back,
                    409,
                )
            if opened.owned or row["had_copy"]:
                was = await asyncio.to_thread(kept.read_bytes)
                await self.files.save(opened, was, over=True)
            else:
                await self.files.revert(opened.ref)
        now_there = await self.files.open(str(row["ref"]))
        shown = [FileChange(**item) for item in json.loads(row["shown_json"])]
        for change in shown:
            change.applied = None
        await self.store.execute(
            "UPDATE file_drafts SET status='pending',shown_json=?,applied_version=NULL,version=?,"
            "updated_at=? WHERE id=?",
            (packed(shown), version(now_there.data), now(), identifier),
        )
        await asyncio.to_thread(kept.unlink, True)
        return await self.draft(identifier)

    async def dismiss(self, identifier: str) -> FileDraft:
        await self.row(identifier)
        await self.store.execute(
            "UPDATE file_drafts SET status='dismissed',updated_at=? WHERE id=? AND "
            "status='pending'",
            (now(), identifier),
        )
        return await self.draft(identifier)

    async def restore(self, identifier: str) -> FileDraft:
        """Discarded changes wait again."""
        await self.row(identifier)
        await self.store.execute(
            "UPDATE file_drafts SET status='pending',updated_at=? WHERE id=? AND "
            "status='dismissed'",
            (now(), identifier),
        )
        return await self.draft(identifier)

    def keep(self, identifier: str, data: bytes) -> None:
        write(self.folder / identifier, data)

    async def sweep(self) -> None:
        """Files kept for taking a change back go when its answer is gone."""
        rows = await self.store.rows("SELECT id,status FROM file_drafts")
        known = {str(row["id"]) for row in rows}
        applied = {str(row["id"]) for row in rows if row["status"] == "applied"}

        def clean() -> None:
            for path in self.folder.glob("*"):
                if path.name not in applied:
                    path.unlink(missing_ok=True)
            for folder in self.files.results.glob("*"):
                if folder.name not in known:
                    shutil.rmtree(folder, ignore_errors=True)

        await asyncio.to_thread(clean)


def previewed(
    page: Page, changes: list[Change], kept: set[int], brief: bool = False
) -> FilePreview:
    came: list[Came] = []
    data = page.opened.data
    if kept and page.kind == "sheet":
        data, came = in_sheet(page, changes, kept)
    elif kept:
        data = changed(page, changes, kept)
    opened = replace(page.opened, data=data)
    drawn = model_of(opened)
    model = {**drawn, "version": version(opened.data), "file": opened.info()}
    if page.kind == "sheet":
        ops, after = cells.edits(changes, kept), cells.sheets(drawn)
        marks, places = preview.of_cells(ops, page.sheets, after)
        for one in came:
            if one.change and one.box:
                places.setdefault(one.change, f"{one.sheet}:{one.box[0]}:{one.box[1]}")
        for change in changes:  # One that's left out would be where it is with it.
            if change["id"] not in kept:
                with_it = cells.edits(changes, kept | {change["id"]})
                _, there = preview.of_cells(with_it, page.sheets, [])
                places |= {change["id"]: there[change["id"]]} if change["id"] in there else {}
        moves, numbers = cells.trail(ops), cells.numbered(ops, after)
        found = cells.effects(moves, page.sheets, after, numbers)
        views = board.views(data, came) if came else []
        if brief:
            model = board.brief(model, views)
        return FilePreview(model=model, cells=marks, places=places, effects=found, views=views)
    assert page.lines is not None
    mine, rest = apart(changes, kept)
    told = preview.of_lines(page.lines, listing(drawn), mine, rest)
    return FilePreview(model=model, marks=told.marks, gone=told.gone, places=told.places)


def apart(changes: list[Change], kept: set[int]) -> tuple[list[Change], list[Change]]:
    mine = [change for change in changes if change["id"] in kept]
    return mine, [change for change in changes if change["id"] not in kept]


def in_word(page: Page, made: Opened, changes: list[Change], kept: set[int]) -> FilePreview:
    """An answer's own text is changed; what Jake looks at is the Word file made from it."""
    assert page.lines is not None
    mine, rest = apart(changes, kept)
    drawn = model_of(made)
    plan = markdown.planned(page.lines, preview.planned(page.lines, mine))
    told = preview.of_plan(list(plan), listing(drawn), rest)
    model = {**drawn, "version": version(made.data), "file": made.info()}
    return FilePreview(model=model, marks=told.marks, gone=told.gone, places=told.places)


def still_fitting(
    page: Page, changes: list[Change], kept: set[int]
) -> tuple[list[Change], set[int]]:
    if page.kind == "sheet" and any(change["do"] == "step" for change in changes):
        return board.again(page.opened.data, changes, kept)
    if page.kind == "sheet":
        return changes, kept - cells.lost(page.sheets, changes)
    assert page.lines is not None
    found = [(change, text.moved(page.lines, change)) for change in changes]
    fits = {change["id"] for change, place in found if place is not None}
    return [place or change for change, place in found], kept & fits


async def told(store: Store, chat_id: str) -> dict[str, str]:
    """For each answer that drafted changes, what became of them, for the model's own record."""
    rows = await store.rows(
        "SELECT message_id,filename,status,shown_json,kind,made_ref,next_id FROM file_drafts "
        "WHERE chat_id=? ORDER BY created_at",
        (chat_id,),
    )
    out: dict[str, str] = {}
    for row in rows:
        shown = json.loads(row["shown_json"])
        made = sum(bool(one.get("applied")) for one in shown)
        if steps := making.record(dict(row), shown):
            out[str(row["message_id"])] = out.get(str(row["message_id"]), "") + steps
            continue
        words = {
            "pending": "the user hasn't applied them yet, so the file is as it was",
            "dismissed": "the user discarded them, so the file is as it was",
        }.get(
            str(row["status"]),
            f"the user applied {made if made < len(shown) else 'all'} of the {len(shown)}, and the "
            "file in this chat is as it is now",
        )
        key = str(row["message_id"])
        out[key] = out.get(key, "") + (
            f'\n\n[The changes drafted here for "{row["filename"]}": {words}.]'
        )
    return out
