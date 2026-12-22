"""Deep research (SPEC §F20). The user's request becomes a plan they can change; each of its
questions is searched, read and noted; what's still missing is looked for; then the model
writes a report and checks it, sentence by sentence, against its sources.

The host decides what happens when and does the searching, reading and counting. The model has
one small job at a time, without tools, which a model that fits on a Mac does well. Searches
carry only the plan's words, never anything from the user's files or memory.
"""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from html import escape
from time import monotonic
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from fastapi import FastAPI

from ..agent.loop import AgentRun, Slot, Step, links
from ..agent.tools import (
    TOOLS,
    Outcome,
    blocks_readers,
    clean,
    note_refusal,
    shingles,
    source_block,
)
from ..db import messages
from ..errors import AppError
from ..providers.base import (
    ChatRequest,
    Finish,
    ProviderEvent,
    ProviderMessage,
    TextDelta,
    ToolCall,
)
from ..runs import titles
from ..runs.context import Context
from ..schemas import ModelInfo, Passage, ResearchInfo, ResearchQuestion, SearchResult, Source
from ..search import cache, citations
from ..search.chunk import chunk
from ..search.extract import Page
from ..search.merge import merge
from ..search.providers import Providers
from ..search.rank import rank, tokenize
from . import prompts, proof
from .plan import DEPTHS, Depth, Question, Waiting, parse

if TYPE_CHECKING:
    from ..runs.manager import Run

log = logging.getLogger(__name__)
PLAN_SECONDS = 15  # How long a plan waits for changes before it starts by itself.
HELD_SECONDS = 6 * 3600  # And while it's being changed.
READ_SECONDS = 15.0  # One page.
PAGE_TOKENS = 1500  # Of passages from one page.
FROM_ONE_SITE = 2  # Pages for one question, while other sites have some too.
AT_ONCE = 2  # Questions searched and read side by side; the model reads one at a time.
QUIET_SECONDS = 240.0  # One small job of the model.

StepFn = Callable[[ChatRequest], Awaitable[Step]]
Find = Callable[[AgentRun, str], Awaitable[tuple[list[SearchResult], list[str]]]]
Open = Callable[[AgentRun, str], Awaitable[Page]]


async def find(host: AgentRun, query: str) -> tuple[list[SearchResult], list[str]]:
    batches, errors = await Providers(host.store, host.values, host.fixtures).search([query], "any")
    return merge(batches, host.values["web.blocked_domains"], limit=12), errors


async def open_page(host: AgentRun, url: str) -> Page:
    """A page, from the Mac or, when it can't, through a reader service."""
    days = int(host.values["web.page_cache_days"])
    try:
        if blocks_readers(url):
            raise ValueError("HTTP 403")
        return await cache.read(host.store, url, days, host.fixtures, "any")
    except asyncio.CancelledError:
        raise
    except Exception:
        service = Providers(host.store, host.values, host.fixtures)
        if url not in host.found or not service.readers():
            raise
        page, _ = await service.read(url)
        await cache.remember(host.store, url, page, days)
        return page


@dataclass
class Found:
    """One question's work: what the model wrote about it, and from which pages."""

    question: Question
    shown: ResearchQuestion
    pages: dict[int, list[Passage]] = field(default_factory=dict)  # Source number to its part.
    notes: str = ""
    missing: str = ""


@dataclass
class Opened:
    """A page of this run. Questions share it: each takes the part that's about it."""

    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    page: Page | None = None
    passages: list[Passage] = field(default_factory=list)
    failed: bool = False


def now() -> datetime:
    return datetime.now(UTC)


def clipped(text: str, most: int) -> str:
    """At most this many characters, and no half words."""
    if len(text) <= most:
        return text
    return text[: most - 1].rsplit(" ", 1)[0].rstrip(" ,;:.–—-") + "…"


