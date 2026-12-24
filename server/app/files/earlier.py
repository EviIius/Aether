"""What the files in Files were before, to go back to.

The reader saves what's typed by itself (web: components/reader/keeper.ts), so nobody decides
any more when a file is changed for good. What was opened is kept when its first change comes,
and after that the file as it was every ten minutes of work. A reader goes on building on what it
opened: all changes since then are made to that each time, so that taking all of them back gives
the very file that was there."""

from __future__ import annotations

import asyncio
import hashlib
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..db.connections import now
from ..db.core import Store

if TYPE_CHECKING:
    from .service import Opened

APART = timedelta(minutes=10)
# So many of a file are kept, and so much; what's newest, or a reader may still build on, always.
MOST = 50
MOST_BYTES = 300 * 1024**2
NEWEST = 5
IN_USE = timedelta(days=3)


def version(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def age(moment: str) -> timedelta:
    return datetime.fromisoformat(now()) - datetime.fromisoformat(moment)


class Earlier:
    def __init__(self, store: Store, data_dir: Path) -> None:
        self.store, self.data_dir = store, data_dir

    async def rows(self, ident: str) -> list[dict[str, Any]]:
        """From the newest."""
        rows = await self.store.rows(
            "SELECT * FROM doc_versions WHERE doc_id=? ORDER BY saved_at DESC, kept_at DESC",
            (ident,),
        )
        return [dict(row) for row in rows]

    async def of(self, opened: Opened) -> list[dict[str, Any]]:
        """What there is to go back to from the file as it is now."""
        own = version(opened.data)
        return [
            {"version": row["version"], "saved_at": row["saved_at"], "bytes": row["bytes"]}
            for row in await self.rows(opened.ref[4:])
            if row["version"] != own
        ]

    async def find(self, ident: str, wanted: str) -> bytes | None:
        row = await self.store.one(
            "SELECT path FROM doc_versions WHERE doc_id=? AND version=?", (ident, wanted)
        )
        path = self.data_dir / str(row["path"]) if row else None
        if not path or not path.is_file():
            return None
        await self.store.execute(
            "UPDATE doc_versions SET used_at=? WHERE doc_id=? AND version=?",
            (now(), ident, wanted),
        )
        return await asyncio.to_thread(path.read_bytes)

    async def keep(self, opened: Opened, always: bool) -> None:
        """Keeps the file as it is, which is about to change: always what a reader has opened,
        else if nothing has been kept for a while."""
        from .service import suffix, write

        ident = opened.ref[4:]
        rows = await self.rows(ident)
        own = version(opened.data)
        if any(row["version"] == own for row in rows):
            return
        if not always and any(age(row["kept_at"]) < APART for row in rows):
            return
        relative = f"files/earlier/{ident}/{own}{suffix(opened.name)}"
        await asyncio.to_thread(write, self.data_dir / relative, opened.data)
        moment = now()
        await self.store.execute(
            "INSERT INTO doc_versions(doc_id, version, path, bytes, saved_at, kept_at, used_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (ident, own, relative, len(opened.data), opened.updated_at, moment, moment),
        )
        await self.prune(ident)

    async def prune(self, ident: str) -> None:
        size = 0
        for place, row in enumerate(await self.rows(ident)):
            size += row["bytes"]
            if place < NEWEST or age(row["used_at"]) < IN_USE:
                continue
            if place >= MOST or size > MOST_BYTES:
                await self.drop(row)

    async def drop(self, row: dict[str, Any]) -> None:
        await self.store.execute(
            "DELETE FROM doc_versions WHERE doc_id=? AND version=?",
            (row["doc_id"], row["version"]),
        )
        (self.data_dir / str(row["path"])).unlink(missing_ok=True)

    async def forget(self, ident: str) -> None:
        """The file is deleted, and all it was."""
        for row in await self.rows(ident):
            await self.drop(row)
        folder = self.data_dir / "files" / "earlier" / ident
        if folder.is_dir():
            folder.rmdir()
