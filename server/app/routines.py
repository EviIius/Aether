"""Scheduled tasks ("routines" in the code): a chat thread with a schedule.

Each run sends the task's prompt as a new turn in its thread, through the same path as a
message typed in the app, so it gets the chat's model, tools and settings; the daily brief
(brief/service.py) gathers its own material instead. Runs go one at a time per chat. A run
that's too late to be of use (Aether was off) is skipped, never replayed in a burst, and a
scheduled run that fails gets one more try ten minutes later.
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request

from .db import chats, settings
from .db.connections import now, uid
from .db.core import Store
from .errors import AppError
from .schemas import (
    BriefSettings,
    Chat,
    ChatCreate,
    Routine,
    RoutineCreate,
    RoutineInput,
    RoutinePatch,
    RoutineRun,
    RoutineSchedule,
    RunResponse,
    Send,
)

if TYPE_CHECKING:
    from .runs.manager import Run

log = logging.getLogger(__name__)
MISSED = timedelta(minutes=15)  # Later than this, a scheduled run is skipped…
LATE_BRIEF = timedelta(hours=5)  # …but a morning brief is still worth having by noon…
LATE_ONCE = timedelta(days=1)  # …and what was asked for once is done when Aether is back.
AGAIN = timedelta(minutes=10)  # A failed run's second try.
RUNS_SHOWN = 30
HISTORY = 7  # Runs listed with each task.
IDLE = 60.0  # Check for changes at least this often, in seconds.


def next_run(schedule: RoutineSchedule, after: datetime) -> datetime | None:
    """The first scheduled moment strictly after `after`, in UTC (DST-aware); None once a
    one-time task's moment has passed."""
    if schedule.every:
        return after + timedelta(minutes=schedule.every)
    zone = ZoneInfo(schedule.tz)
    hour, minute = (int(part) for part in schedule.time.split(":"))
    if schedule.date:
        day = date.fromisoformat(schedule.date)
        at = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone).astimezone(UTC)
        return at if at > after else None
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


