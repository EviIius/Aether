"""Drafted changes to files: made by a tool while an answer is written, kept with the answer,
applied by Jake (all of them or the ones he leaves ticked), and taken back again.

What a file is and where its changes go is the reader's business (files/service.py): one of
Aether's own files changes in place, of any other an edited copy is kept."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from ..db import messages
from ..db.connections import now, uid
from ..db.core import Store
from ..errors import AppError
from ..files.earlier import version
from ..files.service import (
    TEXT_OF_ANSWER,
    Files,
    Opened,
    model_of,
    suffix,
    write,
)
from ..files.sheet import Delimited, Workbook
from ..files.slides import Deck
from ..files.word import Word
from ..office import docx, naming
from ..schemas import FileCell, FileChange, FileDraft, FilePreview
from . import cells, markdown, preview, text
from .cells import CellChange, Sheet
from .lines import Listing, listing
from .text import Change, LineChange, Refused

KINDS = ("word", "sheet", "slides", "text")


@dataclass
class Page:
    """A file opened for changing: what its changes are drafted on."""

    opened: Opened
    lines: Listing | None = None  # A document, a deck or a text file.
    sheets: list[Sheet] = field(default_factory=list)  # A spreadsheet.
    text: str = ""
    notes: bool = False  # An answer that's notes: its sections are numbered.

    @property
    def kind(self) -> str:
        return self.opened.kind

    @property
    def version(self) -> str:
        return version(self.opened.data)

    @property
    def answer(self) -> str:
        """The id of the answer whose own text this is, if it is one's."""
        match = TEXT_OF_ANSWER.match(self.opened.ref)
        return match[1] if match else ""


def page_of(opened: Opened) -> Page:
    if opened.kind not in KINDS:
        raise AppError("not_editable", "Only Word, Excel, PowerPoint and text files.", 422)
    model = model_of(opened)
    if opened.kind == "sheet":
        return Page(opened, sheets=cells.sheets(model))
    return Page(opened, listing(model), text=str(model.get("text") or ""))


def changed(page: Page, changes: list[Change], keep: set[int]) -> bytes:
    """The file with the kept changes made."""
    data, ending = page.opened.data, suffix(page.opened.name)
    kept = [change for change in changes if change["id"] in keep]
    if page.kind == "sheet":
        edits = cells.edits(changes, keep)
        if ending in (".csv", ".tsv"):
            return Delimited(data, ending).apply(edits)
        return Workbook(data).apply(edits)
    assert page.lines is not None
    if page.kind == "text":
        fresh = text.written(page.text, page.lines, kept)
        return (markdown.finished(fresh, page.notes) if page.answer else fresh).encode("utf-8")
    ops = text.operations(page.lines, kept)
    return Word(data).apply(ops) if page.kind == "word" else Deck(data).apply(ops)


@dataclass
class Drafted:
    changes: list[Change]
    shown: list[FileChange]
    effects: list[FileCell]
    problems: list[str]


def drafted(
    page: Page,
    asked: list[LineChange] | list[CellChange],
    known: list[Change],
    sheet: str = "",
) -> Drafted:
    """What's asked for, added to the changes there are, tried on the file, and as Jake sees
    it. A change the file won't take is left out and said."""
    changes = [dict(change) for change in known]
    before = len(changes)
    if page.answer and page.lines:  # Its empty lines follow by themselves (markdown.finished).
        empty = {line.n for line in page.lines.lines if not line.text.strip()}
        asked = [
            one
            for one in asked
            if not (isinstance(one, LineChange) and one.action == "delete" and one.line in empty)
        ]  # type: ignore[assignment]
    try:
        if page.kind == "sheet":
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
        return Drafted([], [], [], problems)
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
        moves = cells.trail(cells.edits(changes, {change["id"] for change in changes}))
        found = cells.effects(moves, page.sheets, done)
        for one in shown:
            wrong = [c for c in one.cells if c.formula and c.after.startswith("#")]
            problems += [f"{c.cell} {c.formula} gives {c.after}" for c in wrong]
    for change, one in zip(changes, shown, strict=True):
        one.id = change["id"]
    return Drafted(changes, shown, found, problems)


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
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def packed(items: list[Any]) -> str:
    return json.dumps([item.model_dump() for item in items], ensure_ascii=False)


