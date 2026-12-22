"""The daily brief (SPEC §F19): a scheduled task that gathers the weather and the news on the
topics the user follows, and has the local model write a page about them.

The host does the gathering, in the same order every day: the weather through SearXNG, then
one news search per topic and a read of the best pages. The model gets the result and writes;
it has no tools here, so it can't wander, and nothing of the user's own (memory apart, which
only models on this Mac see) is near a search. A brief is a turn in its own chat, so asking
about it is just the next message. Each day starts over: earlier briefs aren't sent along.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from html import escape
from time import monotonic
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI, Request

from ..agent.loop import AgentRun, Slot, Step
from ..agent.tools import Outcome, blocks_readers, clean, note_refusal, source_block
from ..db import chats, messages
from ..db.connections import now, uid
from ..db.core import Store
from ..errors import AppError
from ..providers.base import ChatRequest, ProviderMessage, ToolCall
from ..runs.context import Context
from ..schemas import (
    Brief,
    BriefEdition,
    BriefInfo,
    BriefInput,
    BriefSettings,
    BriefTopic,
    BriefWeather,
    Chat,
    ChatCreate,
    ModelInfo,
    Passage,
    Routine,
    RoutineSchedule,
    RunResponse,
    SearchResult,
    Send,
)
from ..search import cache
from ..search import weather as live_weather
from ..search.chunk import chunk
from ..search.extract import Page
from ..search.merge import merge
from ..search.providers import Providers
from ..search.rank import rank
from . import desk
from .prompt import PROMPT

if TYPE_CHECKING:
    from ..runs.manager import Run

log = logging.getLogger(__name__)
TITLE = "Daily brief"
READ_SECONDS = 12.0  # One page.
GATHER_SECONDS = 75.0  # Everything; what isn't in by then is left out.
AT_ONCE = 3  # Topics searched and read side by side.
TOPIC_TOKENS = 2000  # Of passages per topic, on a model with room for it.
TRIES = 2  # Outlets tried per story before its search result has to do.
STORIES = 3  # Told per topic, as the prompt asks; the model picks them from a few more.
EARLIER = 5  # How many earlier days' stories aren't told again.
NOTHING = "Nothing new"
FRAGMENT = "\nIts page didn't open: these words are all there is.\n\n"
QUIET = "A quiet day: nothing new on what you follow."
EMPTY = BriefTopic(topic="")  # Stands for "no topics" where one must have gone wrong.

StepFn = Callable[[ChatRequest], Awaitable[Step]]
Find = Callable[[AgentRun, str], Awaitable[tuple[list[SearchResult], list[str]]]]
Look = Callable[[str, str], Awaitable[list[dict[str, Any]]]]
Open = Callable[[AgentRun, str], Awaitable[Page]]


@dataclass
class Read:
    """One story as the model gets it: the page it was read from, and what that page says."""

    story: desk.Story
    page: SearchResult
    passages: list[Passage]
    outlet: str
    opened: bool  # False: only the search result's own words.


def today(schedule: RoutineSchedule, moment: datetime) -> date:
    return moment.astimezone(ZoneInfo(schedule.tz)).date()


def asked(day: date) -> str:
    """The brief's own turn in its chat."""
    return f"{TITLE} for {day:%A, %B} {day.day}"


def lead(content: str) -> str:
    """The brief's first sentence, before its topics."""
    return re.split(r"(?m)^#{1,6}\s", content, maxsplit=1)[0].strip()


def plain(text: str) -> str:
    return re.sub(r"[^\w]+", " ", text).strip().casefold()


def first(lines: list[str], count: int = STORIES) -> str:
    """A topic's text up to that many stories."""
    kept: list[str] = []
    for line in lines:
        if line.startswith("- "):
            count -= 1
            if count < 0:
                break
        kept.append(line)
    return "\n".join(kept).strip()