def useful_until(kind: str, schedule: RoutineSchedule) -> timedelta:
    """How late a run may still start."""
    return LATE_ONCE if schedule.date else LATE_BRIEF if kind == "brief" else MISSED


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
        chat_title = str(title["title"]) if title else ""
        runs = await self.store.rows(
            "SELECT * FROM routine_runs WHERE routine_id=? ORDER BY started_at DESC LIMIT ?",
            (row["id"], RUNS_SHOWN),
        )
        return Routine(
            id=str(row["id"]),
            chat_id=str(row["chat_id"]),
            chat_title=chat_title,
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
            run_message_ids=[str(r["user_message_id"]) for r in runs if r["user_message_id"]],
            kind="watch" if row["watch_json"] else row["kind"],
            brief=BriefSettings.model_validate_json(str(row["brief_json"]))
            if row["brief_json"]
            else None,
            watch=self.app.state.watches.state(row, chat_title) if row["watch_json"] else None,
            retrying=bool(row["retrying"]),
            runs=[
                RoutineRun(
                    id=str(r["id"]),
                    scheduled_for=r["scheduled_for"],
                    started_at=str(r["started_at"]),
                    finished_at=r["finished_at"],
                    status=r["status"],
                    detail=r["detail"],
                    message_id=r["assistant_message_id"],
                )
                for r in runs[:HISTORY]
            ],
        )

    async def row(self, identifier: str) -> dict[str, Any]:
        row = await self.store.one("SELECT * FROM routines WHERE id=?", (identifier,))
        if not row:
            raise AppError("not_found", "Scheduled task not found.", 404)
        return row

    async def routine(self, identifier: str) -> Routine:
        return await self.build(await self.row(identifier))

    async def all(self) -> list[Routine]:
        rows = await self.store.rows("SELECT * FROM routines ORDER BY created_at")
        return [await self.build(r) for r in rows]

    # Writing ---------------------------------------------------------------------------

    def upcoming(self, schedule: RoutineSchedule, enabled: bool) -> str | None:
        if not enabled:
            return None
        moment = next_run(schedule, self.clock())
        if moment is None:
            raise AppError(
                "validation_error", "That time has already passed. Pick a later one.", 422
            )
        return stamp(moment)

    async def create(self, body: RoutineCreate) -> Routine:
        """A scheduled task made on its own page: a new chat, and its schedule."""
        self.upcoming(body.schedule, body.enabled)  # A bad time leaves no empty chat behind.
        await self.collection(body.collection_id)
        from .api.chats import create

        request = cast(Request, SimpleNamespace(app=self.app))
        chat = await create(ChatCreate(web_enabled=body.web), request)
        title = body.title or " ".join(body.prompt.split())[:60]
        await self.store.execute(
            "UPDATE chats SET title=?,title_source=? WHERE id=?",
            (title, "user" if body.title else "fallback", chat.id),
        )
        return await self.save(chat.id, RoutineInput(**body.model_dump(exclude={"title"})))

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
            "enabled=excluded.enabled,next_run_at=excluded.next_run_at,retrying=0,"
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
        if row["watch_json"] and body.model_fields_set - {"enabled"}:
            raise AppError("validation_error", "Change a watch with PUT /api/watches.", 422)
        schedule = body.schedule or RoutineSchedule.model_validate_json(str(row["schedule_json"]))
        enabled = bool(row["enabled"]) if body.enabled is None else body.enabled
        web = bool(row["web"]) if body.web is None else body.web
        library = bool(row["library"]) if body.library is None else body.library
        collection = (
            body.collection_id if "collection_id" in body.model_fields_set else row["collection_id"]
        )
        await self.collection(collection)
        await self.store.execute(
            "UPDATE routines SET prompt=?,schedule_json=?,enabled=?,next_run_at=?,retrying=0,"
            "updated_at=?,web=?,library=?,collection_id=? WHERE id=?",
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
        if row["watch_json"] and enabled and not row["enabled"]:
            self.app.state.watches.soon(identifier)  # Back on: how do things stand now?
        self.wake.set()
        return await self.routine(identifier)

    async def delete(self, identifier: str) -> None:
        await self.row(identifier)
        await self.store.execute("DELETE FROM routines WHERE id=?", (identifier,))
        self.wake.set()

    # Running ---------------------------------------------------------------------------

    async def start(self) -> None:
        await self.store.execute(
            "UPDATE routine_runs SET status='error',detail=?,finished_at=? WHERE status='running'",
            ("Interrupted because the server restarted.", now()),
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
        """Run a task now. `scheduled` is when it was due, or None for Run now."""
        moment = self.clock()
        retry = bool(row["retrying"])
        if scheduled is not None:
            # Move on to the next run first, so a failure here can't make it fire again.
            schedule = RoutineSchedule.model_validate_json(str(row["schedule_json"]))
            after = next_run(schedule, moment)
            await self.store.execute(
                "UPDATE routines SET next_run_at=?,enabled=?,retrying=0 WHERE id=?",
                (stamp(after) if after else None, int(after is not None), row["id"]),
            )
            if row["watch_json"]:  # Looks by itself, and only says something when it has to.
                self.app.state.watches.soon(str(row["id"]))
                return None
            if retry and await self.done_by_hand(str(row["id"])):
                return None
            if moment - scheduled > useful_until(str(row["kind"]), schedule):
                await self.record(row, scheduled, "skipped", "Aether wasn't running then.")
                return None
        # Only a scheduled run gets a second try, and only one.
        again = scheduled is not None and not retry
        try:
            response = await self.send(row)
        except AppError as exc:
            busy = exc.code == "run_active"
            detail = "The chat was still answering." if busy else exc.message
            await self.record(row, scheduled, "skipped" if busy else "error", detail)
            if scheduled is None:
                raise
            if again and not busy:
                await self.once_more(str(row["id"]))
            return None
        run: Run = self.app.state.runs.runs[response.run_id]
        run.routine = str(row["id"])
        run.again = again
        user = response.user_message.id if response.user_message else None
        await self.record(row, scheduled, "running", None, user, response.assistant_message.id, run)
        return response

    async def done_by_hand(self, identifier: str) -> bool:
        """Whether someone was faster than the second try, with Run now or Retry."""
        last = await self.store.one(
            "SELECT r.status,r.started_at,m.parent_id FROM routine_runs r LEFT JOIN messages m "
            "ON m.id=r.assistant_message_id WHERE r.routine_id=? "
            "ORDER BY r.started_at DESC,r.rowid DESC LIMIT 1",
            (identifier,),
        )
        if not last or last["status"] in ("complete", "running"):
            return last is not None
        again = await self.store.one(
            "SELECT 1 FROM messages WHERE parent_id=? AND created_at>? "
            "AND status IN ('complete','streaming') LIMIT 1",
            (last["parent_id"], last["started_at"]),
        )
        return again is not None

    async def once_more(self, identifier: str) -> None:
        """Try a failed run again in ten minutes: Ollama or the network may just be restarting.
        Not when it was paused, changed to run sooner, or removed meanwhile."""
        soon = stamp(self.clock() + AGAIN)
        await self.store.execute(
            "UPDATE routines SET next_run_at=?,enabled=1,retrying=1 WHERE id=? AND retrying=0 "
            "AND (next_run_at>? OR (next_run_at IS NULL AND json_extract(schedule_json,'$.date') "
            "IS NOT NULL))",
            (soon, identifier, soon),
        )
        self.wake.set()

    async def send(self, row: dict[str, Any]) -> RunResponse:
        from .api.chats import start_message

        chat = await self.with_model(await chats.chat(self.store, str(row["chat_id"])))
        if row["kind"] == "brief":
            answer: RunResponse = await self.app.state.briefs.send(row, self.clock())
            return answer
        request = cast(Request, SimpleNamespace(app=self.app))
        async with self.app.state.runs.chat_lock(chat.id):
            # The task decides whether its runs may search the web, whatever the chat was
            # last set to: a news summary needs it even if the chat began without it.
            send = Send(
                content=str(row["prompt"]),
                parent_id=chat.current_leaf_id,
                web=bool(row["web"]),
            )
            response: RunResponse = await start_message(chat.id, send, request)
        return response

    async def with_model(self, chat: Chat) -> Chat:
        """The chat, moved to the default model when its own is no longer installed: a task
        shouldn't stop working because a model was deleted."""
        registry = self.app.state.registry
        try:
            await registry.resolve(chat.connection_id, chat.model_id)
            return chat
        except AppError as exc:
            if exc.code != "model_not_found":
                raise
        values = await settings.get(self.store)
        connection, model = values["default_connection_id"], values["default_model_id"]
        if (
            not connection
            or not model
            or (connection, model) == (chat.connection_id, chat.model_id)
        ):
            first = next((m for m in await registry.models() if m.chat_capable), None)
            if first is None:
                raise AppError("model_not_found", "There's no model to run this with.", 422)
            connection, model = first.connection_id, first.model_id
        await registry.resolve(connection, model)
        await self.store.execute(
            "UPDATE chats SET connection_id=?,model_id=? WHERE id=?", (connection, model, chat.id)
        )
        return await chats.chat(self.store, chat.id)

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
        identifier, moment = uid(), now()
        await self.store.batch(
            [
                (
                    "INSERT INTO routine_runs(id,routine_id,scheduled_for,started_at,"
                    "finished_at,status,user_message_id,assistant_message_id,detail) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        identifier,
                        row["id"],
                        stamp(scheduled) if scheduled else None,
                        moment,
                        None if run else moment,
                        status,
                        user,
                        assistant,
                        detail,
                    ),
                ),
                (
                    "UPDATE routines SET last_run_at=?,last_status=? WHERE id=?",
                    (moment, status, row["id"]),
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
                    "UPDATE routine_runs SET status=?,detail=?,finished_at=? WHERE id=?",
                    (status, detail, now(), identifier),
                ),
                ("UPDATE routines SET last_status=? WHERE id=?", (status, routine)),
            ]
        )
        if status == "complete":
            await self.file(routine, run.message.id)
        elif status == "error" and run.again:
            await self.once_more(routine)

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
