"""Host-owned agent tools. Each tool has a tier enforced here, never by the prompt.

Arguments are Pydantic models (extra="forbid", length limits). The JSON schema the
model sees comes from those models, and every call is validated against them.
"""

from __future__ import annotations

import asyncio
import re
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from html import escape
from time import monotonic
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from ..schemas import Passage, Source
from ..search import cache
from ..search.chunk import chunk
from ..search.merge import canonical, merge
from ..search.providers import Providers
from ..search.rank import rank
from . import calculator

if TYPE_CHECKING:
    from .loop import AgentRun

Tier = Literal["read", "write", "act"]


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WebSearchArgs(Arguments):
    query: str = Field(min_length=1, max_length=200, description="What to search for.")
    freshness: Literal["any", "day", "week", "month", "year"] = Field(
        default="any", description="Limit results to recent pages when the request is current."
    )


class ReadPageArgs(Arguments):
    url: str = Field(
        min_length=1,
        max_length=2048,
        description="A result number from web_search such as 3, or a link the user gave.",
    )
    focus: str = Field(
        default="", max_length=200, description="What you need from the page, in a few words."
    )


class CalculateArgs(Arguments):
    expression: str = Field(
        min_length=1,
        max_length=200,
        description="Arithmetic such as (12.5 * 4) / 3 or sqrt(2). Supports + - * / // % ** "
        "and abs, round, min, max, sqrt, log, exp, sin, cos, tan, floor, ceil, pi, e.",
    )


class NoArgs(Arguments):
    pass


@dataclass
class Outcome:
    """What a tool tells the model, and what the host shows and logs."""

    text: str
    status: Literal["done", "failed", "refused", "skipped"] = "done"
    detail: str = ""
    sources: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class Tool:
    name: str
    tier: Tier
    kind: Literal["search", "read", "calculate", "time"]
    label: str
    description: str
    arguments: type[Arguments]
    run: Callable[[AgentRun, Any], Awaitable[Outcome]]
    summary: Callable[[Any], str]

    def schema(self) -> dict[str, Any]:
        parameters = self.arguments.model_json_schema()
        parameters.pop("title", None)
        for value in parameters.get("properties", {}).values():
            value.pop("title", None)
        parameters.setdefault("properties", {})
        parameters["additionalProperties"] = False
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": parameters,
            },
        }


UNTRUSTED_TAGS = re.compile(r"</?\s*(?:tool_result|source|search_results)\b[^>]*>", re.I)


def clean(text: str) -> str:
    """Untrusted text can't close or open the host's own markup."""
    return UNTRUSTED_TAGS.sub("", text)


def source_block(source: Source, passages: list[Passage]) -> str:
    attrs = (
        f'id="{source.n}" title="{escape(clean(source.title), quote=True)}" '
        f'site="{escape(clean(source.site_name), quote=True)}" '
        f'url="{escape(source.url, quote=True)}"'
    )
    if source.published_at:
        attrs += f' published="{escape(source.published_at, quote=True)}"'
    text = "\n\n".join(
        ("Section: " + clean(p.heading) + "\n" if p.heading else "") + clean(p.text)
        for p in passages
    )
    return f"<source {attrs}>\nCitation label: [{source.n}]\n\n{text}\n</source>"


PRIVATE_BLOCKS = re.compile(r"<(file|transcript)\b[^>]*>(.*?)</\1>", re.S | re.I)
WORDS = re.compile(r"\w+", re.U)


def shingles(text: str, size: int = 8) -> set[tuple[str, ...]]:
    words = [w.casefold() for w in WORDS.findall(text)]
    return {tuple(words[i : i + size]) for i in range(len(words) - size + 1)}


def private_text(agent: AgentRun) -> set[tuple[str, ...]]:
    """8-word runs from files attached to this chat. A query may not repeat them."""
    found: set[tuple[str, ...]] = set()
    for message in agent.request.messages:
        if message.role == "user":
            for match in PRIVATE_BLOCKS.finditer(message.content):
                found |= shingles(match[2])
    return found


