"""Watches (SPEC §F21): "tell me when…". A scheduled task that looks at one page, or at the
news on something, and says nothing until what was asked about happens.

The host looks, and compares with the last time; the model is only asked when something is
different, and only whether that is it. A watch has a chat of its own: its first look says how
things stand, and each time it tells the user something it adds a message there and sends a
notification. Nothing of the user's goes along with a look but the address they gave, or
search words made from what they asked to be told.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime
from time import monotonic
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

from fastapi import FastAPI, Request
from pydantic import Field

from ..agent.loop import AgentRun, Slot, Step
from ..agent.outcome import Outcome
from ..agent.tools import source_block
from ..brief import desk
from ..db import chats, settings
from ..db.connections import now, uid
from ..db.core import Store
from ..errors import AppError
from ..providers.base import ChatRequest, ToolCall
from ..push import preview
from ..runs import earlier, quiet, titles
from ..runs.context import Context
from ..schemas import (
    AgentStep,
    ChatCreate,
    Message,
    ModelInfo,
    Passage,
    Routine,
    RoutineSchedule,
    RunResponse,
    SearchResult,
    Send,
    Source,
    WatchAlert,
    WatchInfo,
    WatchInput,
    WatchState,
)
from ..search import cache, citations
from ..search.fetch import _public_address
from ..search.merge import canonical, merge
from ..search.providers import Providers
from . import look, reading, words
from .look import Seen, steady
from .prompt import JUDGE, SETUP
from .words import Verdict

if TYPE_CHECKING:
    from ..runs.manager import Run

log = logging.getLogger(__name__)
MOST = 40  # Watches.
AT_ONCE = 2  # Looks side by side; the model still answers one at a time.
LOOK_SECONDS = 120.0  # One page, with a browser if it takes one, and its turn at that.
STORY_SECONDS = 12.0  # One page of news.
OPENED = 3  # New articles read; of the others the search's words are enough.
ASK_SECONDS = 180.0  # One small job of the model.
LOST = 3  # Looks in a row that didn't work before it says so.
WAIT_SECONDS = 600  # For the chat's own answer to finish before adding to it.
EVERY_DAY = [0, 1, 2, 3, 4, 5, 6]
EVERY = 60  # Minutes between looks, when nothing else is said.
KEPT = ("prompt", "schedule_json", "enabled", "next_run_at", "watch_json")

StepFn = Callable[[ChatRequest], Awaitable[Step]]


class Memory(WatchState):
    """A watch as it's kept: with what the next look is compared with."""

    own: bool = False  # Its chat was made for it, and has its name.
    topic: str = ""  # What to search the news for.
    text: str = ""  # The part of the page it's about, as it was.
    titles: list[str] = Field(default_factory=list)  # Headlines seen.
    draw: bool = False  # The page only shows in a browser.
    begun: bool = False  # Its first look has been told.
    fails: int = 0  # Looks in a row that didn't work.
    lost: bool = False  # And that has been told.

    @property
    def key(self) -> tuple[str, str | None]:
        return self.what, self.url


def cadence(row: dict[str, Any]) -> int:
    return RoutineSchedule.model_validate_json(str(row["schedule_json"])).every or EVERY


def every(minutes: int) -> RoutineSchedule:
    return RoutineSchedule(days=EVERY_DAY, time="00:00", tz="UTC", every=minutes)


def name_of(memory: Memory, chat_title: str) -> str:
    """What a watch is called: in a chat of its own as the chat, which the user may rename."""
    return chat_title if memory.own else memory.title or chat_title


async def news(store: Store, values: dict[str, Any], fixtures: Any, topic: str) -> list[Any]:
    found, errors = await Providers(store, values, fixtures).news(topic, sparing=True)
    results = merge([found], values["web.blocked_domains"], per_site=4, limit=40)
    if errors and not results:
        raise ValueError("the news search didn't answer")
    return results


@dataclass
class Said:
    """What a look leads to: words for the chat, or none."""

    text: str = ""
    head: str = ""  # What happened, for the notification.
    body: str = ""