class Research:
    def __init__(self, app: FastAPI) -> None:
        self.app = app
        # Where pages come from. Tests put invented ones here.
        self.find: Find = find
        self.open: Open = open_page
        self.wait = PLAN_SECONDS

    async def refuse(self, chat_id: str, context: Context, values: dict[str, Any]) -> None:
        """What's private in a chat stays on the Mac: no research from one with a recording, a
        transcript that was read, or a form in it."""
        private = context.has_form or (
            values["transcription.block_web"]
            and (
                context.has_recording
                or await self.app.state.runs.agent.read_transcripts_before(chat_id)
            )
        )
        if private:
            raise AppError(
                "research_private",
                "This chat has a recording or a form in it, which stay on this Mac. Start the "
                "research in a new chat.",
                422,
            )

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
        await self.refuse(run.message.chat_id, context, values)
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
            ["web_search", "read_page"],
            values,
            step,
            slot,
        )
        await Job(self, run, model, host).work()


class Job:
    """One research run."""

    def __init__(self, service: Research, run: Run, model: ModelInfo, host: AgentRun) -> None:
        assert run.message.research is not None
        self.service, self.run, self.model, self.host = service, run, model, host
        self.info: ResearchInfo = run.message.research
        self.depth: Depth = DEPTHS[self.info.depth]
        self.gate = asyncio.Semaphore(AT_ONCE)
        self.opened: dict[str, Opened] = {}
        self.numbering = asyncio.Lock()  # Pages are read side by side, and numbered in turn.
        self.found: list[Found] = []
        self.problem = ""  # Why the last search came back empty.
        self.given = links(host.question)  # Pages linked in the request come first.
        self.window = model.context_length or 8192
        self.deadline = monotonic() + self.depth.seconds
        off = model.reasoning is not None and "off" in model.reasoning.options
        self.quick = "off" if off else host.request.reasoning
        low = model.reasoning is not None and "low" in model.reasoning.options
        self.careful = "low" if low else host.request.reasoning

    async def tell(self) -> None:
        """Show where it stands, and keep it."""
        await messages.save(self.host.store, self.run.message)
        await self.run.emit("research.updated", {"research": self.info.model_dump()})

    async def work(self) -> None:
        host, info = self.host, self.info
        planned = await self.plan()
        self.deadline = monotonic() + self.depth.seconds
        info.state, info.started_at = "looking", now().isoformat()
        await self.tell()
        await self.look(planned)
        for _ in range(self.depth.rounds):
            if self.over():
                break
            more = await self.gaps()
            if not more:
                break
            await self.look(more)
        for shown in info.questions:
            if shown.state != "done":
                shown.state = "skipped"
        if not any(f.pages for f in self.found):
            why = f" {self.problem}." if self.problem else ""
            raise AppError("research_empty", "Couldn't find or open any pages for this." + why, 502)
        if self.run.answer_now.is_set():
            host.info.answered_early = True
        await self.write()
        # Told with the finished message.
        info.state, info.finished_at = "done", now().isoformat()

    @property
    def last(self) -> str | None:
        """For the report and its check. The notes have done the thinking: with more of it
        the report takes twice as long, and says more but not better things. Its check finds
        nearly everything without, in a fifth of the time."""
        return self.careful if self.info.depth == "thorough" else self.quick

    def over(self) -> bool:
        return self.run.answer_now.is_set() or monotonic() > self.deadline

    # The model's small jobs -------------------------------------------------------------

    async def ask(
        self, system: str, user: str, reasoning: str | None, earlier: bool = False
    ) -> str:
        """One answer the user doesn't see. With `earlier`, the chat so far goes along."""
        context = self.host.context.messages
        history = context[1:-1] if earlier else []
        images = list(context[-1].images) if earlier else []
        request = ChatRequest(
            self.model.model_id,
            [ProviderMessage("system", system), *history, ProviderMessage("user", user, images)],
            self.host.request.params,
            self.model.context_length,
            reasoning,
        )
        return await self.quiet(request)

    async def quiet(self, request: ChatRequest) -> str:
        adapter = await self.service.app.state.registry.adapter(self.model.connection_id)
        stream: AsyncGenerator[ProviderEvent, None] = adapter.stream(request)
        text = ""
        self.host.info.model_calls += 1
        try:
            async with asyncio.timeout(QUIET_SECONDS + request.characters() / 1200):
                async for event in stream:
                    if isinstance(event, TextDelta):
                        text += event.text
                    elif isinstance(event, Finish) and event.reason == "error":
                        raise AppError("provider_error", event.detail or "provider_error", 502)
        except TimeoutError:
            raise AppError("provider_timeout", "The model took too long.", 504) from None
        finally:
            await stream.aclose()
        return text

    # Planning -----------------------------------------------------------------------------

    async def plan(self) -> list[Question]:
        info, run = self.info, self.run
        if not info.questions:
            system = self.host.context.messages[0].content + "\n\n"
            most = self.depth.questions
            text = await self.ask(
                system + prompts.PLAN.format(least=min(3, most), most=most),
                self.host.context.messages[-1].content,
                self.careful,
                earlier=True,
            )
            info.title, planned = parse(text, most)
            if not planned:  # A model that plans in its own way: the request is the question.
                planned = [Question(self.host.question[:300] or "What was asked")]
        else:
            planned = [Question(q.text, [q.text[:200]]) for q in info.questions]
        info.title = info.title or planned[0].text
        if await titles.wanted(self.host.store, run, self.host.values):
            await titles.name(self.host.store, run, titles.plain_title(info.title))
        info.questions = [ResearchQuestion(text=q.text) for q in planned]
        # A task that runs by itself has no one to ask.
        if run.routine or not self.service.wait:
            return planned
        run.plan = waits = Waiting()
        info.state = "planned"
        info.starts_at = (now() + timedelta(seconds=self.service.wait)).isoformat()
        await self.tell()
        self.host.slot.release()  # Other chats can use the model until the first notes.
        try:
            until = monotonic() + self.service.wait
            while not waits.start:
                waits.changed.clear()
                try:
                    async with asyncio.timeout(max(0.05, until - monotonic())):
                        await waits.changed.wait()
                except TimeoutError:
                    if waits.held:  # Opened for changes and left: not something to start.
                        raise AppError(
                            "research_waited", "The plan waited too long to be started.", 408
                        ) from None
                    break
                if waits.held:
                    until, info.starts_at = monotonic() + HELD_SECONDS, None
                    await self.tell()
        finally:
            run.plan = None
        if waits.depth:
            info.depth = waits.depth
            self.depth = DEPTHS[info.depth]
        if waits.questions:
            known = {q.text: q for q in planned}
            planned = [known.get(text) or Question(text, [text[:200]]) for text in waits.questions]
        info.questions = [ResearchQuestion(text=q.text) for q in planned]
        info.starts_at = None
        return planned

    async def gaps(self) -> list[Question]:
        """What to look into next, or nothing when the notes are enough."""
        self.info.state = "checking"
        await self.tell()
        notes = "\n\n".join(
            f"Question: {f.question.text}\n{f.notes or 'Nothing found.'}"
            + (f"\nStill missing: {f.missing}" if f.missing else "")
            for f in self.found
        )
        try:
            text = await self.ask(
                prompts.GAPS.format(most=self.depth.extra),
                f"Request: {self.host.question}\n\n{notes}",
                self.careful,
            )
        except AppError as exc:  # The report can do without.
            log.warning("research gaps failed: %s", exc.code)
            return []
        _, more = parse(text, self.depth.extra)
        asked = {frozenset(tokenize(f.question.text)) for f in self.found}
        more = [q for q in more if frozenset(tokenize(q.text)) not in asked]
        start = len(self.info.questions)
        self.info.questions += [ResearchQuestion(text=q.text, added=True) for q in more]
        self.info.state = "looking"
        await self.tell()
        return more if len(self.info.questions) > start else []

    # Looking ------------------------------------------------------------------------------

    async def look(self, questions: list[Question]) -> None:
        """Search and read for every question, two at a time, and note each when it's in."""
        shown = self.info.questions[-len(questions) :]
        work = [Found(question, seen) for question, seen in zip(questions, shown, strict=True)]
        tasks = {asyncio.create_task(self.gather(found)): found for found in work}
        waiter: asyncio.Task[Any] = asyncio.create_task(self.run.answer_now.wait())
        self.host.slot.release()  # Other chats can use the model while pages are read.
        try:
            left = set(tasks)
            while left and not self.over():
                wait: set[asyncio.Task[Any]] = {*left, waiter}
                await asyncio.wait(
                    wait,
                    timeout=max(0.1, self.deadline - monotonic()),
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in [t for t in tasks if t in left and t.done()]:
                    if self.over():
                        break
                    left.remove(task)
                    task.result()
                    if tasks[task].pages:
                        await self.host.slot.acquire()
                        try:
                            await self.note(tasks[task])
                        finally:
                            self.host.slot.release()
                    else:
                        tasks[task].shown.finding = "Nothing found."
                        tasks[task].shown.state = "done"
                    await self.tell()
        finally:
            for task in (*tasks, waiter):
                task.cancel()
            await asyncio.gather(*tasks, waiter, return_exceptions=True)
            for step in self.host.info.steps:
                if step.status == "running":
                    step.status = "skipped"
        # Pages that are in count, noted or not, in the plan's order.
        self.found += [f for f in work if f.pages or f.shown.state == "done"]
        # Not when it was stopped: that would wait for whoever has the model now.
        if self.host.slot.semaphore.locked():
            await self.run.emit("run.queued", {"position": 1})
        await self.host.slot.acquire()

    def allowed(self, query: str) -> bool:
        """Search words may not repeat the user's files or memory."""
        host = self.host
        return not (shingles(query) & host.private or shingles(query, 5) & host.remembered)

    async def gather(self, found: Found) -> None:
        """One question's pages: its searches, then the best results that open."""
        async with self.gate:
            given, self.given = self.given, []
            found.shown.state = "searching"
            await self.tell()
            batches = []
            queries = [q for q in found.question.queries if self.allowed(q)]
            for query in queries[: self.depth.searches]:
                batches.append(await self.search(query))
            results = [SearchResult(url=url, title="") for url in given]
            results += self.order(found.question, batches)
            found.shown.state = "reading"
            await self.tell()
            want, at = self.depth.pages + len(given), 0
            while len(found.pages) < want and at < min(len(results), 3 * want):
                batch = results[at : at + want - len(found.pages)]
                at += len(batch)
                await asyncio.gather(*(self.read(found, result) for result in batch))

    async def search(self, query: str) -> list[SearchResult]:
        host, clock = self.host, monotonic()
        step = await host.begin(
            ToolCall("", "web_search", ""), "search", TOOLS["web_search"].label, query
        )
        host.info.searches += 1
        self.info.searches += 1
        host.queries.append(query)
        try:
            results, errors = await self.service.find(host, query)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - another search does as well
            log.info("research search failed: %s", type(exc).__name__)
            results, errors = [], ["The search failed"]
        if not results and errors:
            self.problem = errors[-1].rstrip(".")
        for result in results:
            host.allowed.add(result.url)
            host.found.add(result.url)
            if result.provider and result.provider not in host.providers:
                host.providers.append(result.provider)
        outcome = (
            Outcome("", detail=f"{len(results)} results")
            if results
            else Outcome("", "failed", "; ".join(errors)[:160] or "No results")
        )
        await host.end(step, outcome, "read", query, clock)
        return results

    def order(self, question: Question, batches: list[list[SearchResult]]) -> list[SearchResult]:
        """Every search's results as one list: pages the engines agree on and that are about
        the question first, and new ones before those another question has read."""
        words = frozenset(tokenize(question.text + " " + " ".join(question.queries)))
        readers = Providers(self.host.store, self.host.values, self.host.fixtures).readers()
        merged = merge(batches, self.host.values["web.blocked_domains"], limit=30)
        scored: list[tuple[float, int, SearchResult]] = []
        for place, result in enumerate(merged):
            if blocks_readers(result.url) and not readers:
                continue
            about = len(words & frozenset(tokenize(f"{result.title} {result.snippet}")))
            score = (0.5 + min(1.0, about / 6)) / (4 + place)
            if result.url in self.opened:
                score *= 0.6
            scored.append((-score, place, result))
        seen: Counter[str] = Counter()
        first: list[SearchResult] = []
        later: list[SearchResult] = []
        for _, _, result in sorted(scored, key=lambda item: item[:2]):
            host = urlsplit(result.url).hostname or ""
            seen[host] += 1
            (first if seen[host] <= FROM_ONE_SITE else later).append(result)
        return first + later

    async def read(self, found: Found, result: SearchResult) -> None:
        """One page, cut to what it says about the question."""
        opened = self.opened.setdefault(result.url, Opened())
        async with opened.lock:  # Two questions that want the same page open it once.
            if opened.page is None and not opened.failed:
                await self.fetch(opened, result)
        if opened.page is None:
            return
        chosen = self.best(
            opened.passages, f"{found.question.text} {' '.join(found.question.queries)}"
        )
        if chosen:
            source = await self.number(result, opened.page, chosen)
            found.pages[source.n] = chosen
            found.shown.pages = len(found.pages)
            found.shown.sources = sorted(found.pages)
            self.info.pages = len(self.host.read)
            await self.tell()

    async def fetch(self, opened: Opened, result: SearchResult) -> None:
        host, clock = self.host, monotonic()
        step = await host.begin(
            ToolCall("", "read_page", ""), "read", TOOLS["read_page"].label, result.url
        )
        host.info.reads += 1
        outcome = Outcome("", "failed", "Couldn't read the page")
        try:
            async with asyncio.timeout(READ_SECONDS):
                page = await self.service.open(host, result.url)
                opened.passages = await asyncio.to_thread(chunk, result.url, page.text)
            if opened.passages:
                opened.page = page
                source = await self.number(result, page, [])
                outcome = Outcome("", detail=source.site_name, sources=[source.n])
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - another page does as well
            outcome = Outcome("", "failed", note_refusal(result.url, exc))
        opened.failed = opened.page is None
        await host.end(step, outcome, "read", result.url, clock)

    async def number(self, result: SearchResult, page: Page, chosen: list[Passage]) -> Source:
        """The page's source number, with this part of its text kept beside it."""
        domain = urlsplit(result.url).hostname or ""
        title = page.title if page.title and page.title != domain else ""
        self.host.read.add(result.url)
        async with self.numbering:
            return await self.host.issue(
                result.url,
                title or result.title,
                page.site_name or result.site_name or domain,
                page.published_at or result.published_at,
                "page",
                chosen,
            )

    def best(self, passages: list[Passage], about: str) -> list[Passage]:
        """The passages of a page about the question, in the page's order."""
        if not passages:
            return []
        size = self.characters(min(PAGE_TOKENS, 0.5 * self.window / self.depth.pages))
        chosen: list[Passage] = []
        used = 0
        for passage, _ in rank(passages, about, [passages[0].source_url]):
            if used + len(passage.text) <= size:
                chosen.append(passage)
                used += len(passage.text) + 20
            if len(chosen) == 8:
                break
        if not chosen:
            chosen = [passages[0].model_copy(update={"text": passages[0].text[:size]})]
        return sorted(chosen, key=lambda passage: passage.ord)

    async def note(self, found: Found) -> None:
        """What the pages say about one question, as facts with their sources."""
        found.shown.state = "noting"
        await self.tell()
        by_number = self.host.by_number
        blocks = "\n".join(source_block(by_number[n], part) for n, part in found.pages.items())
        text = ""
        try:
            text = await self.ask(
                prompts.NOTES, f"Question: {found.question.text}\n\n{blocks}", self.quick
            )
        except AppError as exc:  # Its pages go to the report as they are.
            log.warning("research notes failed: %s", exc.code)
        found.shown.state = "done"
        if not text.strip():
            return
        text = citations.normalize(text, len(by_number))
        numbers = set(found.pages)
        facts, main = [], ""
        for line in text.splitlines():
            bare = line.strip().strip("*").strip()
            if bare.upper().startswith("MAIN:"):
                main = proof.CITE.sub("", bare[5:]).strip(" *")
            elif bare.upper().startswith("MISSING:"):
                missing = bare[8:].strip(" *.")
                found.missing = "" if missing.casefold() in ("nothing", "none", "") else missing
            elif (
                bare.startswith(("-", "•"))
                and {int(n) for n in proof.CITE.findall(bare)} <= numbers
                and proof.CITE.search(bare)
            ):
                facts.append("- " + bare.lstrip("-• ").strip())
        found.notes = "\n".join(([main] if main else []) + facts)
        said = main or (proof.CITE.sub("", facts[0][2:]).strip() if facts else "Nothing found.")
        found.shown.finding = clipped(said, 240)

    # Writing ------------------------------------------------------------------------------

    def material(self) -> str:
        """The notes, then the pages they rest on, once each: as many as fit the model."""
        notes: list[str] = []
        parts: dict[int, list[Passage]] = {}
        weight: Counter[int] = Counter()
        for found in self.found:
            cites = [int(n) for n in proof.CITE.findall(found.notes)]
            weight.update(cites)
            for n, chosen in found.pages.items():
                # Every page of a question nobody could note.
                if n in cites or not cites:
                    have = parts.setdefault(n, [])
                    have += [p for p in chosen if p not in have]
            gap = f"\nNot found: {found.missing}" if found.missing else ""
            notes.append(
                f'<notes question="{escape(clean(found.question.text), quote=True)}">\n'
                f"{found.notes or 'Nothing found.' if not found.pages else found.notes}{gap}\n"
                "</notes>"
            )
        room = self.characters(self.room()) - sum(map(len, notes))
        blocks: dict[int, str] = {}
        for n in sorted(parts, key=lambda n: (-weight[n], n)):
            block = source_block(
                self.host.by_number[n], sorted(parts[n], key=lambda passage: passage.ord)
            )
            if len(block) <= room:
                blocks[n] = block
                room -= len(block)
        return "\n".join((*notes, "<pages>", *(blocks[n] for n in sorted(blocks)), "</pages>"))

    def characters(self, tokens: float) -> int:
        return int(tokens / max(self.host.context.ratio, 0.05))

    def room(self) -> float:
        """Tokens left for the notes and pages, beside the chat, the report and its check."""
        writing = min(9000.0, 0.35 * self.window)
        return max(0.2 * self.window, 0.95 * self.window - self.host.context.used_tokens - writing)

    async def write(self) -> None:
        host, info = self.host, self.info
        info.state = "writing"
        await self.tell()
        *before, last = host.context.messages[1:]
        system = host.context.messages[0].content + "\n\n"
        request = ChatRequest(
            self.model.model_id,
            [
                ProviderMessage("system", system + prompts.REPORT.format(words=self.depth.words)),
                *before,
                ProviderMessage(
                    "user",
                    f"{last.content}\n\n<research title="
                    f'"{escape(clean(info.title), quote=True)}">\n{self.material()}\n</research>'
                    "\n\nWrite the report.",
                    list(last.images),
                ),
            ],
            host.request.params,
            self.model.context_length,
            self.last,
        )
        host.info.model_calls += 1
        await host.step(request)
        await self.check(request)

    async def check(self, request: ChatRequest) -> None:
        """The report, sentence by sentence, against its sources. It goes on in the same
        conversation, so the model has the pages at hand and reads only the new words."""
        info, message = self.info, self.run.message
        known = self.host.by_number
        message.content, _ = citations.normalize_between(message.content, len(known), [])
        claims = proof.claims(message.content, known)
        if not claims or self.run.answer_now.is_set():
            return
        info.state, info.checked = "proving", len(claims)
        await self.tell()
        follow = ChatRequest(
            request.model_id,
            [
                *request.messages,
                ProviderMessage("assistant", message.content),
                ProviderMessage("user", prompts.CHECK.format(claims=proof.listed(claims))),
            ],
            request.params,
            request.context_length,
            self.last,
        )
        try:
            answer = await self.quiet(follow)
        except AppError as exc:
            log.warning("research check failed: %s", exc.code)
            info.checked = 0
            return
        message.content, info.corrected = proof.corrected(
            message.content, claims, answer, set(known)
        )
