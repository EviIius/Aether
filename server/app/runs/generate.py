"""Answer generation; search is a single hook before the provider stream, or the agent
loop runs provider steps with tools. Both use `step()` to stream into the message."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncGenerator, Awaitable
from dataclasses import replace
from time import monotonic
from typing import TYPE_CHECKING, Any

from .. import memory
from ..agent import prompt as agent_prompt
from ..agent.loop import Slot, Step
from ..browser import hint as browser_hint
from ..browser import sites as browser_sites
from ..db import chats, messages, settings
from ..errors import AppError
from ..office import (
    days,
    docx,
    intent,
    naming,
    outline,
    owners,
    reading,
    spoken,
    template,
    terms,
)
from ..office.markdown import first_heading, parse
from ..providers.base import (
    ChatRequest,
    Finish,
    ProviderEvent,
    ProviderMessage,
    ReasoningDelta,
    TextDelta,
    Timing,
    ToolCall,
    Usage,
)
from ..schemas import (
    AgentInfo,
    AgentStep,
    AgentThought,
    AnswerDocument,
    Chat,
    ErrorDetail,
    ModelInfo,
    Source,
    Stats,
    WebInfo,
)
from ..speech import talk
from . import ahead, circles, earlier
from .context import Context, learned

if TYPE_CHECKING:
    from .manager import Run, RunManager

log = logging.getLogger(__name__)


async def names_and_terms(manager: RunManager, connection_id: str, source: str) -> str:
    """The user's names and terms that this source mentions, for a model on this Mac only:
    the list is the user's own data and never goes to a remote model."""
    text = str((await settings.get(manager.store))["notes.terms"] or "")
    if not text.strip():
        return ""
    from ..library.privacy import local

    if not await local(manager.store, connection_id):
        return ""
    found = terms.for_source(text, source)
    return "\n\n" + found if found else ""


# A file picked by name comes whatever the words ask for.
NAMED_FILES: dict[str, list[intent.Kind]] = {
    "word": ["docx"],
    "excel": ["xlsx"],
    "powerpoint": ["pptx"],
}
OWNER_CHECK_SECONDS = 300  # At low thinking the check takes about a minute.
OWNER_CHECK_REASONING = "low"
NAME_SECONDS = 20
FIGURE_BUDGET_WORDS = 1500  # About ten minutes of speech.
BROUGHT = re.compile(r"<(?:transcript|file) name=")
PASTED = 150  # Words of a message that brings its own text to write notes on.


async def reply_to(adapter: Any, request: ChatRequest) -> str:
    """What the model says to one more request, outside the chat."""
    reply = ""
    stream = adapter.stream(request)
    try:
        async for event in stream:
            if isinstance(event, TextDelta):
                reply += event.text
            elif isinstance(event, Finish) and event.reason == "error":
                raise event.error()
    finally:
        await stream.aclose()
    return reply


async def check_owners(
    manager: RunManager,
    adapter: Any,
    model: ModelInfo,
    params: dict[str, Any],
    source: str,
    draft: str,
) -> str:
    """One more call to the same model, asking only who owns each action item, at low
    thinking where the model offers it: higher levels found the same owners but sometimes
    deliberated for over ten minutes (SPEC §F14)."""
    system = owners.CHECK + await names_and_terms(manager, model.connection_id, source)
    low = model.reasoning is not None and OWNER_CHECK_REASONING in model.reasoning.options
    request = ChatRequest(
        model.model_id,
        [
            ProviderMessage("system", system),
            ProviderMessage("user", owners.ASK.format(source=source, draft=draft)),
        ],
        params,
        model.context_length,
        OWNER_CHECK_REASONING if low else params.get("reasoning"),
    )
    return await reply_to(adapter, request)