class Quiet:
    """How a look asks the model and numbers its sources, with nobody watching it."""

    def __init__(self, app: FastAPI, model: ModelInfo, chat_id: str) -> None:
        self.app, self.model, self.chat_id = app, model, chat_id
        self.sources: list[Source] = []

    async def ask(self, system: str, user: str, careful: bool = False) -> str:
        request = quiet.small(self.model, system, user, careful)
        text: str = await quiet.quiet(self.app.state.runs, self.model, request, ASK_SECONDS)
        return text

    async def issue(self, result: SearchResult, passages: list[Passage]) -> Source:
        same = next((source for source in self.sources if source.url == result.url), None)
        if same:
            same.passages = passages
            return same
        source = Source(
            n=len(self.sources) + 1,
            url=result.url,
            title=result.title or result.url,
            site_name=result.site_name or words.site(result.url),
            domain=words.site(result.url),
            published_at=result.published_at,
            fetched_at=now(),
            passages=passages,
        )
        self.sources.append(source)
        return source

    @asynccontextmanager
    async def reading(self) -> AsyncIterator[None]:
        yield

    async def rename(self, title: str) -> None:
        """Give the chat the watch's name, unless the user gave it one."""
        await self.app.state.store.batch(
            [
                (
                    "UPDATE chats SET title=?,title_source='auto' WHERE id=? "
                    "AND title_source!='user'",
                    (title, self.chat_id),
                ),
                (
                    "UPDATE chat_search SET title=(SELECT title FROM chats WHERE id=?) "
                    "WHERE chat_id=?",
                    (self.chat_id, self.chat_id),
                ),
            ]
        )

    async def began(self, memory: Memory) -> None:
        pass

    async def ended(self, problem: str = "") -> None:
        pass


class Live(Quiet):
    """The first look, which is an answer in its chat: its steps show, and other chats can use
    the model while it reads."""

    def __init__(
        self, app: FastAPI, model: ModelInfo, run: Run, host: AgentRun, slot: Slot
    ) -> None:
        super().__init__(app, model, run.message.chat_id)
        self.run, self.host, self.slot = run, host, slot
        self.step: tuple[AgentStep, str, float] | None = None

    async def ask(self, system: str, user: str, careful: bool = False) -> str:
        self.host.info.model_calls += 1
        adapter = await self.app.state.registry.adapter(self.model.connection_id)
        request = quiet.small(self.model, system, user, careful)
        return await quiet.reply(adapter, request, ASK_SECONDS)

    async def issue(self, result: SearchResult, passages: list[Passage]) -> Source:
        title, site = result.title or result.url, result.site_name
        source = await self.host.issue(
            result.url, title, site, result.published_at, "page", passages
        )
        if source not in self.sources:
            self.sources.append(source)
        return source

    @asynccontextmanager
    async def reading(self) -> AsyncIterator[None]:
        self.slot.release()
        try:
            yield
        finally:
            await self.slot.acquire()

    async def rename(self, title: str) -> None:
        await titles.name(self.app.state.store, self.run, title)

    async def began(self, memory: Memory) -> None:
        tool, kind, label, place = (
            ("read_page", "read", "Read a page", memory.url)
            if memory.url
            else ("news", "news", "Read the news", memory.topic)
        )
        step = await self.host.begin(ToolCall("", tool, ""), kind, label, place)
        self.step = step, place, monotonic()

    async def ended(self, problem: str = "") -> None:
        if self.step is None:
            return
        step, place, started = self.step
        numbers = [source.n for source in self.sources]
        outcome = Outcome("", "failed", problem) if problem else Outcome("", sources=numbers)
        await self.host.end(step, outcome, "read", place, started)
        self.step = None


