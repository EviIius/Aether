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
from dataclasses import dataclass, field
from html import escape
from time import monotonic
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from pydantic import ValidationError

from ..db import activity, messages
from ..db.connections import now
from ..providers.base import ChatRequest, ProviderMessage, ToolCall
from ..schemas import (
    AgentInfo,
    AgentStep,
    Chat,
    ErrorDetail,
    ModelInfo,
    Passage,
    Source,
    WebInfo,
)
from ..search import citations
from ..search.fixtures import Fixtures
from ..search.merge import canonical
from . import prompt
from .tools import NUMBER, TOOLS, WEB_TOOLS, Outcome, private_text

if TYPE_CHECKING:
    from ..runs.context import Context
    from ..runs.manager import Run, RunManager


@dataclass(frozen=True)
class Budgets:
    steps: int = 8
    searches: int = 4
    reads: int = 6
    calculations: int = 8
    seconds: float = 180
    context: float = 0.7
    calls_per_step: int = 6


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


USER_LINKS = re.compile(r"https?://[^\s<>\"'`]+")
FILE_BLOCKS = re.compile(r"<(file|transcript)\b[^>]*>.*?</\1>\n?", re.S | re.I)


class Agent:
    def __init__(
        self, manager: RunManager, fixtures: Fixtures, budgets: Budgets | None = None
    ) -> None:
        self.manager, self.store, self.fixtures = manager, manager.store, fixtures
        self.budgets = budgets or Budgets()

    def offer(
        self,
        model: ModelInfo,
        chat: Chat,
        context: Context,
        values: dict[str, Any],
        force_web: bool,
    ) -> list[str]:
        """Which tools this answer may use. Empty means today's single-shot path."""
        if not values.get("agent.enabled", True) or not model.tools or not model.chat_capable:
            return []
        # Recording chats keep their unchanged path; Library keeps its own pipeline for now.
        if context.has_recording or chat.library_enabled:
            return []
        if not (chat.web_enabled or force_web):
            return []
        return list(WEB_TOOLS)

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
    ) -> None:
        state = AgentRun(self, run, request, context, names, values, step, slot)
        await state.loop(force_web)

    async def finalize(self, run: Run) -> None:
        """Check citations against the numbers this answer issued; drop unused snippets."""
        if not run.message.agent:
            return
        rows = await self.store.rows(
            "SELECT n,kind FROM message_sources WHERE message_id=?", (run.message.id,)
        )
        if not rows:
            return
        highest = max(int(row["n"]) for row in rows)
        run.message.content = citations.normalize(run.message.content, highest)
        ids = citations.cited(run.message.content)
        await self.store.batch(
            [
                (
                    "UPDATE message_sources SET cited=1 WHERE message_id=? AND n=?",
                    (run.message.id, n),
                )
                for n in ids
            ]
            + [
                (
                    "DELETE FROM message_sources WHERE message_id=? AND kind='snippet' AND cited=0",
                    (run.message.id,),
                )
            ]
        )
        remaining = await self.store.one(
            "SELECT count(*) AS n FROM message_sources WHERE message_id=?", (run.message.id,)
        )
        if run.message.web:
            run.message.web.source_count = int(remaining["n"]) if remaining else 0
            if not ids and run.message.status == "complete":
                run.message.web.notice = ErrorDetail(code="uncited", message="")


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
    ) -> None:
        self.agent, self.run, self.request, self.context = agent, run, request, context
        self.store, self.fixtures, self.budgets = agent.store, agent.fixtures, agent.budgets
        self.names, self.values, self.step, self.slot = names, values, step, slot
        self.info = AgentInfo(tools=names)
        run.message.agent = self.info
        self.by_url: dict[str, Source] = {}
        self.by_number: dict[int, Source] = {}
        self.freshness: dict[str, str] = {}
        self.read: set[str] = set()
        self.failed: dict[str, str] = {}
        self.queries: list[str] = []
        self.providers: list[str] = []
        self.sources_changed = False
        self.private = private_text(self)
        latest = next((m for m in reversed(request.messages) if m.role == "user"), None)
        self.question = FILE_BLOCKS.sub("", latest.content).strip() if latest else ""
        self.allowed: set[str] = set()
        # Only the user's own words authorize links, never files, tool results or answers.
        for message in request.messages:
            if message.role != "user":
                continue
            for link in USER_LINKS.findall(FILE_BLOCKS.sub("", message.content)):
                try:
                    url = canonical(link.rstrip(".,;:)]}"))
                except (ValueError, UnicodeError):
                    continue
                if url:
                    self.allowed.add(url)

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
            n=len(self.by_url) + 1,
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

    # Loop ----------------------------------------------------------------------------

    def tokens(self, loop: ChatRequest) -> int:
        return sum(
            int(len(m.content) * self.context.ratio) + 800 * len(m.images) + 4
            for m in loop.messages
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
        loop.messages[0].content += "\n\n" + prompt.PROMPT
        if force_web:
            loop.messages[0].content += "\n" + prompt.SEARCH_FIRST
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
                        loop.messages.append(ProviderMessage("tool", text, tool_name=call.name))
                finally:
                    await self.slot.acquire()
                closing = True
            else:
                self.info.limit_reached = "steps"
            if self.run.answer_now.is_set():
                self.info.answered_early = True
            if closing:
                await self.close(loop)
        finally:
            self.info.loop_ms = (monotonic() - started) * 1000
            if self.run.message.web:
                self.run.message.web.timings["agent"] = self.info.loop_ms
            await messages.save(self.store, self.run.message)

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
        return (
            f"Budget used: {self.info.searches} of {b.searches} searches, "
            f"{self.info.reads} of {b.reads} page reads. Steps left: {left}."
        )

    def wrap(self, name: str, outcome: Outcome, left: int) -> str:
        return (
            f'<tool_result tool="{escape(name[:60], quote=True)}" untrusted="true">\n'
            + outcome.text
            + "\n</tool_result>\n"
            + self.footer(left)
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
        await messages.save(self.store, self.run.message)
        await self.run.emit(
            "tool.started", {"index": len(self.info.steps) - 1, "step": step.model_dump()}
        )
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
        if self.queries or self.read:
            web = self.run.message.web or WebInfo(status="used")
            web.queries = list(self.queries)
            web.providers = list(self.providers)
            web.source_count = len(self.by_url)
            self.run.message.web = web
        await messages.save(self.store, self.run.message)
        data: dict[str, Any] = {"index": self.info.steps.index(step), "step": step.model_dump()}
        if self.sources_changed:
            data["sources"] = [s.model_dump() for s in self.by_url.values()]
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
        summary = self.shown(tool.kind, tool.summary(args))[:200]
        step = await self.begin(call, tool.kind, tool.label, summary)
        limit = {
            "search": ("searches", self.info.searches, self.budgets.searches),
            "read": ("reads", self.info.reads, self.budgets.reads),
            "calculate": (None, self.info.calculations, self.budgets.calculations),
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