# The dash after a headline, but not the minus of "-5%".
HEADLINE = re.compile(r"^- \*\*(.+?)\*\*\s*[.:]?\s*(?:[\u2013\u2014]\s*|-\s+)?")


def story(line: str) -> str:
    """A story's line as it's asked for: "- **Headline.** What happened." Small models like a
    dash or a colon after the headline."""
    found = HEADLINE.match(line)
    if not found:
        return line
    name = found[1].strip().rstrip(" .:\u2013\u2014-")
    return f"- **{name}{'' if name.endswith(('?', '!')) else '.'}** {line[found.end() :]}".rstrip()


def shape(text: str, topics: list[str], empty: dict[str, str] | None = None) -> str:
    """The model's text in the brief's shape: the lead, then every topic in order under its own
    heading. Repairs what a small model varies (heading levels, bold headings, a title of its
    own, other bullets, a dash after a headline, a topic left out, more stories than it was
    asked for); the words stay
    the model's. A topic in `empty` had no stories, so whatever was written about it is
    replaced by why."""
    names = {plain(topic): topic for topic in topics}
    parts: dict[str, list[str]] = {}
    opening: list[str] = []
    current = opening
    for line in text.strip().splitlines():
        bare = line.strip()
        if re.fullmatch(r"`{3,}\w*|-{3,}|\*{3,}", bare):
            continue
        heading = re.fullmatch(r"#{1,6}\s+(.+?)\s*#*", bare) or re.fullmatch(
            r"\*\*([^*]+)\*\*\s*:?", bare
        )
        if heading:
            topic = names.get(plain(heading[1]))
            if topic is not None:
                current = parts.setdefault(topic, [])
                continue
            if bare.startswith("#"):
                continue  # A title of its own, or a topic nobody asked for: just the words stay.
        current.append(story(re.sub(r"^\s*(?:[-*•‣]|\d{1,2}[.)])\s+", "- ", line.rstrip())))
    if not parts and len(topics) == 1:
        # One topic and no heading: what follows the first paragraph is about it.
        blocks = re.split(r"\n\s*\n|\n(?=- )", "\n".join(opening).strip(), maxsplit=1)
        opening, parts[topics[0]] = [blocks[0]], blocks[1:]
    out = ["\n".join(opening).strip()]
    for topic in topics:
        body = (empty or {}).get(topic) or first(parts.get(topic, []))
        out.append(f"### {topic}\n\n{body or 'Nothing new.'}")
    return "\n\n".join(piece for piece in out if piece)


def forecast(weather: BriefWeather) -> str:
    """A brief without topics needs no model: the weather in a sentence or two."""

    def degrees(celsius: float) -> str:
        return f"{celsius * 9 / 5 + 32 if weather.fahrenheit else celsius:.0f}°"

    first = f"{degrees(weather.now)} and {weather.condition or 'dry'} in {weather.place}"
    rest = ""
    if weather.high is not None and weather.low is not None:
        rest = f" High {degrees(weather.high)}, low {degrees(weather.low)}."
    return (
        f"{first}{', ' + weather.note[0].lower() + weather.note[1:] if weather.note else ''}.{rest}"
    )


async def find(host: AgentRun, topic: str) -> tuple[list[SearchResult], list[str]]:
    return await Providers(host.store, host.values, host.fixtures).news(topic)


async def open_page(host: AgentRun, url: str) -> Page:
    """A news page: from the Mac, or through a reader service when it can't."""
    days = int(host.values["web.page_cache_days"])
    try:
        return await cache.read(host.store, url, days, host.fixtures, "day")
    except asyncio.CancelledError:
        raise
    except Exception:
        service = Providers(host.store, host.values, host.fixtures)
        if not service.readers():
            raise
        page, _ = await service.read(url)
        await cache.remember(host.store, url, page, days)
        return page


