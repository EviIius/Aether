"""What models read of a file is the file as it is now. When one is changed (by hand in the
reader, or by applying drafted changes) or goes back to its original, the text that its chats,
its projects and the Library know is read again.

An attachment's own text stays as it was; the new one stands beside it as `<id>.now.txt`. A
file picked from Files or the Library is that file (`attachments.origin`), so its text in the
chats it was picked in follows too."""

from __future__ import annotations

import asyncio
import logging
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from ..db.core import Store
from ..errors import AppError

if TYPE_CHECKING:
    from ..documents.service import Extractor
    from ..library.ingest import Library
    from .service import Opened

log = logging.getLogger(__name__)
READ_AGAIN = ("word", "sheet", "slides", "text")


def beside(path: Path) -> Path:
    """Where the changed text of an attachment stands."""
    return path.with_name(path.name.split(".", 1)[0] + ".now.txt")


def current(path: Path) -> Path:
    """The text file to read for an attachment."""
    changed = beside(path)
    return changed if changed.is_file() else path


class Current:
    def __init__(
        self, store: Store, data_dir: Path, documents: Extractor, library: Library
    ) -> None:
        self.store, self.data_dir = store, data_dir.expanduser()
        self.documents, self.library = documents, library

    async def __call__(self, opened: Opened) -> None:
        if opened.kind not in READ_AGAIN:
            return
        source, _, ident = opened.ref.partition(":")
        rows = await self.store.rows(
            "SELECT id,path FROM attachments WHERE origin=? OR id=?",
            (opened.ref, ident if source == "attachment" else ""),
        )
        if rows:
            # As it was sent, an attachment's own text says it already.
            own = [r for r in rows if r["id"] == ident] if not opened.edited else []
            others = [row for row in rows if row not in own]
            text = await self.text(opened) if others else ""
            for row in own:
                beside(self.data_dir / str(row["path"])).unlink(missing_ok=True)
            for row in others:
                await asyncio.to_thread(put, beside(self.data_dir / str(row["path"])), text)
        if source == "library":
            await self.reread(ident, opened)

    async def text(self, opened: Opened) -> str:
        from .service import decoded, suffix

        if opened.kind == "text" or suffix(opened.name) in (".csv", ".tsv"):
            return decoded(opened.data)
        with tempfile.TemporaryDirectory(prefix="aether-text-") as folder:
            path = Path(folder) / f"file{suffix(opened.name)}"
            await asyncio.to_thread(path.write_bytes, opened.data)
            try:
                return (await self.documents.extract(path, suffix(opened.name))).text
            except AppError as exc:
                log.info("A changed file has no text to read (%s)", exc.code)
                return ""

    async def reread(self, document: str, opened: Opened) -> None:
        """A Library file's words for search, projects and answers, from what it says now."""
        from ..library.extract import extract
        from .service import suffix

        with tempfile.TemporaryDirectory(prefix="aether-text-") as folder:
            path = Path(folder) / f"file{suffix(opened.name)}"
            await asyncio.to_thread(path.write_bytes, opened.data)
            try:
                found = await extract(path)
            except AppError as exc:
                log.info("A changed Library file has no text to read (%s)", exc.code)
                return
        await self.library.reworded(document, found.text, found.pages)


def put(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o600)