class Watches:
    def __init__(self, app: FastAPI) -> None:
        self.app = app
        self.looking: set[str] = set()
        self.tasks: set[asyncio.Task[None]] = set()
        self.gate = asyncio.Semaphore(AT_ONCE)
        self.read, self.news = reading.read_page, news  # Tests swap these for invented ones.

    @property
    def store(self) -> Store:
        store: Store = self.app.state.store
        return store

    async def close(self) -> None:
        for task in list(self.tasks):
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    def state(self, row: dict[str, Any], chat_title: str) -> WatchState:
        """A watch for the Scheduled page: without what it compares with."""
        memory = Memory.model_validate_json(str(row["watch_json"]))
        shown = WatchState.model_validate(memory.model_dump())
        shown.title, shown.looking = name_of(memory, chat_title), row["id"] in self.looking
        return shown

    # Making and changing one ---------------------------------------------------------------

    async def address(self, url: str | None) -> str | None:
        """The page's address, or a plain word on why it can't be watched."""
        if not url or not url.strip():
            return None
        url = url.strip()
        if "://" not in url:
            url = "https://" + url
        clean = canonical(url) and "https://" + url.split("://", 1)[1].split("#", 1)[0]
        try:
            await asyncio.to_thread(_public_address, clean)
        except (ValueError, OSError):
            raise AppError(
                "validation_error",
                "That doesn't look like a public web page. Check the address.",
                422,
            ) from None
        return clean

    async def create(self, body: WatchInput) -> Routine:
        """A new watch from the Scheduled page, in a new chat, and its first look."""
        from ..api.chats import create

        settings = body.settings
        memory = Memory(what=settings.what, url=await self.address(settings.url), own=True)
        memory.once = settings.once
        await self.room()
        request = cast(Request, SimpleNamespace(app=self.app))
        chat = await create(ChatCreate(web_enabled=True), request)
        try:
            row = await self.insert(chat.id, memory, body.every, body.enabled)
            await self.begin(row, Send(content=self.wording(memory)))
        except AppError:  # No model to look with: nothing was made.
            await self.store.execute("DELETE FROM chats WHERE id=?", (chat.id,))
            raise
        routine: Routine = await self.app.state.routines.routine(str(row["id"]))
        return routine

    async def ask(self, chat_id: str, body: Send) -> RunResponse:
        """A message sent with Watch: from here on this chat watches for it. In a chat that
        watches already, it's what it watches for from now on."""
        if body.attachment_ids:
            raise AppError("validation_error", "A watch looks at the web, not at files.", 422)
        wanted = words.asked(body.content)
        memory = Memory(what=wanted.what[:400], url=await self.address(wanted.url))
        memory.once = wanted.once
        row = await self.store.one("SELECT * FROM routines WHERE chat_id=?", (chat_id,))
        if row and not row["watch_json"]:
            raise AppError(
                "chat_scheduled",
                "This chat has a scheduled task. Start the watch in a new chat.",
                409,
            )
        if row:
            old = Memory.model_validate_json(str(row["watch_json"]))
            # "Only when it's under $3,000": still about the same page.
            memory.own, memory.url = old.own, memory.url or old.url
            before = {key: row[key] for key in KEPT}
            await self.update(str(row["id"]), memory, wanted.every or cadence(row), True)
        else:
            await self.room()
            memory.own = body.parent_id is None
            row = await self.insert(chat_id, memory, wanted.every or EVERY, True)
            before = None
        try:
            return await self.begin(row, body)
        except AppError:  # Not started: everything's as it was, the words in the box too.
            if before is None:
                await self.store.execute("DELETE FROM routines WHERE id=?", (row["id"],))
            else:
                await self.store.execute(
                    f"UPDATE routines SET {','.join(key + '=?' for key in KEPT)} WHERE id=?",
                    (*before.values(), row["id"]),
                )
            raise

    async def room(self) -> None:
        many = await self.store.one(
            "SELECT count(*) AS n FROM routines WHERE watch_json IS NOT NULL"
        )
        if many and int(many["n"]) >= MOST:
            raise AppError(
                "validation_error", f"{MOST} watches is the most. Remove one you're done with.", 422
            )

    @staticmethod
    def wording(memory: Memory) -> str:
        """A watch as a message in its chat."""
        return f"{memory.what}\n{memory.url}" if memory.url else memory.what

    async def insert(
        self, chat_id: str, memory: Memory, minutes: int, enabled: bool
    ) -> dict[str, Any]:
        schedule, moment = every(minutes), now()
        identifier = uid()
        await self.store.execute(
            "INSERT INTO routines (id,chat_id,prompt,schedule_json,enabled,next_run_at,created_at,"
            "updated_at,web,library,watch_json) VALUES (?,?,?,?,?,?,?,?,1,0,?)",
            (
                identifier,
                chat_id,
                memory.what,
                schedule.model_dump_json(),
                int(enabled),
                self.app.state.routines.upcoming(schedule, enabled),
                moment,
                moment,
                memory.model_dump_json(),
            ),
        )
        self.app.state.routines.wake.set()
        return (await self.memory(identifier))[0]

    async def update(self, identifier: str, memory: Memory, minutes: int, enabled: bool) -> None:
        schedule = every(minutes)
        await self.store.execute(
            "UPDATE routines SET prompt=?,schedule_json=?,enabled=?,next_run_at=?,watch_json=?,"
            "updated_at=? WHERE id=?",
            (
                memory.what,
                schedule.model_dump_json(),
                int(enabled),
                self.app.state.routines.upcoming(schedule, enabled),
                memory.model_dump_json(),
                now(),
                identifier,
            ),
        )
        self.app.state.routines.wake.set()

    async def save(self, identifier: str, body: WatchInput) -> Routine:
        """Change a watch. One that looks for something else, or elsewhere, starts over."""
        row, memory = await self.memory(identifier)
        url = await self.address(body.settings.url)
        changed = (body.settings.what, url) != memory.key
        if changed:
            memory = Memory(what=body.settings.what, url=url, own=memory.own)
        memory.once = body.settings.once
        await self.update(identifier, memory, body.every, body.enabled)
        if changed:
            chat = await chats.chat(self.store, str(row["chat_id"]))
            said = Send(content=self.wording(memory), parent_id=chat.current_leaf_id)
            try:
                await self.begin(row, said)
            except AppError as exc:
                if exc.code != "run_active":
                    raise
                self.soon(identifier)  # Its chat is answering something: told after that.
        elif body.enabled and not row["enabled"]:
            self.soon(identifier)
        routine: Routine = await self.app.state.routines.routine(identifier)
        return routine

    async def begin(self, row: dict[str, Any], body: Send) -> RunResponse:
        """The first look, as an answer in its chat, so it's seen at work. From a message its
        chat is locked already."""
        from ..api.chats import start_message

        routines = self.app.state.routines
        chat = await routines.with_model(await chats.chat(self.store, str(row["chat_id"])))
        _, memory = await self.memory(str(row["id"]))
        request = cast(Request, SimpleNamespace(app=self.app))
        lock = self.app.state.runs.chat_lock(chat.id)
        async with nullcontext() if body.tool == "watch" else lock:
            # The chat's own switches for the web and the Library stay as they are.
            sent = body.model_copy(update={"tool": "watch", "web": None, "library": None})
            response = await start_message(
                chat.id, sent, request, watch=WatchInfo(first=True, what=memory.what)
            )
        run: Run = self.app.state.runs.runs[response.run_id]
        await routines.record(row, None, "running", None, None, response.assistant_message.id, run)
        return response

    async def memory(self, identifier: str) -> tuple[dict[str, Any], Memory]:
        row = await self.store.one("SELECT * FROM routines WHERE id=?", (identifier,))
        if not row or not row["watch_json"]:
            raise AppError("not_found", "Watch not found.", 404)
        return row, Memory.model_validate_json(str(row["watch_json"]))

    async def keep(self, identifier: str, memory: Memory) -> bool:
        """Remember a look, unless the watch was changed or removed meanwhile."""
        row = await self.store.one("SELECT watch_json FROM routines WHERE id=?", (identifier,))
        if not row or not row["watch_json"]:
            return False
        latest = Memory.model_validate_json(str(row["watch_json"]))
        if latest.key != memory.key:
            return False
        memory.once, memory.alert = latest.once, latest.alert
        await self.write(identifier, memory)
        return True

    async def write(self, identifier: str, memory: Memory) -> None:
        await self.store.execute(
            "UPDATE routines SET watch_json=? WHERE id=?", (memory.model_dump_json(), identifier)
        )

    async def waits(self, identifier: str, alert: WatchAlert | None) -> None:
        """Put what it told on Home, or take it off: it's been read, or put away."""
        _, memory = await self.memory(identifier)
        if alert != memory.alert:
            memory.alert = alert
            await self.write(identifier, memory)

    # Looking -------------------------------------------------------------------------------

    async def work(
        self, identifier: str, minutes: int, memory: Memory, values: dict[str, Any], way: Quiet
    ) -> Said | None:
        """One look at a watch, and what comes of it. None when it was changed or removed
        meanwhile."""
        if not memory.url and not memory.topic:
            await self.name(memory, way)
        first, said, happened = not memory.begun, Said(), False
        await way.began(memory)
        try:
            seen, answer = await self.examine(memory, values, way)
        except (ValueError, OSError) as exc:  # The page, or the news search.
            problem = str(exc) or "timed out"
            await way.ended(problem)
            memory.fails, memory.problem = memory.fails + 1, words.reason(problem)
            if not memory.lost and (first or memory.fails >= LOST):
                memory.lost = True
                text = words.blind(memory.url, memory.topic, problem, minutes, first)
                said = Said(text, "Can't look any more", text)
            if first and memory.url and not memory.title:
                # Its address often says what it is. Read after all, the page names it again.
                await self.name(memory, way, memory.url)
                memory.topic = ""
        else:
            await way.ended()
            memory.text, memory.titles = seen.text or memory.text, seen.titles or memory.titles
            memory.fails, memory.problem, memory.lost, memory.begun = 0, None, False, True
            if answer and not answer.unsaid:
                memory.now = answer.now
            if first:
                phone, found = await self.reaches_phone(values), len(way.sources)
                said.text = words.begun(
                    answer, memory.url, memory.topic, minutes, memory.once, phone, found
                )
            if answer and answer.tell:
                happened, said.head, said.body = True, answer.head, answer.say
                said.text = said.text or words.happened(answer, memory.once)
        memory.checked_at = now()
        if happened:
            memory.told_at = memory.checked_at
        if not await self.keep(identifier, memory):
            return None
        if happened and memory.once:
            await self.store.execute(
                "UPDATE routines SET enabled=0,next_run_at=NULL WHERE id=?", (identifier,)
            )
        return said

    async def examine(
        self, memory: Memory, values: dict[str, Any], way: Quiet
    ) -> tuple[Seen, Verdict | None]:
        """What's there now, and the model's word on it when something is different."""
        if not memory.url:
            async with way.reading():
                seen = await self.stories(memory, values)
            return seen, None if seen.same else await self.judge(memory, seen, way)
        async with way.reading():
            seen, memory.draw = await self.page(memory, memory.draw)
        if seen.same:
            return seen, None
        if not memory.topic:
            await self.name(memory, way, seen.pages[0][0].title[:120])
        answer = await self.judge(memory, seen, way)
        if not answer.unsaid or memory.draw:
            return seen, answer
        # The page as it's sent doesn't say. The way a browser shows it, maybe it does.
        try:
            async with way.reading():
                shown, _ = await self.page(memory, True)
        except (ValueError, OSError):
            return seen, answer
        if steady(shown.text) != steady(seen.text):
            more = await self.judge(memory, shown, way)
            if not more.unsaid:
                memory.draw = True
                return shown, more
        return seen, answer

    async def name(self, memory: Memory, way: Quiet, page: str = "") -> None:
        """What to call it, and what to search the news for."""
        wanted = f"{memory.what}\n(The page they mean: {page})" if page else memory.what
        title, memory.topic = words.setup(await way.ask(SETUP, wanted), memory.what)
        memory.title = titles.plain_title(title)
        if memory.title and memory.own:
            await way.rename(memory.title)

    async def judge(self, memory: Memory, seen: Seen, way: Quiet) -> Verdict:
        blocks = [
            source_block(await way.issue(result, passages), passages)
            for result, passages in seen.pages
        ]
        last = (
            f"How it stood the last time, {words.clock(memory.checked_at)}: "
            f"{memory.now or 'not known'}"
            if memory.begun and memory.checked_at
            else "This is the first look."
        )
        said = [
            f"Today is {datetime.now().astimezone():%A, %B %-d, %Y}.",
            f"What they want to be told about: {memory.what}",
            last,
        ]
        if seen.changes:
            said.append(
                "What changed on the page since then (- went, + came):\n" + "\n".join(seen.changes)
            )
        what = "The page now:" if memory.url else "News that wasn't there the last time:"
        said.append("\n".join([what, *blocks]))
        answer = words.verdict(await way.ask(JUDGE, "\n\n".join(said), True), len(blocks))
        if answer is None:  # It's looked at again the next time, as if this one hadn't been.
            raise AppError("watch_unclear", "The model's answer couldn't be used.", 502)
        return answer

    async def page(self, memory: Memory, draw: bool) -> tuple[Seen, bool]:
        """The page as it is now, and whether it took a browser to see it."""
        url = str(memory.url)
        async with asyncio.timeout(LOOK_SECONDS):
            page, facts, drawn = await self.read(url, draw)
        return look.at_page(url, memory.what, page, facts, memory.text), drawn

    async def stories(self, memory: Memory, values: dict[str, Any]) -> Seen:
        """News about it that wasn't there the last time, with what its pages say."""
        fixtures, topic = self.app.state.search.fixtures, memory.topic
        async with asyncio.timeout(LOOK_SECONDS):
            found = await self.news(self.store, values, fixtures, topic)
        fresh, headlines = look.in_the_news(found, topic, memory.titles)

        async def opened(result: SearchResult) -> list[Passage]:
            async with asyncio.timeout(STORY_SECONDS):
                page = await cache.read(self.store, result.url, 1, fixtures, "day")
            return look.part(page, memory.what)

        read = await asyncio.gather(
            *(opened(result) for result in fresh[:OPENED]), return_exceptions=True
        )
        pages = []
        for n, result in enumerate(fresh):
            passages = read[n] if n < len(read) else []
            if isinstance(passages, BaseException) or not passages:
                # What the search says about it is something too.
                words_of_it = desk.says(result) or result.title
                passages = [Passage(source_url=result.url, ord=0, text=words_of_it)]
            pages.append((result, passages))
        return Seen(pages=pages, titles=headlines, same=not pages)

    # The first look, as an answer ------------------------------------------------------------

    async def __call__(
        self,
        run: Run,
        model: ModelInfo,
        context: Context,
        params: dict[str, Any],
        values: dict[str, Any],
        step: StepFn,
        slot: Slot,
    ) -> None:
        row = await self.store.one(
            "SELECT id,schedule_json FROM routines WHERE chat_id=? AND watch_json IS NOT NULL",
            (run.message.chat_id,),
        )
        if not row:
            raise AppError("not_found", "This watch was removed.", 404)
        identifier = str(row["id"])
        _, memory = await self.memory(identifier)
        request = ChatRequest(model.model_id, context.messages, params, model.context_length)
        agent = self.app.state.runs.agent
        host = AgentRun(agent, run, request, context, ["read_page"], values, step, slot)
        self.looking.add(identifier)
        try:
            way = Live(self.app, model, run, host, slot)
            said = await self.work(identifier, cadence(row), memory, values, way)
        finally:
            self.looking.discard(identifier)
        text = said.text if said else "This watch was changed before its first look was over."
        if run.message.watch:
            run.message.watch.now = memory.now
        run.message.content = text
        await run.emit("text.delta", {"text": text})

    async def reaches_phone(self, values: dict[str, Any]) -> bool:
        return values.get("push.routines", True) is not False and bool(
            await self.store.one("SELECT 1 AS n FROM push_devices LIMIT 1")
        )

    # And the ones after it -----------------------------------------------------------------

    def soon(self, identifier: str) -> None:
        """Look in the background, unless that's going on already."""
        if identifier in self.looking:
            return
        self.looking.add(identifier)
        task = asyncio.create_task(self.check(identifier), name="watch-" + identifier)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def check(self, identifier: str) -> None:
        try:
            async with self.gate:
                await self.look(identifier)
        except AppError as exc:  # The model, not the page: it's looked at again next time.
            log.warning("watch %s: %s", identifier, exc.code)
            await self.unjudged(identifier)
        except Exception:  # noqa: BLE001 - one watch must not stop the others.
            log.exception("watch %s failed", identifier)
        finally:
            self.looking.discard(identifier)

    async def unjudged(self, identifier: str) -> None:
        """Say on the Scheduled page that a look came to nothing. What was there isn't
        remembered, so the next look asks about it again."""
        try:
            _, memory = await self.memory(identifier)
        except AppError:  # Removed meanwhile.
            return
        memory.problem = "the model didn't answer"
        await self.write(identifier, memory)

    async def look(self, identifier: str) -> None:
        row, memory = await self.memory(identifier)
        routines = self.app.state.routines
        chat = await routines.with_model(await chats.chat(self.store, str(row["chat_id"])))
        model: ModelInfo = await self.app.state.registry.resolve(chat.connection_id, chat.model_id)
        values = await settings.get(self.store)
        first, way = not memory.begun, Quiet(self.app, model, chat.id)
        said = await self.work(identifier, cadence(row), memory, values, way)
        if said is None or not said.text:
            return
        info = WatchInfo(first=first, what=memory.what, now=memory.now)
        message = await self.say(chat.id, said.text, info, way.sources)
        await routines.record(row, None, "complete", said.head or None, None, message.id)
        if not said.head:
            return
        alert = WatchAlert(head=said.head, message_id=message.id, at=message.created_at)
        await self.waits(identifier, alert)
        if await self.reaches_phone(values):
            title = name_of(memory, (await chats.chat(self.store, chat.id)).title)
            await self.app.state.push.send(
                f"{title}: {said.head}",
                preview(said.body),
                f"/c/{chat.id}#m-{message.id}",
                "watch-" + identifier,
            )

    async def say(self, chat_id: str, text: str, info: WatchInfo, sources: list[Source]) -> Message:
        """A message in the watch's chat, after whatever is being answered there."""
        from ..db import messages

        runs = self.app.state.runs
        until = asyncio.get_running_loop().time() + WAIT_SECONDS
        while any(run.chat_id == chat_id for run in await runs.active()):
            if asyncio.get_running_loop().time() > until:
                break
            await asyncio.sleep(2)
        async with runs.chat_lock(chat_id):
            chat = await chats.chat(self.store, chat_id)
            identifier, moment = uid(), now()
            await self.store.batch(
                [
                    (
                        "INSERT INTO messages(id,chat_id,parent_id,role,content,status,"
                        "connection_id,model_id,watch_json,created_at,updated_at) "
                        "VALUES (?,?,?,'assistant',?,'complete',?,?,?,?,?)",
                        (
                            identifier,
                            chat_id,
                            chat.current_leaf_id,
                            text,
                            chat.connection_id,
                            chat.model_id,
                            info.model_dump_json(),
                            moment,
                            moment,
                        ),
                    ),
                    (
                        "UPDATE chats SET current_leaf_id=?,updated_at=? WHERE id=?",
                        (identifier, moment, chat_id),
                    ),
                    (
                        "INSERT INTO chat_search(chat_id,message_id,title,content) "
                        "VALUES (?,?,?,?)",
                        (chat_id, identifier, chat.title, text),
                    ),
                ]
            )
            message = await messages.message(self.store, identifier)
            used = citations.cited(text)
            for source in sources:
                await earlier.save(self.store, message, source, source.n in used)
        return message