async def web_search(agent: AgentRun, args: WebSearchArgs) -> Outcome:
    if shingles(args.query) & agent.private:
        return Outcome(
            "Refused: the query repeats text from the user's attached files. Search with your "
            "own short words instead.",
            "refused",
            "Repeated private text",
        )
    agent.info.searches += 1
    agent.queries.append(args.query)
    values = agent.values
    batches, errors = await Providers(agent.store, values, agent.fixtures).search(
        [args.query], args.freshness
    )
    results = merge(batches, values["web.blocked_domains"])[:8]
    if not results:
        reason = "; ".join(errors)[:160] if errors else "no results"
        return Outcome(f"No results ({reason}).", "failed", "No results")
    blocks: list[str] = []
    numbers: list[int] = []
    for result in results:
        agent.allowed.add(result.url)
        agent.freshness[result.url] = args.freshness
        passage = Passage(source_url=result.url, ord=0, text=result.snippet or result.title)
        source = await agent.issue(
            result.url,
            result.title,
            urlsplit(result.url).hostname or "",
            result.published_at,
            "snippet",
            [passage],
        )
        numbers.append(source.n)
        block = source_block(source, [passage])
        if blocks_readers(result.url):
            block = block.replace("\nCitation label:", ' readable="no"\nCitation label:', 1)
            block = block.replace(
                "</source>",
                "(This site blocks automated reading: only the snippet is available.)\n</source>",
            )
        blocks.append(block)
        for provider in [result.provider] if result.provider else []:
            if provider not in agent.providers:
                agent.providers.append(provider)
    return Outcome(
        "\n".join(blocks), detail=f"{len(results)} results", sources=list(dict.fromkeys(numbers))
    )


NUMBER = re.compile(r"^\s*\[?\s*(\d{1,3})\s*\]?\s*$")
# Sites that refused an automated reader recently (401, 403, 429, 451), by host.
# Kept in memory for a few hours so the model stops spending steps on them.
BLOCKING = {"HTTP 401", "HTTP 403", "HTTP 429", "HTTP 451"}
BLOCK_SECONDS = 6 * 3600
_blocked: dict[str, float] = {}


