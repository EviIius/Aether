import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ..db import messages
from ..db.connections import now, uid
from ..db.core import Store
from ..errors import AppError
from ..providers.base import ChatRequest
from ..providers.registry import Registry
from ..schemas import (
    ActiveRun,
    Chat,
    Message,
    MessageTool,
    ModelInfo,
    ResearchPlan,
    RunEvent,
    Source,
)
from .ahead import Ahead
from .context import Context

if TYPE_CHECKING:
    from ..agent.loop import Agent
    from ..brief.service import Briefs
    from ..push import Push
    from ..research.plan import Waiting
    from ..research.service import Research
    from ..watch.service import Watches


@dataclass
class Run:
    id: str
    message: Message
    events: list[RunEvent] = field(default_factory=list)
    changed: asyncio.Condition = field(default_factory=asyncio.Condition)
    closed: bool = False
    task: asyncio.Task[None] | None = None
    answer_now: asyncio.Event = field(default_factory=asyncio.Event)
    routine: str | None = None  # Set when a routine started this run.
    notes: str | None = None  # The recording, when meeting notes started this run.
    again: bool = False  # A scheduled run that gets one more try if it fails.
    shared: bool = False  # Asked from another app on the phone, which hears about the answer.
    tool: MessageTool | None = None  # What the message was sent with.
    spoken: bool = False  # It was said aloud, and the answer is heard.
    ahead: Chat | None = None  # Only what comes before a question is read, for this chat.
    heard: str | None = None  # Where the answer before was cut off.
    plan: Waiting | None = None  # A research plan the user can still change.
    # Sources that are numbered before it starts: its project's files, and those of the answers
    # it goes on from.
    earlier: list[Source] = field(default_factory=list)
    files: list[Source] = field(default_factory=list)  # The project's, which the model has whole.

    async def emit(self, kind: Any, data: dict[str, Any]) -> None:
        async with self.changed:
            self.events.append(RunEvent.model_validate({"type": kind, "data": data}))
            if kind == "run.closed":
                self.closed = True
            self.changed.notify_all()

    async def tail(self, after: int = 0) -> AsyncIterator[tuple[int, RunEvent]]:
        index = max(0, after)
        while True:
            async with self.changed:
                while len(self.events) <= index and not self.closed:
                    await self.changed.wait()
                batch = self.events[index:]
                done = self.closed
            for event in batch:
                index += 1
                yield index, event
            if done:
                return


WebHook = Callable[[Run, ChatRequest, Context, bool], Awaitable[None]]


class RunManager:
    def __init__(self, store: Store, registry: Registry, data_dir: Any) -> None:
        self.store, self.registry, self.data_dir = store, registry, data_dir
        self.runs: dict[str, Run] = {}
        self.semaphores: dict[str, asyncio.Semaphore] = {}
        self.limits: dict[str, int] = {}
        self.waiting: dict[str, int] = {}
        self.web_hook: WebHook | None = None
        self.web_finalize: Callable[[Run], Awaitable[None]] | None = None
        self.library_hook: Callable[[Run, ChatRequest, Context], Awaitable[None]] | None = None
        self.library_finalize: Callable[[Run], Awaitable[None]] | None = None
        self.agent: Agent | None = None
        self.push: Push | None = None
        self.brief: Briefs | None = None  # Writes the runs whose message is a daily brief.
        self.research: Research | None = None  # And those that are deep research.
        self.watches: Watches | None = None  # And a watch's first look.
        self.chat_locks: dict[str, asyncio.Lock] = {}
        self.ahead = Ahead(self)
        self.arrived = asyncio.Event()  # Another answer has begun.

    def chat_lock(self, chat_id: str) -> asyncio.Lock:
        return self.chat_locks.setdefault(chat_id, asyncio.Lock())

    async def recover(self) -> None:
        await self.store.execute(
            "UPDATE messages SET status='interrupted',error_json=?,updated_at=? WHERE"
            " status='streaming'",
            ('{"code":"interrupted","message":"Interrupted because the server restarted."}', now()),
        )

    def start(
        self,
        message: Message,
        model: ModelInfo,
        context: Context,
        params: dict[str, Any],
        force_web: bool = False,
        tool: MessageTool | None = None,
        spoken: bool = False,
        heard: str | None = None,
        name: str | None = None,
    ) -> Run:
        """Begins an answer. Its `name` may be the page's own, which listens for it already."""
        run = Run(name or uid(), message, tool=tool, spoken=spoken, heard=heard)
        if self.ahead.chat and self.ahead.chat.id not in ("", message.chat_id):
            self.ahead.stop()  # Another chat. For this one, or a new one, step() looks closer.
        self.runs[run.id] = run
        self.arrived.set()
        self.arrived = asyncio.Event()
        run.task = asyncio.create_task(
            self.generate(run, model, context, params, force_web), name="answer-" + run.id
        )
        return run

    async def coming(self, identifier: str, wait: float) -> Run:
        """An answer whose message may still be on its way."""
        try:
            async with asyncio.timeout(wait):
                while identifier not in self.runs:
                    await self.arrived.wait()
        except TimeoutError:
            raise AppError("not_found", "Run not found.", 404) from None
        return self.runs[identifier]

    async def active(self) -> list[ActiveRun]:
        return [
            ActiveRun(run_id=r.id, chat_id=r.message.chat_id, assistant_message_id=r.message.id)
            for r in self.runs.values()
            if not r.closed and r.message.status == "streaming"
        ]

    async def cancel(self, identifier: str) -> None:
        run = self.runs.get(identifier)
        if not run:
            raise AppError("not_found", "Run not found.", 404)
        if run.closed:
            return
        if run.task:
            run.task.cancel()
            await asyncio.gather(run.task, return_exceptions=True)
        if not run.closed:
            if run.message.status == "streaming":
                run.message.status = "stopped"
                if run.message.stats:
                    run.message.stats.finish_reason = "stopped"
            await messages.save(self.store, run.message, True)
            await run.emit("message.done", {"message": run.message.model_dump()})
            await run.emit("run.closed", {})

    async def answer_now(self, identifier: str) -> None:
        """Ask an agent run to stop using tools and write its answer."""
        run = self.runs.get(identifier)
        if not run:
            raise AppError("not_found", "Run not found.", 404)
        run.answer_now.set()

    def change_plan(self, identifier: str, body: ResearchPlan) -> None:
        """Change, hold or start a research plan that's still waiting."""
        run = self.runs.get(identifier)
        if not run:
            raise AppError("not_found", "Run not found.", 404)
        if run.plan is None:
            raise AppError("research_started", "The research has started already.", 409)
        run.plan.change(body)

    async def close(self) -> None:
        self.ahead.stop()
        for run in list(self.runs.values()):
            if not run.closed:
                await self.cancel(run.id)

    async def generate(
        self, run: Run, model: ModelInfo, context: Context, params: dict[str, Any], force_web: bool
    ) -> None:
        from .generate import generate

        await generate(self, run, model, context, params, force_web)