async def named(
    run: Run, adapter: Any, model: ModelInfo, context: Context, notes: bool
) -> AnswerDocument:
    """What the answer's files are called (office/naming.py). For notes, the model puts their
    subject in a few words, and the day is the one of their recording."""
    blocks = parse(run.message.content)
    title = first_heading(blocks)
    name, subject = naming.meeting(title) if notes else (naming.short(title), "")
    if label := naming.label(subject):
        name = naming.about(name, label)
    elif subject:
        request = ChatRequest(
            model.model_id,
            [ProviderMessage("user", naming.ASK + subject)],
            {"temperature": 0, "max_tokens": 24},
            model.context_length,
            "off",
        )
        try:
            said = await asyncio.wait_for(reply_to(adapter, request), NAME_SECONDS)
            name = naming.about(name, said)
        except Exception:  # noqa: BLE001 - the meeting's own name does as well.
            log.warning("naming the notes failed", exc_info=True)
    recorded = next(iter(context.recordings), None)
    day = recorded.at.date() if recorded else days.dated(blocks) if notes else None
    day = day or naming.local(run.message.created_at).date()
    return AnswerDocument(name=naming.stem(name, day, notes), notes=notes)


async def read_closely(run: Run, call: Awaitable[Step], recorded: bool) -> str:
    """The reading before the notes, as a step of the answer with what it thought and found.
    "Answer now" ends it early, and the notes are written from the source alone."""
    done = AgentStep(
        tool="read_closely",
        kind="transcript",
        label="Read it closely",
        detail="recording" if recorded else "transcript",
    )
    info = run.message.agent = AgentInfo(steps=[done], model_calls=1)
    await run.emit("tool.started", {"index": 0, "step": done.model_dump()})
    began = monotonic()
    task = asyncio.ensure_future(call)
    waiter = asyncio.ensure_future(run.answer_now.wait())
    try:
        await asyncio.wait({task, waiter}, return_when=asyncio.FIRST_COMPLETED)
        if task.done():
            done.status = "done"
            return task.result().text
        done.status, info.answered_early = "skipped", True
        return ""
    except asyncio.CancelledError:
        done.status = "skipped"
        raise
    except Exception:
        done.status = "failed"
        raise
    finally:
        for one in (task, waiter):
            one.cancel()
        await asyncio.gather(task, waiter, return_exceptions=True)
        done.ms = (monotonic() - began) * 1000
        await run.emit("tool.finished", {"index": 0, "step": done.model_dump()})


async def finish_notes(
    manager: RunManager,
    run: Run,
    adapter: Any,
    model: ModelInfo,
    params: dict[str, Any],
    source: str,
    read: bool,
) -> None:
    """Notes put back into the template's shape, then, for a model on this Mac, their action
    owners checked against the source, unless that was `read` closely before they were written.
    Either step failing leaves the notes as written."""
    words = len(source.split())
    # The figure budget follows a recording's length. A short message asking for notes is no
    # recording, so it keeps every figure the model drew.
    budget = intent.shape(words)["flows"] if words >= FIGURE_BUDGET_WORDS else None
    draft = template.repair(run.message.content, budget)
    from ..library.privacy import local

    if not read and owners.rows(draft) and await local(manager.store, model.connection_id):
        started = monotonic()
        try:
            raw = await asyncio.wait_for(
                check_owners(manager, adapter, model, params, source, draft),
                OWNER_CHECK_SECONDS,
            )
            draft, changed = owners.apply(draft, raw)
            log.info(
                "owner check: %d of %d suggested changes applied in %.0f s",
                changed,
                len(owners.parse(raw)),
                monotonic() - started,
            )
        except Exception:  # noqa: BLE001 - the notes as written stand; the check is a second look.
            log.warning("owner check failed after %.0f s", monotonic() - started, exc_info=True)
    if draft != run.message.content and run.message.agent:
        # The notes were put back in shape: what led to them shows above, not in between.
        for step in run.message.agent.steps:
            step.offset = 0
        for thought in run.message.agent.thoughts:
            thought.offset = 0
    run.message.content = draft


def source_of(context: Context) -> tuple[str, bool]:
    """What notes are written from: the message as sent, or the last one before it that brought
    a transcript or a file, when this one didn't; and whether it did."""
    said = [m.content for m in context.messages if m.role == "user"]
    if not said:
        return "", False
    if BROUGHT.search(said[-1]) or len(said[-1].split()) >= PASTED:
        return said[-1], True
    return next((one for one in reversed(said) if BROUGHT.search(one)), said[-1]), False


def retell(context: Context, labelled: bool, looks: bool) -> None:
    """The project's part of the system prompt, for how this answer finds its sources."""
    first, project = context.messages[0], context.project
    if project.name and first.role == "system":
        first.content = first.content.replace(project.told(), project.told(labelled, looks), 1)