def site(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


def blocks_readers(url: str) -> bool:
    until = _blocked.get(site(url))
    if until is None:
        return False
    if until > monotonic():
        return True
    _blocked.pop(site(url), None)
    return False


UNREADABLE = {
    "not a public address",
    "Only public HTTPS pages can be read",
    "Nonstandard web ports are not allowed",
    "Private hosts are not allowed",
    "Private or unroutable addresses are not allowed",
}


def page_budget(agent: AgentRun) -> int:
    """About 1,200 tokens of passages per read, in characters."""
    return int(1200 / max(agent.context.ratio, 0.05))


async def read_page(agent: AgentRun, args: ReadPageArgs) -> Outcome:
    number = NUMBER.match(args.url)
    if number:
        issued = agent.by_number.get(int(number[1]))
        if not issued:
            return Outcome(
                "Refused: there is no result with that number.", "refused", "Unknown number"
            )
        url = issued.url
    else:
        try:
            url = canonical(args.url.strip())
        except (ValueError, UnicodeError):
            url = ""
        if not url or url not in agent.allowed:
            return Outcome(
                "Refused: read_page only reads web_search results (by number) or links the "
                "user gave.",
                "refused",
                "Not a result or user link",
            )
    source = agent.by_url.get(url)
    if source and source.kind == "page" and url in agent.read:
        return Outcome(
            "Already read. Its passages are above as source [" + str(source.n) + "].",
            detail="Already read",
            sources=[source.n],
        )
    if url in agent.failed:
        return Outcome(
            "Already tried: this page couldn't be read. Use another result.",
            "failed",
            agent.failed[url],
        )
    if blocks_readers(url):
        return Outcome(
            f"Refused: {site(url)} blocks automated reading. Rely on its snippet or read "
            "another result.",
            "refused",
            "Blocks automated readers",
        )
    agent.info.reads += 1
    values = agent.values
    try:
        page = await cache.read(
            agent.store,
            url,
            int(values["web.page_cache_days"]),
            agent.fixtures,
            agent.freshness.get(url, "any"),
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        refused = str(exc) in UNREADABLE
        if str(exc) in BLOCKING:
            _blocked[site(url)] = monotonic() + BLOCK_SECONDS
            reason = "Blocks automated readers"
        elif isinstance(exc, (TimeoutError, socket.timeout)) or "timed out" in str(exc):
            reason = "Timed out"
        elif str(exc) == "too large":
            reason = "Page too large"
        else:
            reason = "Couldn't read the page"
        agent.failed[url] = reason
        await agent.store.execute(
            "INSERT OR REPLACE INTO web_reads VALUES (?,?,?,?,?,?)",
            (
                agent.run.message.id,
                url,
                source.title if source else "",
                urlsplit(url).hostname or "",
                "failed",
                "refused" if refused else "unavailable",
            ),
        )
        if refused:
            return Outcome("Page refused: not a public address.", "refused", "Not public")
        if reason == "Blocks automated readers":
            return Outcome(
                f"Page unavailable: {site(url)} blocks automated reading. Don't try other "
                "pages from this site; read another result.",
                "failed",
                reason,
            )
        return Outcome(
            f"Page unavailable ({reason.lower()}). Try another result.", "failed", reason
        )
    passages = await asyncio.to_thread(chunk, url, page.text)
    question = args.focus.strip() or agent.question
    ranked = rank(passages, question, [url]) if passages else []
    chosen: list[Passage] = []
    used = 0
    for passage, _ in ranked:
        cost = len(passage.text) + 20
        if len(chosen) < 4 and used + cost <= page_budget(agent):
            chosen.append(passage)
            used += cost
    if not chosen and passages:
        first = passages[0]
        chosen = [first.model_copy(update={"text": first.text[: page_budget(agent)]})]
    chosen.sort(key=lambda p: p.ord)
    title = page.title if page.title and page.title != urlsplit(url).hostname else ""
    source = await agent.issue(
        url,
        title or (source.title if source else urlsplit(url).hostname or url),
        page.site_name or urlsplit(url).hostname or "",
        page.published_at,
        "page",
        chosen,
    )
    agent.read.add(url)
    await agent.store.execute(
        "INSERT OR REPLACE INTO web_reads VALUES (?,?,?,?,?,NULL)",
        (agent.run.message.id, url, source.title, source.site_name, "used"),
    )
    if not chosen:
        return Outcome("The page has no readable text.", "failed", "No readable text")
    return Outcome(source_block(source, chosen), detail=source.site_name, sources=[source.n])


async def calculate(agent: AgentRun, args: CalculateArgs) -> Outcome:
    agent.info.calculations += 1
    try:
        value = calculator.display(calculator.evaluate(args.expression))
    except calculator.CalculationError as exc:
        return Outcome(f"Can't calculate: {exc}.", "failed", str(exc))
    return Outcome(f"{args.expression} = {value}", detail=f"= {value}")


async def current_time(agent: AgentRun, args: NoArgs) -> Outcome:
    moment = datetime.now().astimezone()
    zone = moment.tzname() or ""
    text = moment.strftime("%A, %B %-d, %Y, %H:%M") + (f" ({zone})" if zone else "")
    return Outcome(text, detail=text)


TOOLS: dict[str, Tool] = {
    tool.name: tool
    for tool in (
        Tool(
            "web_search",
            "read",
            "search",
            "Searched the web",
            "Search the public web. Returns numbered results with short snippets.",
            WebSearchArgs,
            web_search,
            lambda args: args.query,
        ),
        Tool(
            "read_page",
            "read",
            "read",
            "Read a page",
            "Read one web_search result (pass its number) or a link the user gave. "
            "Returns the passages most relevant to focus.",
            ReadPageArgs,
            read_page,
            lambda args: args.url,
        ),
        Tool(
            "calculate",
            "read",
            "calculate",
            "Calculated",
            "Evaluate an arithmetic expression exactly.",
            CalculateArgs,
            calculate,
            lambda args: args.expression,
        ),
        Tool(
            "current_time",
            "read",
            "time",
            "Checked the time",
            "Get the current date, time and time zone on the user's computer.",
            NoArgs,
            current_time,
            lambda args: "current time",
        ),
    )
}

WEB_TOOLS = ["web_search", "read_page", "calculate", "current_time"]