class Edits:
    """The drafts of every answer, and what applying them does."""

    def __init__(self, store: Store, files: Files) -> None:
        self.store, self.files = store, files
        self.folder = files.folder / "undo"

    async def page(self, ref: str) -> Page:
        page = await asyncio.to_thread(page_of, await self.files.open(ref))
        if page.answer:
            page.notes = naming.is_notes(await messages.message(self.store, page.answer))
        return page

    async def row(self, identifier: str) -> dict[str, Any]:
        row = await self.store.one("SELECT * FROM file_drafts WHERE id=?", (identifier,))
        if not row:
            raise AppError("not_found", "Those changes no longer exist.", 404)
        return dict(row)

    async def draft(self, identifier: str) -> FileDraft:
        return build(await self.row(identifier))

    async def of(self, message_id: str) -> list[FileDraft]:
        rows = await self.store.rows(
            "SELECT * FROM file_drafts WHERE message_id=? ORDER BY created_at,id", (message_id,)
        )
        return [build(dict(row)) for row in rows]

    async def add(
        self,
        page: Page,
        chat_id: str,
        message_id: str,
        asked: list[LineChange] | list[CellChange],
        sheet: str = "",
    ) -> tuple[FileDraft | None, list[str], list[int]]:
        """What an answer asks to change, added to what it drafted for this file already. Gives
        the draft, what couldn't be done, and the numbers of the new changes."""
        ref = page.opened.ref
        there = await self.store.one(
            "SELECT * FROM file_drafts WHERE message_id=? AND ref=? AND status='pending'",
            (message_id, ref),
        )
        known: list[Change] = []
        if there and there["version"] == page.version:
            known = json.loads(there["changes_json"])
        had = {change["id"] for change in known}
        found = await asyncio.to_thread(drafted, page, asked, known, sheet)
        fresh = [change["id"] for change in found.changes if change["id"] not in had]
        if not fresh and not (known and found.changes != known):
            return (build(dict(there)) if there else None), found.problems, []
        if page.answer:
            docx.prepare(page.text)  # Seeing the changes in the file comes next.
        stamp = now()
        values = (
            page.version, json.dumps(found.changes, ensure_ascii=False), packed(found.shown),
            packed(found.effects), stamp,
        )  # fmt: skip
        if there:
            identifier = str(there["id"])
            await self.store.execute(
                "UPDATE file_drafts SET version=?,changes_json=?,shown_json=?,effects_json=?,"
                "updated_at=? WHERE id=?",
                (*values, identifier),
            )
        else:
            identifier = uid()
            await self.store.execute(
                "INSERT INTO file_drafts(version,changes_json,shown_json,effects_json,updated_at,"
                "id,ref,filename,kind,chat_id,message_id,created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    *values,
                    identifier,
                    ref,
                    page.opened.called,
                    page.kind,
                    chat_id,
                    message_id,
                    stamp,
                ),
            )
        return await self.draft(identifier), found.problems, fresh

    async def apply(self, identifier: str, keep: list[int]) -> FileDraft:
        """Make the changes Jake left ticked. On a file that was changed since they were
        drafted, those that still fit."""
        row = await self.row(identifier)
        if row["status"] != "pending":
            raise AppError("already_done", "These changes were applied or discarded already.", 409)
        changes: list[Change] = json.loads(row["changes_json"])
        kept = {change["id"] for change in changes} & set(keep)
        async with self.files.alone(str(row["ref"])):
            page = await self.page(str(row["ref"]))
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
            before = page.opened
            await asyncio.to_thread(self.keep, identifier, before.data)
            # What it was stays to go back to, also once it's changed again after this.
            saved = await self.files.save(before, data, over=True)
        shown = [FileChange(**item) for item in json.loads(row["shown_json"])]
        for change in shown:
            change.applied = change.id in kept
        await self.store.execute(
            "UPDATE file_drafts SET status='applied',shown_json=?,applied_version=?,had_copy=?,"
            "updated_at=? WHERE id=?",
            (packed(shown), version(saved.data), int(before.edited), now(), identifier),
        )
        return await self.draft(identifier)

    async def preview(self, identifier: str, keep: list[int]) -> FilePreview:
        """The file as these changes would leave it, with what's different marked. Nothing is
        kept of it."""
        row = await self.row(identifier)
        page = await self.page(str(row["ref"]))
        changes: list[Change] = json.loads(row["changes_json"])
        kept = {change["id"] for change in changes} & set(keep)
        if page.version != row["version"]:
            changes, kept = await asyncio.to_thread(still_fitting, page, changes, kept)
        if page.answer:
            after = changed(page, changes, kept).decode() if kept else page.text
            name, mime, data = await self.files.answer(page.answer, "docx", after)
            made = Opened(build(row).ref, name, mime, data, False, None)
            return await asyncio.to_thread(in_word, page, made, changes, kept)
        return await asyncio.to_thread(previewed, page, changes, kept)

    async def undo(self, identifier: str) -> FileDraft:
        """The file as it was before they were applied; the changes wait again."""
        row = await self.row(identifier)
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
        rows = await self.store.rows("SELECT id FROM file_drafts WHERE status='applied'")
        known = {str(row["id"]) for row in rows}

        def clean(folder: Path) -> None:
            for path in folder.glob("*") if folder.is_dir() else []:
                if path.name not in known:
                    path.unlink(missing_ok=True)

        await asyncio.to_thread(clean, self.folder)


def previewed(page: Page, changes: list[Change], kept: set[int]) -> FilePreview:
    opened = replace(page.opened, data=changed(page, changes, kept) if kept else page.opened.data)
    drawn = model_of(opened)
    model = {**drawn, "version": version(opened.data), "file": opened.info()}
    if page.kind == "sheet":
        ops, after = cells.edits(changes, kept), cells.sheets(drawn)
        marks, places = preview.of_cells(ops, page.sheets, after)
        for change in changes:  # One that's left out would be where it is with it.
            if change["id"] not in kept:
                with_it = cells.edits(changes, kept | {change["id"]})
                _, there = preview.of_cells(with_it, page.sheets, [])
                places |= {change["id"]: there[change["id"]]} if change["id"] in there else {}
        found = cells.effects(cells.trail(ops), page.sheets, after)
        return FilePreview(model=model, cells=marks, places=places, effects=found)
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
    if page.kind == "sheet":
        return changes, kept - cells.lost(page.sheets, changes)
    assert page.lines is not None
    found = [(change, text.moved(page.lines, change)) for change in changes]
    fits = {change["id"] for change, place in found if place is not None}
    return [place or change for change, place in found], kept & fits


async def told(store: Store, chat_id: str) -> dict[str, str]:
    """For each answer that drafted changes, what became of them, for the model's own record."""
    rows = await store.rows(
        "SELECT message_id,filename,status,shown_json FROM file_drafts WHERE chat_id=? "
        "ORDER BY created_at",
        (chat_id,),
    )
    out: dict[str, str] = {}
    for row in rows:
        shown = json.loads(row["shown_json"])
        made = sum(bool(one.get("applied")) for one in shown)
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
