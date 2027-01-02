"""The agent loop: the model calls host tools step by step and writes the answer in the
same conversation. Text from every step streams into the answer as usual; tool steps
are shown inline, kept with the message and written to the Activity log.

Each step is one native /api/chat call with tools. The loop stops when the model calls
no tools, at a budget (steps, searches, reads, time, 70% of the context), or when the
user presses Answer now; then one closing call without tools writes the answer.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from html import escape
from time import monotonic
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from pydantic import ValidationError

from ..browser import hint as browser_hint
from ..browser import sites as browser_sites
from ..db import activity, messages
from ..db.connections import now
from ..edits.asking import Tables
from ..edits.service import PLAIN, Edits
from ..errors import AppError
from ..files.service import suffix
from ..forms.service import Forms
from ..library.privacy import guard
from ..meetings.index import Index
from ..projects import lookup
from ..projects.along import resting
from ..providers.base import ChatRequest, ProviderMessage, ToolCall
from ..runs import earlier
from ..schemas import (
    AgentInfo,
    AgentStep,
    AgentThought,
    Chat,
    ErrorDetail,
    Message,
    ModelInfo,
    Passage,
    Source,
    WebInfo,
)
from ..search import cache, citations
from ..search.extract import Page
from ..search.fixtures import Fixtures
from ..search.merge import canonical
from . import kept, prompt
from .outcome import Outcome
from .remarks import small_talk
from .tools import (
    CRAFT_TOOLS,
    EDIT_TOOLS,
    FILE_TOOLS,
    FORM_TOOLS,
    NUMBER,
    ORDER,
    PAGE_SECONDS,
    PAGE_TOOLS,
    PROJECT_TOOLS,
    SEEING_TOOLS,
    TABLE_TOOLS,
    TOOLS,
    TRANSCRIPT_TOOLS,
    WEB_TOOLS,
    WORDS,
    blocks_readers,
    private_text,
    shingles,
)

if TYPE_CHECKING:
    from ..browser.page import PageRead
    from ..browser.session import Browser
    from ..library.ingest import Library
    from ..runs.context import Context
    from ..runs.manager import Run, RunManager
    from ..transcribe.jobs import TranscriptionManager

# A question about the page in Aether's browser: only then are its page tools offered.
PAGE_WORDS = re.compile(r"\b(page|form|site|website|browser|fill|field|fields)\b", re.I)
MOMENTS = 40  # Passages of a recording that stay with an answer about it.
LOOKS_UP = {"search", "read", "library", "project", "transcript"}  # Kinds of tools.
PAGES_AHEAD = 3  # Results that are fetched before the model asks for one, in a talk.


@dataclass(frozen=True)
class Budgets:
    steps: int = 8
    searches: int = 4
    reads: int = 6
    calculations: int = 8
    library: int = 3
    project: int = 8
    transcripts: int = 8
    memory: int = 3
    forms: int = 3  # Drafts per answer; reading a form's fields doesn't count.
    seconds: float = 180
    context: float = 0.7
    calls_per_step: int = 6

    def of(self, tool: str | None, spoken: bool = False) -> Budgets:
        """A question about his recordings may go through a month of them. In a talk he waits in
        silence: two searches and three pages took sixteen seconds, one of each takes four."""
        if tool == "recordings":
            return replace(self, steps=14, transcripts=20, seconds=360)
        if spoken:
            return replace(self, steps=6, searches=2, reads=1, library=2, transcripts=4)
        return self


@dataclass
class Step:
    """What one model call produced."""

    calls: list[ToolCall] = field(default_factory=list)
    text: str = ""
    thinking: str = ""


StepFn = Callable[[ChatRequest], Awaitable[Step]]


class Slot:
    """The connection's generation slot, released while tools run."""

    def __init__(self, semaphore: asyncio.Semaphore) -> None:
        self.semaphore = semaphore
        self.held = False

    async def acquire(self) -> None:
        await self.semaphore.acquire()
        self.held = True

    def release(self) -> None:
        if self.held:
            self.held = False
            self.semaphore.release()


# What gives the same when it's asked again a moment later; a page in the browser may not.
LASTING = {"search", "read", "calculate", "library", "transcript", "project", "weather"}
SAME_CALLS = 3  # Made again so often, it has to answer.
USER_LINKS = re.compile(r"https?://[^\s<>\"'`]+")
FILE_BLOCKS = re.compile(r"<(file|transcript|image_text)\b[^>]*>.*?</\1>\n?", re.S | re.I)


