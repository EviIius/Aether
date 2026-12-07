"""Meeting notes (P3): when a recording's transcript is ready, Aether writes detailed notes in a
chat of their own, files it under "Meeting notes", and tells the phone.

Jake approved this as a read-only consumer of transcription: nothing here changes a recording,
its transcript or the transcription flow. The notes chat carries the recording by reference
(`messages.transcript_of`), so it reads the transcript the way a chat with the recording
attached does: on this Mac only, with web search blocked, and always the best version.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

from fastapi import FastAPI, Request

from .db import chats, folders, presets, settings
from .db.connections import now
from .db.core import Store
from .errors import AppError
from .library.privacy import local
from .mcp import catalog
from .schemas import ChatCreate, FolderCreate, MeetingNote, RunResponse, Send

if TYPE_CHECKING:
    from .runs.manager import Run

log = logging.getLogger(__name__)
FOLDER = "Meeting notes"
SETTLE = timedelta(seconds=15)  # A transcript this fresh may be about to get cleaned up.
EVERY = 15.0  # Seconds between looks for new transcripts.
BEFORE = "Transcribed before meeting notes were turned on."

REQUEST = (
    "Write detailed notes from the recording “{title}” ({when}). Work only from its transcript.\n\n"
    "Start with a # heading: the recording's title and date. Then:\n"
    "- Summary: three to five sentences on what this was and what came out of it.\n"
    "- Notes by topic, in the order they came up. Keep the specifics: names, numbers, dates, "
    "systems and examples.\n"
    "- Decisions.\n"
    "- Action items: who, what, and by when if a date was said.\n"
    "- Open questions and anything left unresolved.\n\n"
    "If part of the transcript is garbled or unclear, say so instead of guessing. Don't add "
    "anything that wasn't said."
)

WAITING = """
SELECT t.attachment_id FROM transcripts t
JOIN attachments a ON a.id = t.attachment_id
LEFT JOIN meeting_notes n ON n.attachment_id = t.attachment_id
WHERE t.status = 'ready' AND n.attachment_id IS NULL
  AND (t.cleanup_status IS NULL OR t.cleanup_status != 'running')
  AND t.updated_at <= ?