class Briefs:
    def __init__(self, app: FastAPI) -> None:
        self.app = app
        # Where the material comes from. Tests put invented news here.
        self.find: Find = find
        self.look: Look = live_weather.lookup
        self.open: Open = open_page

    @property
    def store(self) -> Store:
        return cast(Store, self.app.state.store)

    # Settings --------------------------------------------------------------------------

    async def row(self) -> dict[str, Any] | None:
        return await self.store.one("SELECT * FROM routines WHERE kind='brief'")

    async def save(self, body: BriefInput) -> Routine:
        """Set the brief up, or change its place, topics or schedule."""
        routines = self.app.state.routines
        upcoming = routines.upcoming(body.schedule, body.enabled)
        row, date_ = await self.row(), now()
        if row is None:
            chat = await self.chat()
            await self.store.execute(
                "INSERT INTO routines (id,chat_id,prompt,schedule_json,enabled,next_run_at,"
                "created_at,updated_at,web,kind,brief_json) VALUES (?,?,?,?,?,?,?,?,1,'brief',?)",
                (
                    uid(),
                    chat.id,
                    TITLE,
                    body.schedule.model_dump_json(),
                    int(body.enabled),
                    upcoming,
                    date_,
                    date_,
                    body.settings.model_dump_json(),
                ),
            )
        else:
            await self.store.execute(
                "UPDATE routines SET schedule_json=?,enabled=?,next_run_at=?,retrying=0,"
                "brief_json=?,updated_at=? WHERE id=?",
                (
                    body.schedule.model_dump_json(),
                    int(body.enabled),
                    upcoming,
                    body.settings.model_dump_json(),
                    date_,
                    row["id"],
                ),
            )
        routines.wake.set()
        saved = await self.row()
        assert saved is not None
        return cast(Routine, await routines.build(saved))

    async def chat(self) -> Chat:
        """The chat briefs go to: the one earlier briefs are in, or a new one."""
        before = await self.store.one(
            "SELECT chat_id FROM messages WHERE brief_json IS NOT NULL "
            "ORDER BY created_at DESC LIMIT 1"
        )
        if before and not await self.store.one(
            "SELECT id FROM routines WHERE chat_id=?", (before["chat_id"],)
        ):
            return await chats.chat(self.store, str(before["chat_id"]))
        from ..api.chats import create

        request = cast(Request, SimpleNamespace(app=self.app))
        chat = await create(ChatCreate(web_enabled=True), request)
        # Writing up what was gathered needs little thinking; Chat controls can change it.
        models = await self.app.state.registry.models()
        model = next(
            (
                m
                for m in models
                if (m.connection_id, m.model_id) == (chat.connection_id, chat.model_id)
            ),
            None,
        )
        params = dict(chat.params)
        if model and model.reasoning and "low" in model.reasoning.options:
            params["reasoning"] = "low"
        await self.store.execute(
            "UPDATE chats SET title=?,title_source='user',params_json=? WHERE id=?",
            (TITLE, json.dumps(params), chat.id),
        )
        return await chats.chat(self.store, chat.id)

    async def suggestion(self) -> str:
        """Where to start: the place they last asked the weather for. Topics are theirs to say:
        a chat's title makes a poor one, and one tap would send it to a search engine."""
        place = await self.store.one(
            "SELECT summary FROM tool_activity WHERE tool='weather' AND status='done' "
            "ORDER BY created_at DESC LIMIT 1"
        )
        return str(place["summary"]) if place else ""

    async def newest(self) -> dict[str, Any] | None:
        """The edition to show: the latest day's, and of that day's the last one made, unless
        it didn't work out and an earlier one did."""
        rows = await self.store.rows(
            "SELECT id,chat_id,status,brief_json FROM messages WHERE brief_json IS NOT NULL "
            "ORDER BY created_at DESC LIMIT 20"
        )
        days = [str(json.loads(str(row["brief_json"]))["day"]) for row in rows]
        editions = [row for row, day in zip(rows, days, strict=True) if day == max(days)]
        if not editions or editions[0]["status"] in ("complete", "streaming"):
            return editions[0] if editions else None
        return next((row for row in editions if row["status"] == "complete"), editions[0])

    async def state(self) -> Brief:
        row = await self.row()
        latest = await self.newest()
        edition = None
        if latest and (row is None or latest["chat_id"] == row["chat_id"]):
            message = await messages.message(self.store, str(latest["id"]))
            sources = await messages.sources(self.store, str(latest["chat_id"]))
            edition = BriefEdition(message=message, sources=sources.get(message.id, []))
        if row is None:
            return Brief(place=await self.suggestion(), topics=[], latest=edition)
        settings = BriefSettings.model_validate_json(str(row["brief_json"]))
        return Brief(
            routine=await self.app.state.routines.build(row),
            place=settings.place,
            topics=settings.topics,
            latest=edition,
        )

    async def seen(self) -> None:
        """Read, or closed on Home: it's shown as one line from now on."""
        row = await self.newest()
        if row:
            info = BriefInfo.model_validate_json(str(row["brief_json"]))
            info.seen_at = info.seen_at or now()
            await self.store.execute(
                "UPDATE messages SET brief_json=? WHERE id=?", (info.model_dump_json(), row["id"])
            )

    # Running ---------------------------------------------------------------------------

    async def send(self, row: dict[str, Any], moment: datetime) -> RunResponse:
        """Start today's brief as the next turn of its chat."""
        from ..api.chats import start_message

        chat = await chats.chat(self.store, str(row["chat_id"]))
        schedule = RoutineSchedule.model_validate_json(str(row["schedule_json"]))
        settings = BriefSettings.model_validate_json(str(row["brief_json"]))
        day = today(schedule, moment)
        info = BriefInfo(
            day=day.isoformat(),
            place=settings.place,
            topics=[BriefTopic(topic=topic) for topic in settings.topics],
        )
        request = cast(Request, SimpleNamespace(app=self.app))
        async with self.app.state.runs.chat_lock(chat.id):
            return await start_message(
                chat.id,
                Send(content=asked(day), parent_id=chat.current_leaf_id, web=True),
                request,
                brief=info,
            )

    async def told(self, chat_id: str, day: str) -> list[SearchResult]:
        """The stories earlier days' briefs cited. Making today's again may tell the same ones."""
        rows = await self.store.rows(
            "SELECT id,brief_json FROM messages WHERE chat_id=? AND brief_json IS NOT NULL "
            "AND status='complete' ORDER BY created_at DESC LIMIT 20",
            (chat_id,),
        )
        before = [r["id"] for r in rows if json.loads(str(r["brief_json"]))["day"] < day][:EARLIER]
        found: list[SearchResult] = []
        for identifier in before:
            for source in await self.store.rows(
                "SELECT url,title FROM message_sources WHERE message_id=? AND cited=1",
                (identifier,),
            ):
                found.append(SearchResult(url=str(source["url"]), title=str(source["title"])))
        return found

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
        """Gather, then one call to the model, then the brief's shape."""
        info = run.message.brief
        assert info is not None and self.app.state.runs.agent is not None
        request = ChatRequest(
            model.model_id,
            context.messages,
            params,
            model.context_length,
            params.get("reasoning"),
        )
        host = AgentRun(
            self.app.state.runs.agent,
            run,
            request,
            context,
            ["weather", "news"],
            values,
            step,
            slot,
        )
        topics = [topic.topic for topic in info.topics]
        slot.release()  # Other chats can use the model while the pages are read.
        try:
            weather, blocks = await self.gather(host, info, model)
        finally:
            await slot.acquire()
        await messages.save(self.store, run.message)
        await run.emit("brief.gathered", {"brief": info.model_dump()})
        found = any(topic.sources for topic in info.topics)
        if not found and not weather and any(t.problem != NOTHING for t in info.topics or [EMPTY]):
            raise AppError("brief_empty", "Couldn't reach the weather or the news just now.", 502)
        empty = {
            t.topic: "Nothing new." if t.problem == NOTHING else "Couldn't look this up just now."
            for t in info.topics
            if not t.sources
        }
        if not found:  # Nothing to write up: the host says so itself.
            text = shape(QUIET, topics, empty) if topics else ""
            if info.weather and not topics:
                text = forecast(info.weather)
            run.message.content = text
            await run.emit("text.delta", {"text": text})
            return
        when = date.fromisoformat(info.day)
        home = info.weather.place if info.weather else info.place
        material = (
            f'<brief day="{when:%A, %B} {when.day}, {when.year}"'
            + (f' place="{escape(clean(home), quote=True)}"' if home else "")
            + ">\n"
            + (f"<weather>\n{weather}\n</weather>\n" if weather else "")
            + "\n".join(blocks)
            + "\n</brief>\n\nWrite today's brief."
        )
        request.messages = [
            ProviderMessage("system", context.messages[0].content + "\n\n" + PROMPT),
            ProviderMessage("user", material),
        ]
        await step(request)
        run.message.content = shape(run.message.content, topics, empty)

    async def gather(
        self, host: AgentRun, info: BriefInfo, model: ModelInfo
    ) -> tuple[str, list[str]]:
        """The weather as text, and one block of numbered sources per topic. Fills in `info` and
        shows each part as a step while it happens."""
        gate = asyncio.Semaphore(AT_ONCE)
        deadline, started = monotonic() + GATHER_SECONDS, monotonic()
        told = await self.told(host.run.message.chat_id, info.day)
        window = model.context_length or 8192
        budget = min(TOPIC_TOKENS, int(0.45 * window / max(1, len(info.topics))))
        look = (
            await host.begin(
                ToolCall("", "weather", ""), "weather", "Checked the weather", info.place
            )
            if info.place
            else None
        )
        steps = [
            await host.begin(ToolCall("", "news", ""), "news", "Read the news", topic.topic)
            for topic in info.topics
        ]
        tasks: list[asyncio.Task[Any]] = []

        def start(work: Any) -> asyncio.Task[Any]:
            tasks.append(asyncio.create_task(work))
            return tasks[-1]

        sky = start(self.sky(host, info.place)) if look else None
        searches = [start(self.search(host, topic.topic, gate)) for topic in info.topics]
        weather = ""
        blocks: list[str] = []
        try:
            # Every search first: which outlet tells a story depends on all of them.
            picked: list[tuple[list[desk.Story], str]] = []
            for topic, search in zip(info.topics, searches, strict=True):
                results, problem = await self.within(search, deadline, ([], "Timed out"))
                stories = desk.stories(results, topic.topic, datetime.now(UTC), told)
                for story in stories:
                    told.extend(story.pages)  # Two topics never tell the same story.
                picked.append((stories, problem))
            reading = [
                start(self.read(host, topic.topic, stories, budget, deadline))
                for topic, (stories, _) in zip(info.topics, picked, strict=True)
            ]
            if sky and look:
                answers, problem = await self.within(sky, deadline, ([], "Timed out"))
                fetched = datetime.now().astimezone()
                if answers:
                    info.weather = live_weather.card(answers, fetched)
                    weather = live_weather.describe(answers, fetched)
                    outcome = Outcome("", detail=live_weather.summary(answers))
                else:
                    outcome = Outcome("", "failed", problem)
                await host.end(look, outcome, "read", info.place, started)
            for topic, step, (_, problem), read in zip(
                info.topics, steps, picked, reading, strict=True
            ):
                body = []
                for one in await self.within(read, deadline, []):
                    source = await host.issue(
                        one.page.url,
                        desk.headline(one.page.title),
                        one.outlet,
                        one.page.published_at,
                        "page" if one.opened else "snippet",
                        one.passages,
                    )
                    topic.sources.append(source.n)
                    block = source_block(source, one.passages)
                    # The user sees the words alone; the model is told how little they are.
                    body.append(block if one.opened else block.replace("\n\n", FRAGMENT, 1))
                count = len(topic.sources)
                topic.problem = "" if count else problem or NOTHING
                result = f"{count} {'story' if count == 1 else 'stories'}" if count else NOTHING
                outcome = (
                    Outcome("", "failed", problem)
                    if problem and not count
                    else Outcome("", detail=result, sources=list(topic.sources))
                )
                await host.end(step, outcome, "read", topic.topic, started)
                name = escape(clean(topic.topic), quote=True)
                text = "\n".join(body) or "No stories were found for this topic."
                blocks.append(f'<topic name="{name}">\n{text}\n</topic>')
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        return weather, blocks

    async def within(self, task: asyncio.Task[Any], deadline: float, otherwise: Any) -> Any:
        """A task's result, or `otherwise` when the time for gathering is up."""
        done, _ = await asyncio.wait({task}, timeout=max(0.1, deadline - monotonic()))
        return task.result() if done else otherwise

    async def sky(self, host: AgentRun, place: str) -> tuple[list[dict[str, Any]], str]:
        try:
            answers = await self.look(str(host.values.get("web.searxng_url") or ""), place)
        except (httpx.HTTPError, ValueError):
            return [], "No answer"
        return answers, "" if answers else "Place not found"

    async def search(
        self, host: AgentRun, topic: str, gate: asyncio.Semaphore
    ) -> tuple[list[SearchResult], str]:
        """Fresh results on a topic, and why there are none when the search itself failed."""
        async with gate:
            host.queries.append(topic)
            host.info.searches += 1
            results, errors = await self.find(host, topic)
        found = merge([results], host.values["web.blocked_domains"], per_site=4, limit=40)
        for name in dict.fromkeys(result.provider for result in found):
            if name and name not in host.providers:
                host.providers.append(name)
        return found, "Search didn't answer" if errors and not found else ""

    async def read(
        self, host: AgentRun, topic: str, stories: list[desk.Story], budget: int, deadline: float
    ) -> list[Read]:
        """Each story from the first page that opens, cut to the passages about it; the search
        result's own words when none does."""
        size = int(budget / max(1, len(stories)) / max(host.context.ratio, 0.05))

        async def one(story: desk.Story) -> Read:
            pages = [page for page in story.order() if not blocks_readers(page.url)]
            for page in pages[:TRIES]:
                left = min(READ_SECONDS, max(0.1, deadline - monotonic()))
                try:
                    async with asyncio.timeout(left):
                        text = await self.open(host, page.url)
                        passages = await asyncio.to_thread(chunk, page.url, text.text)
                except Exception as exc:  # noqa: BLE001 - another outlet does as well
                    note_refusal(page.url, exc)
                    continue
                chosen = best(passages, f"{topic} {page.title}", size)
                if chosen:
                    outlet = page.site_name or text.site_name or desk.host(page.url)
                    return Read(story, page, chosen, outlet, True)
            page = next((page for page in story.pages if desk.says(page)), story.pages[0])
            words = Passage(source_url=page.url, ord=0, text=desk.says(page) or page.title)
            return Read(story, page, [words], page.site_name or desk.host(page.url), False)

        return list(await asyncio.gather(*(one(story) for story in stories)))


def best(passages: list[Passage], about: str, size: int) -> list[Passage]:
    """The passages about a story, in the page's order, within `size` characters."""
    if not passages:
        return []
    chosen: list[Passage] = []
    used = 0
    for passage, _ in rank(passages, about, [passages[0].source_url]):
        if len(chosen) < 4 and used + len(passage.text) <= size:
            chosen.append(passage)
            used += len(passage.text) + 20
    if not chosen:
        chosen = [passages[0].model_copy(update={"text": passages[0].text[:size]})]
    return sorted(chosen, key=lambda passage: passage.ord)