def links(text: str) -> list[str]:
    """The web addresses in a text the user typed, each once."""
    found: dict[str, None] = {}
    for link in USER_LINKS.findall(text):
        try:
            url = canonical(link.rstrip(".,;:)]}"))
        except (ValueError, UnicodeError):
            continue
        if url:
            found[url] = None
    return list(found)


class Agent:
    def __init__(
        self, manager: RunManager, fixtures: Fixtures, budgets: Budgets | None = None
    ) -> None:
        self.manager, self.store, self.fixtures = manager, manager.store, fixtures
        self.budgets = budgets or Budgets()
        self.library: Library | None = None  # Set once the Library service has started.
        self.transcription: TranscriptionManager | None = None  # Read-only: transcripts.
        self.forms: Forms = Forms(manager.data_dir)  # main.py shares the app's own.
        self.edits: Edits | None = None  # Drafted changes to files, once main.py has them.
        self.recordings = Index(manager.store, None)  # What was said; main.py shares the app's.
        self.browser: Browser | None = None  # Aether's own browser, once main.py starts it.

    async def page_ready(
        self, model: ModelInfo, values: dict[str, Any], question: str
    ) -> list[str]:
        """The browser's tools that fit this question, for a model on this Mac: all three
        when the user typed an address on a listed site, the page tools when Aether's
        browser already has a listed page open, else none."""
        if not values.get("browser.enabled") or not values.get("browser.sites"):
            return []
        if self.browser is None or not PAGE_WORDS.search(question):
            return []
        try:
            await guard(self.store, model.connection_id, {"library.requires_local": True})
        except AppError:
            return []
        listed = browser_sites.parse(values["browser.sites"])
        sees = bool(model.vision)
        offered = [n for n in PAGE_TOOLS if sees or n not in SEEING_TOOLS]
        if any(browser_sites.allowed(u, listed) for u in browser_hint.addresses(question)):
            return offered
        if self.browser.running:
            return [name for name in offered if name != "open_page"]
        return []

    async def transcripts_ready(self, model: ModelInfo, values: dict[str, Any]) -> bool:
        """Transcripts are private: only for a model on this Mac, and only when one is ready."""
        if not values.get("agent.transcripts", True):
            return False
        try:
            await guard(self.store, model.connection_id, {"library.requires_local": True})
        except AppError:
            return False
        row = await self.store.one(
            "SELECT attachment_id FROM transcripts WHERE status='ready' LIMIT 1"
        )
        return row is not None

    async def read_transcripts_before(self, chat_id: str, message_id: str = "") -> bool:
        """Whether an earlier answer in this chat read what was said in a recording."""
        return any(read for _, read in await kept.looked(self.store, chat_id, message_id))

    async def project_ready(self, model: ModelInfo, context: Context, chat_id: str) -> list[str]:
        """The project's tools: for its long files, and for its other chats, which only a
        model on this Mac may read."""
        project = context.project
        names = list(FILE_TOOLS) if project.longer else []
        if project.id and await lookup.others(self.store, project.id, chat_id):
            try:
                await guard(self.store, model.connection_id, {"library.requires_local": True})
                names.append("search_chats")
            except AppError:
                pass
        return names

    async def library_ready(self, model: ModelInfo, values: dict[str, Any]) -> bool:
        """The Library tool needs ready files, an embedding model and, by default, a model
        running on this Mac: Library text never goes to a remote model."""
        if not values.get("agent.library", True) or not values.get("library.embedding"):
            return False
        if self.library is None or not self.library.available:
            return False
        try:
            await guard(self.store, model.connection_id, values)
        except AppError:
            return False
        row = await self.store.one(
            "SELECT id FROM library_documents WHERE status='ready' AND shared=1 LIMIT 1"
        )
        return row is not None

    def offer(
        self,
        model: ModelInfo,
        chat: Chat,
        context: Context,
        values: dict[str, Any],
        force_web: bool,
        library: bool = False,
        transcripts: bool = False,
        memory: bool = False,
        page: list[str] | None = None,
        project: list[str] | None = None,
    ) -> list[str]:
        """Which tools this answer may use. Empty means today's single-shot path."""
        if not values.get("agent.enabled", True) or not model.tools or not model.chat_capable:
            return []
        web = chat.web_enabled or force_web
        editing = self.editing(model, context)
        if context.has_recording:
            # Nothing said in a recording goes to the web. The notes made from it, and files
            # beside it, can be changed; where the web is allowed, that keeps its own path.
            blocked = values.get("transcription.block_web", True) or not web
            return [name for name in ORDER if name in editing] if blocked else []
        if chat.library_enabled:  # Library chats keep their own pipeline.
            return []
        if (
            not web
            and not library
            and not transcripts
            and not memory
            and not context.has_form
            and not context.maybe_form
            and not editing
            and not page
            and not project
        ):
            return []
        names = set(WEB_TOOLS if web else ["calculate", "current_time"])
        # Live weather goes through SearXNG's weather engines, so it needs SearXNG on.
        if (
            web
            and values.get("web.searxng_url")
            and "searxng" in values.get("web.provider_order", [])
        ):
            names.add("weather")
        if library:
            names.add("library_search")
        if transcripts:
            names.update(TRANSCRIPT_TOOLS)
        if memory:
            names.add("remember")
        if context.has_form or context.maybe_form:
            names.update(FORM_TOOLS)
        names |= editing
        if page:
            names.update(page)
        if project:
            names.update(project)
        return [name for name in ORDER if name in names]

    def editing(self, model: ModelInfo, context: Context) -> set[str]:
        """The tools for the files that are here."""
        if not context.files or self.edits is None:
            return set()
        kinds = {file.kind for file in context.files if self.edits.can(file.kind)}
        names = {"open_file"} if kinds - {"image", "pdf"} else set()
        names |= {"query_table", "edit_cells", "edit_sheet"} if "sheet" in kinds else set()
        names |= {"edit_file"} if kinds - {"sheet", "image", "pdf"} else set()
        names |= {"look_at_file", "edit_pdf"} if "pdf" in kinds else set()
        if "image" in kinds and model.vision:  # Without seeing it there's nothing to aim at.
            names |= {"look_at_file", "edit_picture"}
            names |= {"edit_pdf"} if self.edits.can("pdf") else set()
        return names

    async def __call__(
        self,
        run: Run,
        request: ChatRequest,
        context: Context,
        names: list[str],
        values: dict[str, Any],
        step: StepFn,
        slot: Slot,
        force_web: bool = False,
        sees: bool = False,
    ) -> None:
        state = AgentRun(self, run, request, context, names, values, step, slot, sees)
        for said, _ in await kept.looked(self.store, run.message.chat_id, run.message.id):
            state.kept.take(said, read=False)
        await state.loop(force_web)

    async def finalize(self, run: Run) -> None:
        """Check citations against the numbers this answer issued; drop unused snippets."""
        if not run.message.agent:
            return
        rows = await self.store.rows(
            "SELECT n FROM message_sources WHERE message_id=? "
            "UNION ALL SELECT n FROM message_library_sources WHERE message_id=?",
            (run.message.id, run.message.id),
        )
        if not rows:
            return
        highest = max(int(row["n"]) for row in rows)
        marks: list[AgentStep | AgentThought] = [
            *run.message.agent.steps,
            *run.message.agent.thoughts,
        ]
        size = len(run.message.content)
        run.message.content, moved = citations.normalize_between(
            run.message.content, highest, [mark.offset for mark in marks]
        )
        for mark in marks:
            mark.offset = moved[min(max(0, mark.offset), size)]
        ids = citations.cited(run.message.content)
        await self.store.batch(
            [
                (
                    f"UPDATE {table} SET cited=1 WHERE message_id=? AND n=?",
                    (run.message.id, n),
                )
                for n in ids
                for table in ("message_sources", "message_library_sources")
            ]
            + [
                (
                    "DELETE FROM message_sources WHERE message_id=? AND kind='snippet' AND cited=0",
                    (run.message.id,),
                )
            ]
        )
        if run.message.agent.recordings:
            await self.settle(run.message)
        remaining = await self.store.one(
            "SELECT count(*) AS n FROM message_sources WHERE message_id=?", (run.message.id,)
        )
        if run.message.web:
            run.message.web.source_count = int(remaining["n"]) if remaining else 0
            if not ids and run.message.status == "complete":
                run.message.web.notice = ErrorDetail(code="uncited", message="")

    async def settle(self, message: Message) -> None:
        """A recording may have been read from start to end: what stays with the answer is what
        its sentences rest on, and a little of one that was only looked into."""
        found = (await messages.sources(self.store, message.chat_id, [message.id])).get(
            message.id, []
        )
        for source in found:
            if source.kind != "recording":
                continue
            kept = resting(message.content, source, MOMENTS) if source.cited else source
            passages = kept.passages if source.cited else kept.passages[:2]
            if len(passages) < len(source.passages):
                await self.store.execute(
                    "UPDATE message_library_sources SET passages_json=? WHERE message_id=? AND n=?",
                    (json.dumps([p.model_dump() for p in passages]), message.id, source.n),
                )