def unread(file: Source) -> Source:
    """A project's file for the app while the answer is written: its name, without the text."""
    return file.model_copy(update={"passages": []})


def where_named(chat: Chat, tool: str | None) -> Chat:
    """The chat's own switches, or for one answer the place its message named."""
    if tool == "library":
        return chat.model_copy(update={"library_enabled": True, "web_enabled": False})
    if tool in ("search", "recordings"):
        return chat.model_copy(update={"library_enabled": False})
    return chat


async def generate(
    manager: RunManager,
    run: Run,
    model: ModelInfo,
    context: Context,
    params: dict[str, Any],
    force_web: bool,
) -> None:
    started = monotonic()
    first: float | None = None
    reasoning_started: float | None = None
    last_delta = started
    last_flush = started
    generated_ms = 0.0
    stats = Stats(
        context_length=model.context_length or 8192,
        dropped_message_count=context.dropped,
        params=params,
    )
    run.message.stats = stats
    conn = model.connection_id
    connection = await manager.store.one(
        "SELECT max_concurrent FROM connections WHERE id=?", (conn,)
    )
    limit = int(str(connection["max_concurrent"])) if connection else 1
    idle = not any(
        other.id != run.id
        and not other.closed
        and other.message.model
        and other.message.model.connection_id == conn
        for other in manager.runs.values()
    )
    if conn not in manager.semaphores or (idle and manager.limits.get(conn) != limit):
        manager.semaphores[conn] = asyncio.Semaphore(limit)
        manager.limits[conn] = limit
    semaphore = manager.semaphores[conn]
    slot = Slot(semaphore)
    queued = False
    stream: AsyncGenerator[ProviderEvent, None] | None = None

    def crowded(adapter: Any) -> bool:
        """Whether it has to wait for another answer. What's read ahead makes way for it, or
        is its own beginning."""
        return bool(adapter.capacity and adapter.capacity.busy and not manager.ahead.now)

    async def step(adapter: Any, request: ChatRequest, aside: bool = False) -> Step:
        """One provider call, streamed into the message. Returns any tool calls. What's said
        `aside` leads up to the answer, and goes with the thinking."""
        nonlocal stream, first, reasoning_started, last_delta, last_flush, generated_ms
        if run.ahead:
            await manager.ahead.read(adapter, request)
            raise ahead.Read
        manager.ahead.make_way(request)
        if run.spoken and not aside:
            request = replace(request, messages=talk.aloud(request.messages))
        result = Step()
        # Agent steps continue one answer: keep their text and thinking apart.
        text_gap = "\n\n" if run.message.content.strip() else ""
        thought_gap = "\n\n" if (run.message.reasoning or "").strip() else ""
        agent, thought, thought_since = run.message.agent, None, started

        async def thought_over(at: float) -> None:
            """Note how long this stretch of thinking took."""
            nonlocal thought
            if agent is None or thought is None:
                return
            thought.ms = (at - thought_since) * 1000
            data = {"index": agent.thoughts.index(thought), "thought": thought.model_dump()}
            thought = None
            await run.emit("thought.finished", data)

        rules = (talk.BEGINS,) if run.spoken else ()

        def cut() -> None:
            """It thought in circles. The next steps don't see that: it would go on there."""
            log.warning("%s went round in circles; asked again", request.model_id)
            result.thinking = ""

        quick = reading.quick(model)
        stream = circles.straight(adapter, request, quick, cut, 3 if run.spoken else 1, rules)
        try:
            async for event in stream:
                clock = monotonic()
                spoken_aside = aside and isinstance(event, TextDelta)
                if spoken_aside and not result.text:
                    await thought_over(clock)  # What it puts down is a stretch of its own.
                    thought_gap = "\n\n" if (run.message.reasoning or "").strip() else ""
                elif not spoken_aside and not isinstance(event, ReasoningDelta):
                    await thought_over(clock)
                if isinstance(event, (TextDelta, ReasoningDelta)):
                    if first is None:
                        first = clock
                        stats.ttft_ms = (first - started) * 1000
                    last_delta = clock
                    if isinstance(event, TextDelta) and not aside:
                        if reasoning_started is not None and stats.reasoning_ms is None:
                            stats.reasoning_ms = (clock - reasoning_started) * 1000
                        text, text_gap = text_gap + event.text, ""
                        result.text += event.text
                        run.message.content += text
                        await run.emit("text.delta", {"text": text})
                    else:
                        if reasoning_started is None:
                            reasoning_started = clock
                        text, thought_gap = thought_gap + event.text, ""
                        if agent is not None and thought is None:
                            before = run.message.reasoning or ""
                            thought = AgentThought(
                                start=len(before) + len(text) - len(event.text),
                                offset=len(run.message.content),
                                step=len(agent.steps),
                                findings=spoken_aside,
                            )
                            thought_since = clock
                            agent.thoughts.append(thought)
                            await run.emit(
                                "thought.started",
                                {
                                    "index": len(agent.thoughts) - 1,
                                    "thought": thought.model_dump(),
                                },
                            )
                        if spoken_aside:
                            result.text += event.text
                        else:
                            result.thinking += event.text
                        run.message.reasoning = (run.message.reasoning or "") + text
                        await run.emit("reasoning.delta", {"text": text})
                    if last_flush == started or clock - last_flush >= 1:
                        await messages.save(manager.store, run.message)
                        last_flush = clock
                elif isinstance(event, Usage):
                    stats.prompt_tokens = event.prompt_tokens
                    stats.completion_tokens += event.completion_tokens
                    stats.tokens_estimated = False
                    ratio = learned(context.ratio, request, event.prompt_tokens)
                    if ratio is not None:
                        await manager.store.execute(
                            "INSERT INTO model_prefs(connection_id,model_id,tokens_per_char) "
                            "VALUES ("
                            "?,?,?) ON CONFLICT(connection_id,model_id) DO UPDATE SET "
                            "tokens_per_char"
                            "=excluded.tokens_per_char",
                            (conn, model.model_id, ratio),
                        )
                elif isinstance(event, Timing):
                    if stats.load_ms is None or event.load_ms:
                        stats.load_ms = event.load_ms
                    if event.gen_ms:
                        generated_ms += event.gen_ms
                        stats.tokens_per_sec = stats.completion_tokens / generated_ms * 1000
                elif isinstance(event, ToolCall):
                    result.calls.append(event)
                elif isinstance(event, Finish):
                    if event.reason == "error":
                        raise event.error()
                    stats.finish_reason = event.reason
        finally:
            await stream.aclose()
            stream = None
            await thought_over(monotonic())
        return result

    async def finish() -> None:
        """What was written is kept, checked and told."""
        nonlocal stream
        if queued:
            manager.waiting[conn] -= 1
        if stream:
            await stream.aclose()
        stats.total_ms = (monotonic() - started) * 1000
        if run.message.agent and run.message.agent.thoughts:
            stats.reasoning_ms = sum(t.ms or 0 for t in run.message.agent.thoughts)
        if stats.tokens_estimated:
            stats.completion_tokens = round(
                len(run.message.content + str(run.message.reasoning or "")) * 0.3
            )
        if not stats.tokens_per_sec and first:
            stats.tokens_per_sec = stats.completion_tokens / max(0.001, last_delta - first)
        await earlier.settle(manager.store, run.message, run.earlier, run.files)
        if manager.agent:
            await manager.agent.finalize(run)
        if manager.web_finalize:
            await manager.web_finalize(run)
        if manager.library_finalize:
            await manager.library_finalize(run)
        await messages.save(manager.store, run.message, True)
        manager.registry.updated = 0  # A generation may have loaded/ejected a model.
        if run.message.error:
            await run.emit(
                "message.error",
                {
                    **run.message.error.model_dump(),
                    "message_snapshot": run.message.model_dump(),
                },
            )
        else:
            await run.emit("message.done", {"message": run.message.model_dump()})
        if run.message.status == "complete":
            from .titles import title

            try:
                await title(manager, run, model)
            except (Exception, asyncio.CancelledError):
                pass  # Title failure/cancellation keeps the completed answer and fallback.
        # A scheduled run that failed is tried once more, and the phone hears about that. When a
        # model is stuck it hears at once: it takes someone to free it.
        error = run.message.error
        if manager.push and not (run.again and error and error.code != "runtime_stuck"):
            seconds = stats.total_ms / 1000
            manager.push.later(run.message, seconds, run.routine, run.notes, run.shared)
        await run.emit("run.closed", {})
        asyncio.get_running_loop().call_later(900, manager.runs.pop, run.id, None)

    try:
        if run.ahead:
            slot = Slot(asyncio.Semaphore(1))  # It waits behind whoever is asking something.
        elif semaphore.locked():
            manager.waiting[conn] = manager.waiting.get(conn, 0) + 1
            queued = True
            await run.emit("run.queued", {"position": manager.waiting[conn]})
        await slot.acquire()
        try:
            if queued:
                manager.waiting[conn] -= 1
                queued = False
            # The brief, deep research and watches number their own sources from 1.
            own = bool(run.message.brief or run.message.research or run.message.watch)
            project = context.project
            given = (
                []
                if own
                else [
                    source.model_dump()
                    for source in [*map(unread, project.sources), *context.earlier.sources]
                ]
            )
            await run.emit(
                "run.started",
                {
                    "assistant_message_id": run.message.id,
                    "connection_id": conn,
                    "model_id": model.model_id,
                    "model_loaded": model.loaded,
                    "input_tokens": context.used_tokens,
                    "sources": given or None,
                },
            )
            adapter = await manager.registry.adapter(conn)
            # Answers the host runs in stages of its own: the daily brief, deep research, a
            # watch's first look.
            staged = (
                manager.brief
                if run.message.brief
                else manager.research
                if run.message.research
                else manager.watches
                if run.message.watch
                else None
            )
            if staged:
                retell(context, labelled=False, looks=False)
                await staged(
                    run,
                    model,
                    context,
                    params,
                    await settings.get(manager.store),
                    lambda request: step(adapter, request),
                    slot,
                )
                run.message.status = "complete"
                return
            asked = await manager.store.one(
                "SELECT content FROM messages WHERE id=?", (run.message.parent_id,)
            )
            deck = any(file.name.lower().endswith((".pptx", ".pptm")) for file in context.files)
            files = intent.wanted(str(asked["content"]), deck) if asked else []
            files = NAMED_FILES.get(run.tool or "", files)
            values = await settings.get(manager.store)
            sheets = [file.name for file in context.files if file.kind == "sheet"]
            if files and asked and model.tools and values.get("agent.enabled", True):
                if intent.works_on(str(asked["content"]), sheets):
                    files = [one for one in files if one != "xlsx"]
            plain = context.messages[0].content
            if files and run.message.kind == "text" and context.messages[0].role == "system":
                run.message.files = files
                context.messages[0].content += intent.prompt(files)
                await run.emit("answer.files", {"files": files})
            # Notes follow their layout; a request for a flow gets the flow syntax.
            typed = str(asked["content"]) if asked else ""
            source, beside = source_of(context)
            found = intent.guides(typed, any(f.written for f in context.files) and not beside)
            if "pptx" in files:  # "Make slides from my notes" asks for slides.
                found = [guide for guide in found if guide != "notes"]
            system, known = context.messages[0], ""
            written = run.message.kind == "text" and system.role == "system"
            notes = written and "notes" in found
            # The message with the transcript or the files sets the notes' size, and decides
            # which of the user's names and terms come along: also for "What did Priya say?",
            # where the transcript has another spelling.
            words, when = len(source.split()), spoken.told(context.recordings)
            if notes or written and context.has_recording:
                known = await names_and_terms(manager, conn, source)
            # Notes on people talking are written from a close reading of what was said.
            closely: list[ProviderMessage] = []
            close = (
                notes
                and not (force_web or run.tool in ("search", "library", "recordings"))
                and (model.context_length or 8192) - context.used_tokens >= reading.ROOM
                and reading.talk(source)
                and reading.thinks(model, params.get("reasoning"))
            )
            if close:
                asked_for = source if typed in source else f"{source}\n\n{typed}"
                closely = [
                    ProviderMessage("system", f"{plain}\n\n{reading.prompt(words)}{known}"),
                    ProviderMessage("user", asked_for + reading.ASK),
                ]
            elif written:
                system.content += intent.guide_prompt(found, words, when) + known
            if run.message.kind == "text" and context.messages[0].role == "system":
                from ..library.privacy import local

                # Asked to fill a page Aether can't open: say what to change, not "I can't".
                context.messages[0].content += browser_hint.hint(
                    typed,
                    bool(values["browser.enabled"]),
                    browser_sites.parse(values["browser.sites"]),
                    await local(manager.store, model.connection_id),
                )
            request = ChatRequest(
                model.model_id,
                context.messages,
                params,
                model.context_length,
                params.get("reasoning"),
            )
            chat = run.ahead or await chats.chat(manager.store, run.message.chat_id)
            chat = where_named(chat, run.tool)
            force_web = force_web or run.tool == "search"
            tools = (
                manager.agent.offer(
                    model,
                    chat,
                    context,
                    values,
                    force_web,
                    await manager.agent.library_ready(model, values),
                    await manager.agent.transcripts_ready(model, values),
                    memory.asks_to_remember(
                        next(
                            (m.content for m in reversed(context.messages) if m.role == "user"), ""
                        )
                    )
                    and await memory.usable(manager.store, values, model.connection_id),
                    await manager.agent.page_ready(model, values, typed),
                    await manager.agent.project_ready(model, context, run.message.chat_id),
                )
                if manager.agent and not close
                else []
            )
            searches = not (tools or close) and (
                bool(chat.library_enabled and manager.library_hook)
                or bool(manager.web_hook and (chat.web_enabled or force_web))
            )
            if run.ahead and searches:
                raise ahead.Read  # What's found for the question comes before it.
            retell(context, labelled=not searches, looks="read_file" in tools)
            if not searches:  # A single search numbers from 1.
                run.files = project.sources
                run.earlier = [*project.sources, *context.earlier.sources]
                for said, labelled in context.earlier.labelled:
                    said.content = labelled
                if context.earlier.sources and context.messages[0].role == "system":
                    context.messages[0].content += "\n\n" + agent_prompt.EARLIER
            if run.heard:
                latest = next(m for m in reversed(context.messages) if m.role == "user")
                latest.content = f"{talk.cut(run.heard)}\n\n{latest.content}"
            private = context.has_recording and bool(values["transcription.block_web"])
            library = bool(chat.library_enabled and manager.library_hook)
            if private and not library:
                run.message.web = WebInfo(
                    status="skipped",
                    notice=ErrorDetail(code="search_blocked_recording", message=""),
                )
                await run.emit("search.skipped", {"reason": "recording"})
            if close:
                if crowded(adapter):
                    await run.emit("run.queued", {"position": 1})
                before = replace(request, messages=closely)
                recorded = "<transcript name=" in source
                findings = await read_closely(run, step(adapter, before, aside=True), recorded)
                close = bool(findings.strip())  # Not when it was cut short.
                kind = reading.kind(findings) if close else ""
                system.content += intent.guide_prompt(found, words, when, kind) + known
                if close:
                    latest = next(m for m in reversed(context.messages) if m.role == "user")
                    latest.content = reading.with_findings(latest.content, findings)
                request.reasoning = reading.quick(model) or request.reasoning
                await step(adapter, request)
            elif tools and manager.agent:
                if crowded(adapter):
                    await run.emit("run.queued", {"position": 1})

                async def agent_step(request: ChatRequest) -> Step:
                    return await step(adapter, request)

                sees = bool(model.vision)
                await manager.agent(
                    run, request, context, tools, values, agent_step, slot, force_web, sees
                )
            else:
                if library and manager.library_hook:
                    await manager.library_hook(run, request, context)
                elif not private and manager.web_hook and (chat.web_enabled or force_web):
                    await manager.web_hook(run, request, context, force_web)
                if crowded(adapter):
                    await run.emit("run.queued", {"position": 1})
                await step(adapter, request)
            if notes and run.message.content.strip():
                await finish_notes(manager, run, adapter, model, params, source, read=close)
                run.message.files = run.message.files or ["docx"]
            if "pptx" in run.message.files and not outline.written(run.message.content):
                run.message.files.remove("pptx")  # It asked something back.
            if run.message.files and run.message.content.strip():
                run.message.document = await named(run, adapter, model, context, notes)
                docx.prepare(run.message.content)
            run.message.status = "complete"
        finally:
            slot.release()
    except ahead.Read:
        pass
    except asyncio.CancelledError:
        run.message.status = "stopped"
        stats.finish_reason = "stopped"
    except Exception as exc:
        run.message.status = "error"
        stats.finish_reason = "error"
        run.message.error = ErrorDetail(
            code=exc.code if isinstance(exc, AppError) else "provider_error",
            message=exc.message if isinstance(exc, AppError) else "Generation failed.",
        )
    finally:
        if not run.ahead:
            await finish()