ORDER BY t.updated_at LIMIT 1
"""


def request_text(recording: catalog.Recording) -> str:
    return REQUEST.format(title=recording.title, when=catalog.day(recording.moment))


NOTES_SQL = (
    "SELECT n.*, a.filename FROM meeting_notes n JOIN attachments a ON a.id = n.attachment_id "
)


async def note(store: Store, attachment_id: str) -> MeetingNote:
    row = await store.one(NOTES_SQL + "WHERE n.attachment_id=?", (attachment_id,))
    if not row:
        raise AppError("not_found", "No notes for that recording.", 404)
    return MeetingNote(**row)


async def recent(store: Store, limit: int = 20) -> list[MeetingNote]:
    rows = await store.rows(
        NOTES_SQL + "WHERE n.status!='skipped' ORDER BY n.created_at DESC LIMIT ?", (limit,)
    )
    return [MeetingNote(**row) for row in rows]


class MeetingNotes:
    def __init__(self, app: FastAPI) -> None:
        self.app = app
        self.task: asyncio.Task[None] | None = None
        self.watchers: set[asyncio.Task[None]] = set()
        self.wake = asyncio.Event()

    @property
    def store(self) -> Store:
        return cast(Store, self.app.state.store)

    async def start(self) -> None:
        await self.store.execute(
            "UPDATE meeting_notes SET status='failed',detail=?,updated_at=? WHERE status='running'",
            ("Interrupted because Aether restarted.", now()),
        )
        self.task = asyncio.create_task(self.loop(), name="meeting-notes")

    async def close(self) -> None:
        tasks = [t for t in (self.task, *self.watchers) if t]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def loop(self) -> None:
        while True:
            try:
                if (await settings.get(self.store))["notes.auto"]:
                    while await self.tick():
                        pass
            except Exception:  # noqa: BLE001 - one bad recording must not stop the rest
                log.exception("meeting notes tick failed")
            self.wake.clear()
            try:
                await asyncio.wait_for(self.wake.wait(), timeout=EVERY)
            except TimeoutError:
                pass

    async def baseline(self) -> None:
        """Turning notes on covers recordings transcribed from now on, not the archive."""
        date = now()
        await self.store.execute(
            "INSERT OR IGNORE INTO meeting_notes(attachment_id,status,detail,created_at,"
            "updated_at) SELECT attachment_id,'skipped',?,?,? FROM transcripts "
            "WHERE status='ready'",
            (BEFORE, date, date),
        )
        self.wake.set()

    async def tick(self) -> bool:
        """Write notes for the oldest waiting transcript; False when none is waiting."""
        cutoff = (datetime.now(UTC) - SETTLE).isoformat()
        row = await self.store.one(WAITING, (cutoff,))
        if not row:
            return False
        await self.make(str(row["attachment_id"]))
        return True

    async def make(self, attachment_id: str) -> MeetingNote:
        date = now()
        await self.store.execute(
            "INSERT INTO meeting_notes(attachment_id,status,created_at,updated_at) "
            "VALUES (?,'running',?,?)",
            (attachment_id, date, date),
        )
        try:
            recording = await catalog.find(self.store, attachment_id)
            if not recording.words:
                raise AppError("validation_error", "No speech was transcribed.", 422)
            response, run = await self.send(recording)
        except (AppError, catalog.Refusal) as exc:
            detail = exc.message if isinstance(exc, AppError) else str(exc)
            await self.finish(attachment_id, "failed", detail)
            return await note(self.store, attachment_id)
        await self.store.execute(
            "UPDATE meeting_notes SET chat_id=?,message_id=?,updated_at=? WHERE attachment_id=?",
            (
                response.assistant_message.chat_id,
                response.assistant_message.id,
                now(),
                attachment_id,
            ),
        )
        watcher = asyncio.create_task(self.watch(run, attachment_id))
        self.watchers.add(watcher)
        watcher.add_done_callback(self.watchers.discard)
        return await note(self.store, attachment_id)

    async def model(self, values: dict[str, Any]) -> tuple[str, str]:
        registry = self.app.state.registry
        if values["default_connection_id"] and values["default_model_id"]:
            return str(values["default_connection_id"]), str(values["default_model_id"])
        first = next(iter(await registry.models()), None)
        if first is None:
            raise AppError("model_not_found", "There's no model to write notes with.", 422)
        return first.connection_id, first.model_id

    async def send(self, recording: catalog.Recording) -> tuple[RunResponse, Run]:
        from .api.chats import start_message

        values = await settings.get(self.store)
        connection_id, model_id = await self.model(values)
        if not await local(self.store, connection_id):
            raise AppError(
                "recording_requires_local", "Notes need a model that runs on this Mac.", 422
            )
        preset_id = values["default_preset_id"]
        preset = await presets.get(self.store, preset_id) if preset_id else None
        chat = await chats.create(
            self.store,
            ChatCreate(connection_id=connection_id, model_id=model_id, web_enabled=False),
            preset,
        )
        folder = await self.folder()
        await self.store.execute(
            "UPDATE chats SET title=?,title_source='user',folder_id=? WHERE id=?",
            (f"Notes · {recording.title}"[:200], folder, chat.id),
        )
        request = cast(Request, SimpleNamespace(app=self.app))
        async with self.app.state.runs.chat_lock(chat.id):
            response: RunResponse = await start_message(
                chat.id,
                Send(content=request_text(recording), transcript_of=recording.id, web=False),
                request,
            )
        run: Run = self.app.state.runs.runs[response.run_id]
        run.notes = recording.id
        return response, run

    async def folder(self) -> str:
        row = await self.store.one(
            "SELECT id FROM folders WHERE name=? ORDER BY created_at LIMIT 1", (FOLDER,)
        )
        if row:
            return str(row["id"])
        return (await folders.create(self.store, FolderCreate(name=FOLDER))).id

    async def watch(self, run: Run, attachment_id: str) -> None:
        """Record how the notes run ended. Waiting never cancels the run itself."""
        if run.task:
            await asyncio.wait({run.task})
        ok = run.message.status == "complete"
        detail = None if ok else (run.message.error.message if run.message.error else "Stopped.")
        await self.finish(attachment_id, "ready" if ok else "failed", detail)

    async def finish(self, attachment_id: str, status: str, detail: str | None) -> None:
        await self.store.execute(
            "UPDATE meeting_notes SET status=?,detail=?,updated_at=? WHERE attachment_id=?",
            (status, detail, now(), attachment_id),
        )
