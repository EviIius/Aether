"""Routines: a chat thread with a schedule.

Each run sends the routine's prompt as a new turn in its thread, through the same path
as a message typed in the app, so it gets the chat's model, tools and settings. Runs go
one at a time per chat; a run that's more than 15 minutes late (Aether was off) is
skipped, never replayed in a burst.
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request

from .db import chats
from .db.connections import now, uid
from .db.core import Store
from .errors import AppError
from .schemas import Routine, RoutineInput, RoutinePatch, RoutineSchedule, RunResponse, Send

if TYPE_CHECKING:
    from .runs.manager import Run

log = logging.getLogger(__name__)
MISSED = timedelta(minutes=15)  # Later than this, a scheduled run is skipped.
RUNS_SHOWN = 30
IDLE = 60.0  # Check for changes at least this often, in seconds.


def next_run(schedule: RoutineSchedule, after: datetime) -> datetime:
    """The first scheduled moment strictly after `after`, in UTC (DST-aware)."""
    zone = ZoneInfo(schedule.tz)
    hour, minute = (int(part) for part in schedule.time.split(":"))
    start = after.astimezone(zone).date()
    for offset in range(8):
        day = start + timedelta(days=offset)
        if day.weekday() in schedule.days:
            at = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)
            if at.astimezone(UTC) > after:
                return at.astimezone(UTC)
    raise ValueError("No run time in the next week")  # Unreachable: days is never empty.


def stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat()


class Routines:
    def __init__(self, app: FastAPI, clock: Callable[[], datetime] | None = None) -> None:
        self.app = app
        self.clock = clock or (lambda: datetime.now(UTC))
        self.wake = asyncio.Event()
        self.task: asyncio.Task[None] | None = None
        self.watchers: set[asyncio.Task[None]] = set()

    @property
    def store(self) -> Store:
        store: Store = self.app.state.store
        return store

    # Reading ---------------------------------------------------------------------------

    async def build(self, row: dict[str, Any]) -> Routine:
        title = await self.store.one("SELECT title FROM chats WHERE id=?", (row["chat_id"],))
        runs = await self.store.rows(
            "SELECT user_message_id FROM routine_runs WHERE routine_id=? AND user_message_id "
            "IS NOT NULL ORDER BY started_at DESC LIMIT ?",
            (row["id"], RUNS_SHOWN),
        )
        return Routine(
            id=str(row["id"]),
            chat_id=str(row["chat_id"]),
            chat_title=str(title["title"]) if title else "",
            prompt=str(row["prompt"]),
            schedule=RoutineSchedule.model_validate_json(str(row["schedule_json"])),
            enabled=bool(row["enabled"]),
            web=bool(row["web"]),
            library=bool(row["library"]),
            collection_id=row["collection_id"],
            next_run_at=row["next_run_at"],
            last_run_at=row["last_run_at"],
            last_status=row["last_status"],
            created_at=str(row["created_at"]),
            run_message_ids=[str(r["user_message_id"]) for r in runs],
        )

    async def row(self, identifier: str) -> dict[str, Any]:
        row = await self.store.one("SELECT * FROM routines WHERE id=?", (identifier,))
        if not row:
            raise AppError("not_found", "Routine not found.", 404)
        return row

    async def routine(self, identifier: str) -> Routine:
        return await self.build(await self.row(identifier))

    async def all(self) -> list[Routine]:
        rows = await self.store.rows("SELECT * FROM routines ORDER BY created_at")
        return [await self.build(r) for r in rows]

    # Writing ---------------------------------------------------------------------------

    def upcoming(self, schedule: RoutineSchedule, enabled: bool) -> str | None:
        return stamp(next_run(schedule, self.clock())) if enabled else None

    async def collection(self, identifier: str | None) -> None:
        if identifier and not await self.store.one(
            "SELECT id FROM library_collections WHERE id=?", (identifier,)
        ):
            raise AppError("not_found", "Collection not found.", 404)

    async def save(self, chat_id: str, body: RoutineInput) -> Routine:
        """Make this chat a routine, or replace its routine."""
        await chats.chat(self.store, chat_id)  # 404 for a chat that doesn't exist.
        await self.collection(body.collection_id)
        date = now()
        await self.store.execute(
            "INSERT INTO routines (id,chat_id,prompt,schedule_json,enabled,next_run_at,"
            "created_at,updated_at,web,library,collection_id) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(chat_id) DO "
            "UPDATE SET prompt=excluded.prompt,schedule_json=excluded.schedule_json,"
            "enabled=excluded.enabled,next_run_at=excluded.next_run_at,"
            "updated_at=excluded.updated_at,web=excluded.web,library=excluded.library,"
            "collection_id=excluded.collection_id",
            (
                uid(),
                chat_id,
                body.prompt,
                body.schedule.model_dump_json(),
                int(body.enabled),
                self.upcoming(body.schedule, body.enabled),
                date,
                date,
                int(body.web),
                int(body.library),
                body.collection_id if body.library else None,
            ),
        )
        self.wake.set()
        row = await self.store.one("SELECT * FROM routines WHERE chat_id=?", (chat_id,))
        assert row is not None
        return await self.build(row)

    async def patch(self, identifier: str, body: RoutinePatch) -> Routine:
        row = await self.row(identifier)
        schedule = body.schedule or RoutineSchedule.model_validate_json(str(row["schedule_json"]))
        enabled = bool(row["enabled"]) if body.enabled is None else body.enabled
        web = bool(row["web"]) if body.web is None else body.web
        library = bool(row["library"]) if body.library is None else body.library
        collection = (
            body.collection_id if "collection_id" in body.model_fields_set else row["collection_id"]
        )
        await self.collection(collection)
        await self.store.execute(
            "UPDATE routines SET prompt=?,schedule_json=?,enabled=?,next_run_at=?,updated_at=?,"
            "web=?,library=?,collection_id=? WHERE id=?",
            (
                body.prompt or row["prompt"],
                schedule.model_dump_json(),
                int(enabled),
                self.upcoming(schedule, enabled),
                now(),
                int(web),
                int(library),
                collection if library else None,
                identifier,
            ),
        )
        self.wake.set()
        return await self.routine(identifier)

    async def delete(self, identifier: str) -> None:
        await self.row(identifier)
        await self.store.execute("DELETE FROM routines WHERE id=?", (identifier,))
        self.wake.set()

    # Running ---------------------------------------------------------------------------

    async def start(self) -> None:
        await self.store.execute(
            "UPDATE routine_runs SET status='error',detail=? WHERE status='running'",
            ("Interrupted because the server restarted.",),
        )
        self.task = asyncio.create_task(self.loop(), name="routines")

    async def close(self) -> None:
        tasks = [t for t in (self.task, *self.watchers) if t]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def loop(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 - one bad routine must not stop the others
                log.exception("routine scheduler tick failed")
            self.wake.clear()
            try:
                await asyncio.wait_for(self.wake.wait(), timeout=await self.delay())
            except TimeoutError:
                pass

    async def delay(self) -> float:
        rows = await self.store.rows(
            "SELECT next_run_at FROM routines WHERE enabled=1 AND next_run_at IS NOT NULL"
        )
        if not rows:
            return IDLE
        soonest = min(datetime.fromisoformat(str(r["next_run_at"])) for r in rows)
        return max(0.5, min(IDLE, (soonest - self.clock()).total_seconds()))

    async def tick(self) -> None:
        moment = self.clock()
        rows = await self.store.rows(
            "SELECT * FROM routines WHERE enabled=1 AND next_run_at IS NOT NULL"
        )
        for row in rows:
            scheduled = datetime.fromisoformat(str(row["next_run_at"]))
            if scheduled <= moment:
                await self.fire(row, scheduled)

    async def fire(self, row: dict[str, Any], scheduled: datetime | None) -> RunResponse | None:
        """Run a routine now. `scheduled` is when it was due, or None for Run now."""
        moment = self.clock()
        if scheduled is not None:
            # Move on to the next run first, so a failure here can't make it fire again.
            schedule = RoutineSchedule.model_validate_json(str(row["schedule_json"]))
            await self.store.execute(
                "UPDATE routines SET next_run_at=? WHERE id=?",
                (stamp(next_run(schedule, moment)), row["id"]),
            )
            if moment - scheduled > MISSED:
                await self.record(row, scheduled, "skipped", "Aether wasn't running then.")
                return None
        try:
            response = await self.send(row)
        except AppError as exc:
            busy = exc.code == "run_active"
            detail = "The chat was still answering." if busy else exc.message
            await self.record(row, scheduled, "skipped" if busy else "error", detail)
            if scheduled is None:
                raise
            return None
        run: Run = self.app.state.runs.runs[response.run_id]
        run.routine = str(row["id"])
        user = response.user_message.id if response.user_message else None
        await self.record(row, scheduled, "running", None, user, response.assistant_message.id, run)
        return response

    async def send(self, row: dict[str, Any]) -> RunResponse:
        from .api.chats import start_message

        chat = await chats.chat(self.store, str(row["chat_id"]))
        request = cast(Request, SimpleNamespace(app=self.app))
        async with self.app.state.runs.chat_lock(chat.id):
            # The routine decides whether its runs may search the web, whatever the chat was
            # last set to: a news brief needs it even if the chat began without it.
            send = Send(
                content=str(row["prompt"]),
                parent_id=chat.current_leaf_id,
                web=bool(row["web"]),
            )
            response: RunResponse = await start_message(chat.id, send, request)
        return response

    async def record(
        self,
        row: dict[str, Any],
        scheduled: datetime | None,
        status: str,
        detail: str | None,
        user: str | None = None,
        assistant: str | None = None,
        run: "Run | None" = None,
    ) -> None:
        identifier, date = uid(), now()
        await self.store.batch(
            [
                (
                    "INSERT INTO routine_runs VALUES (?,?,?,?,?,?,?,?)",
                    (
                        identifier,
                        row["id"],
                        stamp(scheduled) if scheduled else None,
                        date,
                        status,
                        user,
                        assistant,
                        detail,
                    ),
                ),
                (
                    "UPDATE routines SET last_run_at=?,last_status=? WHERE id=?",
                    (date, status, row["id"]),
                ),
            ]
        )
        if run is not None:
            watcher = asyncio.create_task(self.watch(run, identifier, str(row["id"])))
            self.watchers.add(watcher)
            watcher.add_done_callback(self.watchers.discard)

    async def watch(self, run: "Run", identifier: str, routine: str) -> None:
        """Record how the run ended. Waiting never cancels the run itself."""
        if run.task:
            await asyncio.wait({run.task})
        status = run.message.status
        status = status if status in ("complete", "error", "stopped") else "error"
        detail = run.message.error.message if run.message.error else None
        await self.store.batch(
            [
                (
                    "UPDATE routine_runs SET status=?,detail=? WHERE id=?",
                    (status, detail, identifier),
                ),
                ("UPDATE routines SET last_status=? WHERE id=?", (status, routine)),
            ]
        )
        if status == "complete":
            await self.file(routine, run.message.id)

    async def file(self, routine: str, message_id: str) -> None:
        """A routine that files its results puts this one in the Library; a result already
        there, or a Library that can't take it, is left as it is (the chat still has it)."""
        row = await self.store.one(
            "SELECT library,collection_id FROM routines WHERE id=?", (routine,)
        )
        if not row or not row["library"]:
            return
        from .api.library import keep
        from .schemas import LibrarySave

        try:
            await keep(
                self.app,
                LibrarySave(message_id=message_id, collection_id=row["collection_id"]),
            )
        except AppError as exc:
            log.warning("routine result not filed: %s", exc.message)