def repeats(early: str, final: str) -> bool:
    """Whether a text says again what an earlier one said: most of its words and numbers."""
    telling = [w for w in WORDS.findall(early.casefold()) if len(w) > 3 or w.isdigit()]
    after = WORDS.findall(final.casefold())
    if len(telling) < 10 or len(after) < 0.6 * len(telling):
        return False
    known = set(after)
    return sum(word in known for word in telling) >= 0.7 * len(telling)


class AgentRun:
    """State for one agent answer."""

    def __init__(
        self,
        agent: Agent,
        run: Run,
        request: ChatRequest,
        context: Context,
        names: list[str],
        values: dict[str, Any],
        step: StepFn,
        slot: Slot,
        sees: bool = False,
    ) -> None:
        self.agent, self.run, self.request, self.context = agent, run, request, context
        self.sees = sees  # Whether the model is given pictures.
        self.store, self.fixtures = agent.store, agent.fixtures
        self.budgets = agent.budgets.of(run.tool, run.spoken)
        self.names, self.values, self.step, self.slot = names, values, step, slot
        self.info = AgentInfo(tools=names)
        run.message.agent = self.info
        # Web and Library sources share one numbering; it goes on from the ones that earlier
        # answers gave this one (runs/earlier.py), which are saved once they're used.
        self.by_number: dict[int, Source] = {s.n: s for s in run.earlier}
        own = ("document", "recording")
        self.by_url = {s.url: s for s in run.earlier if s.kind not in own}
        self.by_document = {s.document_id or s.title: s for s in run.earlier if s.kind in own}
        self.unsaved = set(self.by_number)
        self.freshness: dict[str, str] = {}
        self.read: set[str] = set()
        self.failed: dict[str, str] = {}
        self.queries: list[str] = []
        self.providers: list[str] = []
        self.sources_changed = False
        self.kept = kept.Kept()  # Words from recordings, which no web search may hold.
        # Once a form is read, this answer's web tools close: its contents stay on the Mac.
        self.form_read = False
        self.pictures: list[bytes] = []  # From the last tool, for its result message.
        self.form_fields: dict[str, list[Any]] = {}
        # The files (and sheets) it has seen with their lines or cells numbered.
        self.opened: set[tuple[str, str]] = set()
        # The pictures and PDFs it has seen: since which of its calls, and whether steps of that
        # call moved what's in them.
        self.looked: dict[str, tuple[int, bool]] = {}
        # The spreadsheets that were asked last, in a database (agent/table_tools.py).
        self.tables: dict[str, Tables] = {}
        self.page: PageRead | None = None  # The last read of the browser's page.
        self.private = private_text(self)
        latest = next((m for m in reversed(request.messages) if m.role == "user"), None)
        self.question = FILE_BLOCKS.sub("", latest.content).strip() if latest else ""
        # Beside files that can be changed or asked, each result ends with what the user asked: a
        # small model loses sight of it now and then, and asks what it's to do.
        beside = {*EDIT_TOOLS, *TABLE_TOOLS, *CRAFT_TOOLS} & set(names)
        short = self.question if 0 < len(self.question) < 500 else ""
        self.reminder = f"\nThe user asked: {short}" if beside and short else ""
        # 5-word runs of the user's memory, minus what they asked just now: a search may
        # use the question's words, never facts the question didn't bring up.
        self.remembered: set[tuple[str, ...]] = set().union(
            *(shingles(fact, 5) for fact in context.memory)
        ) - shingles(self.question, 5)
        self.allowed: set[str] = set()
        # Addresses a search service returned in this answer. Only these may go to a reader
        # service when the Mac can't read them; links the user typed are read directly only.
        self.found: set[str] = set()
        # Calls that were answered, and how often one of them was made once more.
        self.asked: set[tuple[str, str]] = set()
        self.asked_again = 0
        # In a talk: pages it may want to read, on their way while it thinks about that.
        self.coming: dict[str, asyncio.Task[Page]] = {}
        # Only the user's own words authorize links, never files, tool results or answers.
        for message in request.messages:
            if message.role == "user":
                self.allowed.update(links(FILE_BLOCKS.sub("", message.content)))

    # Sources -------------------------------------------------------------------------

    async def issue(
        self,
        url: str,
        title: str,
        site: str,
        published: str | None,
        kind: str,
        passages: list[Passage],
    ) -> Source:
        """Number a URL the first time a tool returns it. Numbers never change."""
        existing = self.by_url.get(url)
        if existing:
            await self.take(existing)
            if kind == "page":
                if existing.kind == "snippet":
                    existing.passages = list(passages)
                else:
                    existing.passages += [p for p in passages if p not in existing.passages]
                existing.kind = "page"
                existing.title = title or existing.title
                existing.site_name = site or existing.site_name
                existing.published_at = published or existing.published_at
                await self.store.execute(
                    "UPDATE message_sources SET title=?,site_name=?,published_at=?,kind=?,"
                    "passages_json=? WHERE message_id=? AND n=?",
                    (
                        existing.title,
                        existing.site_name,
                        existing.published_at,
                        "page",
                        json.dumps([p.model_dump() for p in existing.passages]),
                        self.run.message.id,
                        existing.n,
                    ),
                )
                self.sources_changed = True
            return existing
        domain = urlsplit(url).hostname or ""
        source = Source(
            n=len(self.by_number) + 1,
            url=url,
            title=title or domain or url,
            site_name=site or domain,
            domain=domain,
            published_at=published,
            fetched_at=now(),
            kind="page" if kind == "page" else "snippet",
            passages=list(passages),
        )
        await self.store.execute(
            "INSERT INTO message_sources VALUES (?,?,?,?,?,?,?,?,0)",
            (
                self.run.message.id,
                source.n,
                url,
                source.title,
                source.site_name,
                source.published_at,
                source.kind,
                json.dumps([p.model_dump() for p in source.passages]),
            ),
        )
        self.by_url[url] = source
        self.by_number[source.n] = source
        self.sources_changed = True
        return source

    async def take(self, source: Source) -> None:
        """One of an earlier answer's sources that this one's tools came to as well."""
        if source.n in self.unsaved:
            self.unsaved.discard(source.n)
            await earlier.save(self.store, self.run.message, source, False)

    async def issue_document(self, found: Source) -> Source:
        """Number a Library file, or a recording, the first time a search returns it; later
        searches add passages to the same number."""
        key = found.document_id or found.title
        existing = self.by_document.get(key)
        if existing:
            await self.take(existing)
            existing.passages += [p for p in found.passages if p not in existing.passages]
            if existing.kind == "recording":  # Read bit by bit, it's still one conversation.
                existing.passages.sort(key=lambda p: p.ord)
            starts = [v for v in (existing.page_start, found.page_start) if v is not None]
            ends = [v for v in (existing.page_end, found.page_end) if v is not None]
            existing.page_start = min(starts) if starts else None
            existing.page_end = max(ends) if ends else None
            await self.store.execute(
                "UPDATE message_library_sources SET page_start=?,page_end=?,passages_json=? "
                "WHERE message_id=? AND n=?",
                (
                    existing.page_start,
                    existing.page_end,
                    json.dumps([p.model_dump() for p in existing.passages]),
                    self.run.message.id,
                    existing.n,
                ),
            )
            self.sources_changed = True
            return existing
        source = found.model_copy(
            update={"n": len(self.by_number) + 1, "cited": False, "passages": list(found.passages)}
        )
        await earlier.save(self.store, self.run.message, source, False)
        self.by_document[key] = source
        self.by_number[source.n] = source
        self.sources_changed = True
        return source

    async def read_ahead(self, urls: list[str], freshness: str) -> None:
        """Fetches the first few results, so that the one it picks is here already. Only the
        Mac itself reads them, as it would then; no reader service is asked."""
        days = int(self.values["web.page_cache_days"])
        for url in [url for url in urls if not blocks_readers(url)][:PAGES_AHEAD]:
            if url not in self.coming:
                work = cache.read(self.store, url, days, self.fixtures, freshness)
                self.coming[url] = asyncio.create_task(self.soon(work), name="page-ahead")

    @staticmethod
    async def soon(work: Awaitable[Page]) -> Page:
        async with asyncio.timeout(PAGE_SECONDS):
            return await work

    async def let_go(self) -> None:
        """Pages nobody asked for."""
        for task in self.coming.values():
            task.cancel()
        await asyncio.gather(*self.coming.values(), return_exceptions=True)
        self.coming.clear()

    # Loop ----------------------------------------------------------------------------

    def tokens(self, loop: ChatRequest) -> int:
        return int(loop.characters() * self.context.ratio) + sum(
            800 * len(m.images) + 4 for m in loop.messages
        )

    async def loop(self, force_web: bool) -> None:
        started = monotonic()
        deadline = started + self.budgets.seconds
        loop = ChatRequest(
            self.request.model_id,
            [
                ProviderMessage(m.role, m.content, list(m.images), m.tool_calls, m.tool_name)
                for m in self.request.messages
            ],
            self.request.params,
            self.request.context_length,
            self.request.reasoning,
            tools=[TOOLS[name].schema() for name in self.names],
        )
        sourced = prompt.EARLIER in loop.messages[0].content
        loop.messages[0].content += "\n\n" + prompt.build(self.names, sourced)
        written = next((file for file in self.context.files if file.written), None)
        if written and written.kind == "sheet" and "edit_sheet" in self.names:
            loop.messages[0].content += "\n" + prompt.WORKBOOK.format(name=written.name)
        elif written and "edit_file" in self.names:
            loop.messages[0].content += "\n" + prompt.DOCUMENT.format(name=written.name)
        plain = any(suffix(file.name) in PLAIN for file in self.context.files)
        if plain and "edit_sheet" in self.names:
            loop.messages[0].content += "\n" + prompt.CSV
        if "edit_picture" in self.names:
            for mine, its in zip(loop.messages, self.request.messages, strict=True):
                mine.content = prompt.named(its.names) + mine.content
        if force_web:
            loop.messages[0].content += "\n" + prompt.SEARCH_FIRST
        if self.run.tool == "recordings":
            loop.messages[0].content += "\n" + prompt.RECORDINGS_FIRST
        window = self.request.context_length or 8192
        closing = False
        try:
            for index in range(self.budgets.steps):
                if self.run.answer_now.is_set():
                    self.info.answered_early = True
                    closing = True
                    break
                if self.tokens(loop) > self.budgets.context * window:
                    self.info.limit_reached = "context"
                    closing = True
                    break
                if monotonic() > deadline:
                    self.info.limit_reached = "time"
                    closing = True
                    break
                self.info.model_calls += 1
                result = await self.step(loop)
                if not result.calls:
                    self.say_once()
                    return
                loop.messages.append(
                    ProviderMessage(
                        "assistant",
                        result.text,
                        tool_calls=[
                            {"function": {"name": c.name, "arguments": parsed(c.arguments)}}
                            for c in result.calls
                        ],
                        thinking=result.thinking or None,
                    )
                )
                left = self.budgets.steps - index - 1
                self.slot.release()
                try:
                    for number, call in enumerate(result.calls):
                        if number >= self.budgets.calls_per_step:
                            text = "Skipped: too many calls in one step."
                        elif self.run.answer_now.is_set():
                            text = await self.skip(call, "Skipped: the user asked for the answer.")
                        else:
                            text = await self.execute(call, deadline, left)
                        # A picture of the page goes with its tool result (a model that sees).
                        pictures, self.pictures = self.pictures, []
                        loop.messages.append(
                            ProviderMessage("tool", text, pictures, tool_name=call.name)
                        )
                finally:
                    await self.slot.acquire()
                closing = True
                if self.asked_again >= SAME_CALLS:
                    break
            else:
                self.info.limit_reached = "steps"
            if self.run.answer_now.is_set():
                self.info.answered_early = True
            if closing:
                await self.close(loop)
        finally:
            await self.let_go()
            self.info.loop_ms = (monotonic() - started) * 1000
            if self.run.message.web:
                self.run.message.web.timings["agent"] = self.info.loop_ms
            await messages.save(self.store, self.run.message)

    def say_once(self) -> None:
        """An answer that was begun before a tool call and written again in full after it is
        kept once, the second time, which has what the tool found."""
        message, tools = self.run.message, [step.offset for step in self.info.steps if step.tool]
        if not tools:
            return
        last = max(tools)
        first = max((offset for offset in tools if offset < last), default=0)
        if not repeats(message.content[first:last], message.content[last:]):
            return
        rest = message.content[last:]
        message.content = message.content[:first] + (rest if first else rest.lstrip())
        marks: list[AgentStep | AgentThought] = [*self.info.steps, *self.info.thoughts]
        for mark in marks:
            if mark.offset > first:
                mark.offset = max(first, mark.offset - (last - first))

    async def close(self, loop: ChatRequest) -> None:
        """One call without tools: the model writes the answer from what it has."""
        if self.info.limit_reached:
            labels = {
                "steps": "Reached the step limit",
                "searches": "Reached the search limit",
                "reads": "Reached the page limit",
                "time": "Reached the time limit",
                "context": "Reached the context limit",
            }
            await self.note("limit", labels[self.info.limit_reached])
        elif self.info.answered_early:
            await self.note("note", "Answering now")
        if loop.messages[-1].role == "tool":
            loop.messages[-1].content += "\n" + prompt.FINAL
        loop.tools = None
        self.info.model_calls += 1
        await self.step(loop)
        self.say_once()

    async def note(self, kind: str, label: str) -> None:
        step = AgentStep(
            tool="",
            kind="limit" if kind == "limit" else "note",
            label=label,
            status="done",
            offset=len(self.run.message.content),
        )
        self.info.steps.append(step)
        await messages.save(self.store, self.run.message)
        await self.run.emit(
            "tool.finished", {"index": len(self.info.steps) - 1, "step": step.model_dump()}
        )

    def footer(self, left: int) -> str:
        b = self.budgets
        used = []
        if "web_search" in self.names:
            used.append(f"{self.info.searches} of {b.searches} searches")
            used.append(f"{self.info.reads} of {b.reads} page reads")
        if "library_search" in self.names:
            used.append(f"{self.info.library_searches} of {b.library} Library searches")
        if any(name in self.names for name in PROJECT_TOOLS):
            used.append(f"{self.info.project_calls} of {b.project} looks in the project")
        if "read_transcript" in self.names:
            used.append(f"{self.info.transcript_calls} of {b.transcripts} recording look-ups")
        spent = f"Budget used: {', '.join(used)}. " if used else ""
        return f"{spent}Steps left: {left}."

    def wrap(self, name: str, outcome: Outcome, left: int) -> str:
        return (
            f'<tool_result tool="{escape(name[:60], quote=True)}" untrusted="true">\n'
            + outcome.text
            + "\n</tool_result>\n"
            + self.footer(left)
            + self.reminder
        )

    async def begin(self, call: ToolCall, kind: str, label: str, detail: str = "") -> AgentStep:
        step = AgentStep(
            tool=call.name[:60],
            kind=kind,  # type: ignore[arg-type]
            label=label,
            detail=detail[:200],
            offset=len(self.run.message.content),
        )
        self.info.steps.append(step)
        index = len(self.info.steps) - 1  # Before anything else can add one.
        await messages.save(self.store, self.run.message)
        await self.run.emit("tool.started", {"index": index, "step": step.model_dump()})
        return step

    async def end(
        self, step: AgentStep, outcome: Outcome, tier: str, summary: str, clock: float
    ) -> None:
        step.status = (
            "done"
            if outcome.status == "done"
            else "skipped"
            if outcome.status == "skipped"
            else "failed"
        )
        step.ms = (monotonic() - clock) * 1000
        step.sources = outcome.sources
        step.result = outcome.detail[:200]
        step.code = outcome.code[:4000]
        if self.queries or self.read:
            web = self.run.message.web or WebInfo(status="used")
            web.queries = list(self.queries)
            web.providers = list(self.providers)
            web.source_count = sum(s.n not in self.unsaved for s in self.by_url.values())
            self.run.message.web = web
        await messages.save(self.store, self.run.message)
        index = next(i for i, other in enumerate(self.info.steps) if other is step)
        data: dict[str, Any] = {"index": index, "step": step.model_dump()}
        if self.sources_changed:
            whole = {file.n for file in self.run.files}  # Their text would come along each time.
            data["sources"] = [
                (
                    source.model_copy(update={"passages": []}) if source.n in whole else source
                ).model_dump()
                for _, source in sorted(self.by_number.items())
            ]
            self.sources_changed = False
        await self.run.emit("tool.finished", data)
        await activity.record(
            self.store,
            self.run.message.id,
            step.tool or "invalid",
            tier,
            summary,
            outcome.status,
            outcome.detail or None,
            step.ms,
        )

    async def skip(self, call: ToolCall, text: str) -> str:
        tool = TOOLS.get(call.name)
        step = await self.begin(
            call, tool.kind if tool else "invalid", tool.label if tool else "Skipped a tool"
        )
        await self.end(
            step, Outcome(text, "skipped", "Skipped"), "read", call.name[:60], monotonic()
        )
        return text

    def shown(self, tool_kind: str, summary: str) -> str:
        """Show a page by its address even when the model asked for it by number."""
        number = NUMBER.match(summary) if tool_kind == "read" else None
        issued = self.by_number.get(int(number[1])) if number else None
        return issued.url if issued else summary

    async def execute(self, call: ToolCall, deadline: float, left: int) -> str:
        clock = monotonic()
        tool = TOOLS.get(call.name) if call.name in self.names else None
        if tool is None:
            self.info.invalid_calls += 1
            name = call.name[:60] or "(no name)"
            step = await self.begin(call, "invalid", "Invalid tool call", name)
            outcome = Outcome("Invalid call: that tool isn't available.", "failed", "Unknown tool")
            await self.end(step, outcome, "read", name, clock)
            return self.wrap(call.name, outcome, left)
        try:
            args = tool.arguments.model_validate_json(call.arguments or "{}")
        except ValidationError as exc:
            self.info.invalid_calls += 1
            errors = exc.errors()
            where = ".".join(str(part) for part in errors[0]["loc"]) if errors else ""
            reason = (where + ": " if where else "") + (errors[0]["msg"] if errors else "invalid")
            step = await self.begin(call, "invalid", tool.label, call.arguments[:200])
            outcome = Outcome(f"Invalid arguments ({reason[:160]}).", "failed", "Invalid arguments")
            await self.end(step, outcome, tool.tier, call.arguments[:200], clock)
            return self.wrap(call.name, outcome, left)
        if tool.kind in LOOKS_UP and not self.run.tool and small_talk(self.question):
            # Nothing was done, so nothing is shown.
            nothing = "Refused: the user is only making small talk. Answer them, without tools."
            return self.wrap(call.name, Outcome(nothing, "refused"), left)
        asked = (call.name, args.model_dump_json())
        if asked in self.asked:
            # It has the result already. Told so it mostly goes on; if not, it's to answer.
            self.asked_again += 1
            same = (
                "Refused: you made this same call before. Its result is above: use it, or answer."
            )
            return self.wrap(call.name, Outcome(same, "refused"), left)
        summary = self.shown(tool.kind, tool.summary(args))[:200]
        step = await self.begin(call, tool.kind, tool.label, summary)
        limit = {
            "search": ("searches", self.info.searches, self.budgets.searches),
            "read": ("reads", self.info.reads, self.budgets.reads),
            "calculate": (None, self.info.calculations, self.budgets.calculations),
            "library": (None, self.info.library_searches, self.budgets.library),
            "project": (None, self.info.project_calls, self.budgets.project),
            "transcript": (None, self.info.transcript_calls, self.budgets.transcripts),
            "form": (
                None,
                sum(1 for s in self.info.steps if s.tool == "fill_form" and s.status == "done"),
                self.budgets.forms,
            ),
            "memory": (
                None,
                sum(1 for s in self.info.steps if s.kind == "memory" and s.status == "done"),
                self.budgets.memory,
            ),
        }.get(tool.kind)
        if limit and limit[1] >= limit[2]:
            if limit[0]:
                self.info.limit_reached = limit[0]  # type: ignore[assignment]
            outcome = Outcome(
                "Refused: the budget for this tool is used up. Answer with what you have.",
                "refused",
                "Budget used up",
            )
        else:
            outcome = await self.race(tool.run(self, args), deadline)
        if outcome.status == "done" and tool.kind in LASTING:
            self.asked.add(asked)
        if outcome.label:
            step.detail = summary = outcome.label[:200]
        self.pictures = list(outcome.images)
        await self.end(step, outcome, tool.tier, summary, clock)
        return self.wrap(call.name, outcome, left)

    async def race(self, work: Awaitable[Outcome], deadline: float) -> Outcome:
        """Run a tool until it finishes, the user presses Answer now, or time runs out."""
        task = asyncio.ensure_future(work)
        waiter = asyncio.ensure_future(self.run.answer_now.wait())
        try:
            done, _ = await asyncio.wait(
                {task, waiter},
                timeout=max(1.0, deadline - monotonic()),
                return_when=asyncio.FIRST_COMPLETED,
            )
            if task in done:
                try:
                    return task.result()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    # Never pass exception text from untrusted pages to the model or UI.
                    return Outcome(
                        "The tool failed. Continue with what you have.", "failed", "Tool failed"
                    )
            if waiter in done:
                return Outcome("Skipped: the user asked for the answer.", "skipped", "Skipped")
            self.info.limit_reached = "time"
            return Outcome("Timed out. Answer with what you have.", "failed", "Timed out")
        finally:
            for pending in (task, waiter):
                if not pending.done():
                    pending.cancel()
            await asyncio.gather(task, waiter, return_exceptions=True)


def parsed(arguments: str) -> Any:
    try:
        return json.loads(arguments)
    except ValueError:
        return arguments
