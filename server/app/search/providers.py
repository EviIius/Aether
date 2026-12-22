import asyncio
import hashlib
import json
import re
import weakref
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Any

import httpx
from ddgs import DDGS

from ..db.core import Store
from ..schemas import SearchResult, SearchStatus
from . import news
from .extract import Page
from .fixtures import Fixtures
from .merge import canonical

NAMES = {
    "ollama": "Ollama Search",
    "searxng": "SearXNG",
    "exa": "Exa",
    "ddgs": "DuckDuckGo",
    "brave": "Brave",
}
# Services that can read a page the Mac itself can't (a bot wall, a timeout), by name.
READERS = {"ollama": "Ollama", "exa": "Exa"}
EXA_URL = "https://mcp.exa.ai/mcp?tools=web_search_advanced_exa,web_fetch_exa"
EXA_LIMITED = "ai.exa/rateLimited"  # Exa marks its free-tier limit in the result's _meta.
BLEND = 2  # Ask two services per query and blend their rankings.
# Already a blend of several engines, on this Mac, with no quota: one is enough.
SELF_SUFFICIENT = {"searxng"}
GRACE = 3.0  # Once one service has answered, wait at most this long for the other.
ENOUGH_NEWS = 3  # Fewer stories than this from two days: the whole week counts.
TROUBLE_SECONDS = 30 * 60  # How long a failure stays visible in Settings › Search.
READ_CHARS = 40_000
_COOLDOWNS: weakref.WeakKeyDictionary[Store, dict[str, float]] = weakref.WeakKeyDictionary()
_TROUBLE: weakref.WeakKeyDictionary[Store, dict[str, tuple[float, str]]] = (
    weakref.WeakKeyDictionary()
)


class RateLimited(ValueError):
    def __init__(self, message: str, retry_after: str | None) -> None:
        super().__init__(message)
        try:
            self.seconds = max(1, min(86400, int(retry_after or "60")))
        except ValueError:
            self.seconds = 60


UNPAID = 30 * 60  # A service out of credits won't have them back in a minute.


def problem(name: str, status: int, keyless: bool = False) -> str:
    """What an HTTP failure means, with its code, so a dead key or empty plan is visible."""
    if status in (401, 403):
        meaning = "refused the request" if keyless else "key rejected"
    elif status == 402:
        meaning = "needs credits or a paid plan"
    elif status == 429:
        meaning = "rate limit reached"
    else:
        meaning = "returned an error"
    return f"{name} {meaning} (HTTP {status})"


async def exa_call(tool: str, arguments: dict[str, Any], seconds: float = 8) -> dict[str, Any]:
    """One bounded call to Exa's free keyless MCP endpoint; no SDK and no agent tools."""
    async with (
        asyncio.timeout(seconds),
        httpx.AsyncClient(timeout=seconds, trust_env=False) as client,
        client.stream(
            "POST",
            EXA_URL,
            headers={"Accept": "application/json, text/event-stream"},
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": tool, "arguments": arguments},
            },
        ) as response,
    ):
        if response.status_code == 429:
            raise RateLimited("Exa free search rate limit", response.headers.get("Retry-After"))
        if response.status_code != 200:
            raise ValueError(problem("Exa", response.status_code, keyless=True))
        data = bytearray()
        async for part in response.aiter_bytes():
            data.extend(part)
            if len(data) > 3_000_000:
                raise ValueError("Exa response too large")
        body = data.decode("utf-8")
        if "text/event-stream" in response.headers.get("content-type", ""):
            events = [
                "\n".join(
                    line[5:].lstrip() for line in event.splitlines() if line.startswith("data:")
                )
                for event in body.replace("\r\n", "\n").split("\n\n")
            ]
            first = next((event for event in events if event and event != "[DONE]"), None)
            if first is None:
                raise ValueError("Exa sent an empty reply")
            payload = json.loads(first)
        else:
            payload = json.loads(body)
    result = payload.get("result") or {}
    if (result.get("_meta") or {}).get(EXA_LIMITED):
        raise RateLimited("Exa free search rate limit", None)
    if payload.get("error") or result.get("isError"):
        # "Error fetching URL(s): https://…: CRAWL_NOT_FOUND" → keep the reason at the end.
        detail = exa_text(result).rsplit(": ", 1)[-1].strip()[:60] if result.get("isError") else ""
        raise ValueError("Exa returned an error" + (f" ({detail})" if detail else ""))
    return result


def exa_text(result: dict[str, Any]) -> str:
    return next(
        (str(c.get("text", "")) for c in result.get("content", []) if c.get("type") == "text"), ""
    )


async def exa_search(query: str, freshness: str) -> list[SearchResult]:
    arguments: dict[str, Any] = {
        "query": query,
        "numResults": 10,
        "type": "auto",  # Exa's recommended type; "fast" is a legacy type.
        "enableSummary": False,
        "enableHighlights": True,
        "highlightsMaxCharacters": 1000,
        "textMaxCharacters": 1000,
    }
    if freshness != "any":
        days = {"day": 1, "week": 7, "month": 30, "year": 365}[freshness]
        arguments["startPublishedDate"] = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        arguments["maxAgeHours"] = 1 if freshness == "day" else 24
    result = await exa_call("web_search_advanced_exa", arguments)
    structured = result.get("structuredContent")
    if structured is None:
        text = exa_text(result)
        if text.startswith("No search results"):
            return []
        structured = json.loads(text)
    return [
        SearchResult(
            url=row["url"],
            title=row.get("title", row["url"]),
            snippet="\n".join(row.get("highlights", [])) or row.get("text", ""),
            published_at=row.get("publishedDate"),
            provider="Exa",
        )
        for row in structured.get("results", [])[:10]
    ]


EXA_FIELDS = re.compile(r"^(URL|Published|Author): ")


async def exa_read(url: str) -> Page:
    """Exa's reader, for a search result the Mac couldn't read itself."""
    result = await exa_call("web_fetch_exa", {"urls": [url], "maxCharacters": READ_CHARS}, 12)
    lines = exa_text(result).splitlines()
    title, published, start = "", None, 0
    if lines and lines[0].startswith("# "):
        title, start = lines[0][2:].strip(), 1
        while start < len(lines) and EXA_FIELDS.match(lines[start]):
            if lines[start].startswith("Published: "):
                published = lines[start][11:].strip() or None
            start += 1
    while lines and lines[-1].startswith("Error fetching "):
        lines.pop()
    text = "\n".join(lines[start:]).strip()
    if not text or text.startswith("No content found"):
        raise ValueError("Exa found no readable text")
    return Page(url, "" if title == "(no title)" else title, "", published, text[:READ_CHARS])


async def ollama_read(key: str, url: str) -> Page:
    """Ollama's web_fetch, with the same key as Ollama Search."""
    async with asyncio.timeout(12), httpx.AsyncClient(timeout=12, trust_env=False) as client:
        response = await client.post(
            "https://ollama.com/api/web_fetch",
            json={"url": url},
            headers={"Authorization": "Bearer " + key},
        )
        if response.status_code == 429:
            raise RateLimited(
                problem("Ollama", 429).replace("rate limit", "usage limit"),
                response.headers.get("Retry-After"),
            )
        if response.status_code == 402:
            raise RateLimited(problem("Ollama", 402), str(UNPAID))
        if response.status_code != 200:
            raise ValueError(problem("Ollama", response.status_code))
        data = response.json()
    text = str(data.get("content") or "").strip()
    if not text:
        raise ValueError("Ollama found no readable text")
    return Page(url, str(data.get("title") or ""), "", None, text[:READ_CHARS])


def blend(batches: list[list[SearchResult]]) -> list[SearchResult]:
    """Reciprocal-rank fusion: a page two services both rank well moves up.

    Batches arrive in the user's provider order, so on a tie, and for the snippet
    of a page both found, the earlier service wins."""
    if len(batches) < 2:
        return batches[0] if batches else []
    scores: dict[str, float] = {}
    rows: dict[str, SearchResult] = {}
    for batch in batches:
        seen: set[str] = set()
        for rank, result in enumerate(batch, 1):
            try:
                key = canonical(result.url) or result.url
            except (ValueError, UnicodeError):
                key = result.url
            if key in seen:
                continue
            seen.add(key)
            scores[key] = scores.get(key, 0) + 1 / (60 + rank)
            rows.setdefault(key, result)
    order = {key: i for i, key in enumerate(rows)}
    return [rows[k] for k in sorted(rows, key=lambda k: (-scores[k], order[k]))]


class Providers:
    def __init__(self, store: Store, values: dict[str, Any], fixtures: Fixtures) -> None:
        self.store, self.values, self.fixtures = store, values, fixtures
        self.cooldowns = _COOLDOWNS.setdefault(store, {})
        # The last failure of each service, so Settings can say what's wrong without a test.
        self.trouble = _TROUBLE.setdefault(store, {})

    def cooldown_key(self, provider: str) -> str:
        key = str(self.values.get("web.ollama_api_key", "")) if provider == "ollama" else ""
        return provider + ":" + hashlib.sha256(key.encode()).hexdigest()

    def limited(self, provider: str) -> bool:
        return self.cooldowns.get(self.cooldown_key(provider), 0) > monotonic()

    def failing(self, provider: str) -> str | None:
        found = self.trouble.get(self.cooldown_key(provider))
        if found and found[0] + TROUBLE_SECONDS > monotonic():
            return found[1]
        return None

    def cache_key(self, queries: list[str] | str, freshness: str) -> str:
        config = {
            k: v
            for k, v in self.values.items()
            if k
            in ("web.provider_order", "web.searxng_url", "web.brave_api_key", "web.ollama_api_key")
        }
        return hashlib.sha256(
            json.dumps([queries, freshness, config], sort_keys=True).encode()
        ).hexdigest()

    def configured(self, provider: str) -> bool:
        return (
            bool(self.values.get("web.ollama_api_key"))
            if provider == "ollama"
            else bool(self.values.get("web.searxng_url"))
            if provider == "searxng"
            else bool(self.values.get("web.brave_api_key"))
            if provider == "brave"
            else provider in ("ddgs", "exa")
        )

    async def status(self) -> list[SearchStatus]:
        out: list[SearchStatus] = []
        for p in self.values["web.provider_order"]:
            configured = self.configured(p)
            reachable = configured
            error = None
            if configured and self.failing(p):
                reachable = False
                error = self.failing(p)
            elif self.limited(p):
                reachable = False
                error = NAMES[p] + " is rate-limited; using another provider until retry time"
            if p == "searxng" and configured and not self.fixtures.directory:
                try:
                    async with httpx.AsyncClient(timeout=2, trust_env=False) as client:
                        response = await client.get(
                            str(self.values["web.searxng_url"]).rstrip("/") + "/config"
                        )
                        response.raise_for_status()
                except httpx.HTTPError:
                    reachable = False
                    error = "SearXNG isn't running"
            out.append(
                SearchStatus(provider=p, configured=configured, reachable=reachable, error=error)
            )
        return out

    async def request(self, provider: str, query: str, freshness: str) -> list[SearchResult]:
        replay = self.fixtures.search(provider, query, freshness)
        if replay is not None:
            return replay
        if not self.configured(provider):
            raise ValueError(NAMES[provider] + " is not configured")
        if self.limited(provider):
            raise ValueError(NAMES[provider] + " is rate-limited; waiting for retry time")
        try:
            if provider == "exa":
                out = await exa_search(query, freshness)
            elif provider == "ddgs":

                def search() -> list[SearchResult]:
                    raw = DDGS(timeout=8).text(
                        query,
                        region="us-en",
                        safesearch="moderate",
                        timelimit=None if freshness == "any" else freshness[0],
                        max_results=10,
                        backend="duckduckgo",
                    )
                    return [
                        SearchResult(
                            url=r["href"],
                            title=r["title"],
                            snippet=r.get("body", ""),
                            provider=NAMES[provider],
                        )
                        for r in raw
                    ]

                async with asyncio.timeout(8):
                    out = await asyncio.to_thread(search)
            elif provider == "searxng":
                out = await self.searxng(query, freshness)
            else:
                async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
                    if provider == "ollama":
                        response = await client.post(
                            "https://ollama.com/api/web_search",
                            json={"query": query, "max_results": 10},
                            headers={
                                "Authorization": "Bearer " + str(self.values["web.ollama_api_key"])
                            },
                        )
                        if response.status_code == 429:
                            raise RateLimited(
                                "Ollama Search usage limit reached (HTTP 429)",
                                response.headers.get("Retry-After"),
                            )
                        if response.status_code == 402:
                            raise RateLimited(problem(NAMES[provider], 402), str(UNPAID))
                        if response.status_code != 200:
                            raise ValueError(problem(NAMES[provider], response.status_code))
                    else:
                        fresh = {} if freshness == "any" else {"freshness": "p" + freshness[0]}
                        response = await client.get(
                            "https://api.search.brave.com/res/v1/web/search",
                            params={"q": query, "count": "10", **fresh},
                            headers={"X-Subscription-Token": str(self.values["web.brave_api_key"])},
                        )
                    if response.status_code != 200:
                        raise ValueError(problem(NAMES[provider], response.status_code))
                    raw = response.json()
                    rows = (
                        raw.get("results", [])
                        if provider == "ollama"
                        else raw.get("web", {}).get("results", [])
                    )
                    out = [
                        SearchResult(
                            url=r["url"],
                            title=r.get("title", r["url"]),
                            snippet=r.get("content", r.get("description", "")),
                            published_at=r.get("publishedDate", r.get("page_age")),
                            provider=NAMES[provider],
                        )
                        for r in rows[:10]
                    ]
            self.fixtures.save_search(provider, query, freshness, out)
            self.trouble.pop(self.cooldown_key(provider), None)
            return out
        except RateLimited as exc:
            self.cooldowns[self.cooldown_key(provider)] = monotonic() + exc.seconds
            if "HTTP 402" in str(exc):
                self.trouble[self.cooldown_key(provider)] = (monotonic(), str(exc))
            raise
        except Exception as exc:
            reason = self.explain(provider, exc)
            self.trouble[self.cooldown_key(provider)] = (monotonic(), reason)
            if reason == str(exc):
                raise
            raise ValueError(reason) from exc

    async def searxng(self, query: str, freshness: str) -> list[SearchResult]:
        """SearXNG's general results and, for something recent, its news engines' stories."""
        moment = datetime.now(UTC)

        async def general() -> list[SearchResult]:
            rows = await self.ask_searxng(query, "general", freshness)
            return [news.result(row, NAMES["searxng"], moment) for row in rows]

        async def stories() -> list[SearchResult]:
            if freshness not in news.HOURS:
                return []
            rows = await self.ask_searxng(query, "news")
            return news.recent(rows, NAMES["searxng"], freshness, moment)

        pages, found = await asyncio.gather(general(), stories(), return_exceptions=True)
        if isinstance(found, BaseException):
            found = []  # The general results stand on their own.
        if isinstance(pages, BaseException):
            if not found:
                raise pages
            pages = []
        return blend([batch for batch in (found, pages) if batch])[:10]

    async def news(self, topic: str, sparing: bool = False) -> tuple[list[SearchResult], list[str]]:
        """Stories on a topic for the daily brief: from the last two days, or the last week when
        there are few. SearXNG's news engines first; without them, any service's fresh results.

        `sparing` is for a watch, which looks every hour: the last week's, and what SearXNG says
        is all, also when that's nothing. The other services count or cost each search, so
        they're only asked where SearXNG isn't set up, and once."""
        errors: list[str] = []
        order = [p for p in self.values["web.provider_order"] if self.configured(p)]
        if "searxng" in order and not self.fixtures.directory:
            try:
                rows = await self.ask_searxng(news.question(topic), "news")
                fresh = news.recent(rows, NAMES["searxng"], "day")
                week = news.recent(rows, NAMES["searxng"], "week")
                if week or sparing:
                    return (fresh if len(fresh) >= ENOUGH_NEWS and not sparing else week), []
            except (httpx.HTTPError, ValueError) as exc:
                errors.append(self.explain("searxng", exc))
                if sparing:
                    return [], errors
        for freshness in ("week",) if sparing else ("day", "week"):
            batches, problems = await self.search([topic + " news"], freshness)
            errors += problems
            if batches and batches[0]:
                return batches[0], []
        return [], errors

    async def ask_searxng(
        self, query: str, category: str, freshness: str = "any"
    ) -> list[dict[str, Any]]:
        """The rows of one SearXNG category that have a real address (`news.usable`)."""
        async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
            response = await client.get(
                str(self.values["web.searxng_url"]).rstrip("/") + "/search",
                params={
                    "q": query,
                    "format": "json",
                    "categories": category,
                    "safesearch": "0",
                    "language": "en",
                    **({} if freshness == "any" else {"time_range": freshness}),
                },
            )
        if response.status_code == 403:
            raise ValueError("SearXNG JSON output is disabled (add json to search.formats)")
        if response.status_code != 200:
            raise ValueError(problem(NAMES["searxng"], response.status_code))
        raw = response.json()
        rows = [row for row in raw.get("results", []) if news.usable(row)]
        if not rows and raw.get("unresponsive_engines"):
            reasons = "; ".join(
                str(engine[0]) + ": " + str(engine[1])
                for engine in raw["unresponsive_engines"]
                if isinstance(engine, list) and len(engine) >= 2
            )
            raise ValueError("SearXNG engines unavailable: " + reasons[:160])
        return rows

    @staticmethod
    def explain(provider: str, exc: Exception) -> str:
        """A failure in words a person can act on."""
        if isinstance(exc, httpx.ConnectError):
            return "SearXNG isn't running" if provider == "searxng" else "connection failed"
        if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
            return NAMES[provider] + " timed out"
        if isinstance(exc, httpx.HTTPError):
            return NAMES[provider] + " returned an error"
        detail = str(exc).lower()
        if provider == "ddgs" and any(w in detail for w in ("ratelimit", "rate limit", "429")):
            return "DuckDuckGo rate-limited this request"
        return str(exc)

    async def query(self, query: str, freshness: str) -> tuple[list[SearchResult], str | None]:
        key = self.cache_key(query, freshness)
        cached = await self.store.one(
            "SELECT results_json FROM search_cache WHERE key=? AND expires_at>?",
            (key, datetime.now(UTC).isoformat()),
        )
        if cached and not self.fixtures.recording:
            return [
                SearchResult.model_validate(r) for r in json.loads(str(cached["results_json"]))
            ], None
        order = [p for p in self.values["web.provider_order"] if self.configured(p)]
        batches, errors, successful = await self.ask(order, query, freshness)
        results = blend(batches)
        if results:
            await self.store.execute(
                "INSERT OR REPLACE INTO search_cache VALUES (?,?,?)",
                (
                    key,
                    json.dumps([r.model_dump() for r in results]),
                    (datetime.now(UTC) + timedelta(minutes=30)).isoformat(),
                ),
            )
            return results, None
        return [], None if successful else "; ".join(errors) or "No search provider configured"

    async def ask(
        self, order: list[str], query: str, freshness: str
    ) -> tuple[list[list[SearchResult]], list[str], bool]:
        """Ask services in the user's order, two at a time, until two have results.

        A failing service hands its turn to the next one. Once one service has
        answered, the other gets GRACE seconds more, so one slow service can't
        hold up an answer that's already there. A metasearch on this Mac (SearXNG)
        is enough on its own: while it's asked or has answered, no other service
        is, so quota-limited services are only used when it fails or finds nothing."""
        waiting = list(order)
        running: dict[asyncio.Task[list[SearchResult]], tuple[int, str]] = {}
        found: list[tuple[int, list[SearchResult]]] = []
        errors: list[str] = []
        successful = False
        deadline: float | None = None

        def wanted() -> int:
            asked = [p for _, p in running.values()] + [order[i] for i, _ in found]
            return 1 if any(p in SELF_SUFFICIENT for p in asked) else BLEND

        try:
            while waiting or running:
                while waiting and len(running) + len(found) < wanted():
                    provider = waiting.pop(0)
                    task = asyncio.create_task(self.request(provider, query, freshness))
                    running[task] = (order.index(provider), provider)
                if not running:
                    break
                timeout = None if deadline is None else max(0.0, deadline - monotonic())
                done, _ = await asyncio.wait(
                    running, timeout=timeout, return_when=asyncio.FIRST_COMPLETED
                )
                if not done:
                    break
                for task in done:
                    index, provider = running.pop(task)
                    try:
                        results = task.result()
                    except Exception as exc:
                        self.fixtures.save_error(provider, query, freshness, str(exc)[:200])
                        errors.append(str(exc)[:200])
                        continue
                    successful = True
                    if results:
                        found.append((index, results))
                        if deadline is None:
                            deadline = monotonic() + GRACE
        finally:
            for task in running:
                task.cancel()
            if running:
                await asyncio.gather(*running, return_exceptions=True)
        found.sort(key=lambda pair: pair[0])
        return [batch for _, batch in found], errors, successful

    def readers(self) -> list[str]:
        """Services that may read a search result the Mac couldn't, in the user's order."""
        if (
            self.values.get("web.reader_fallback", True) is False
            or self.fixtures.directory
            or self.fixtures.recording
        ):
            return []
        return [
            p
            for p in self.values.get("web.provider_order", [])
            if p in READERS and self.configured(p) and not self.limited(p)
        ]

    async def read(self, url: str) -> tuple[Page, str]:
        """Read a search result through a reader service. Never for links the user typed:
        callers only pass addresses a search service returned in this answer."""
        errors: list[str] = []
        for provider in self.readers():
            try:
                if provider == "ollama":
                    page = await ollama_read(str(self.values["web.ollama_api_key"]), url)
                else:
                    page = await exa_read(url)
                return page, READERS[provider]
            except asyncio.CancelledError:
                raise
            except RateLimited as exc:
                self.cooldowns[self.cooldown_key(provider)] = monotonic() + exc.seconds
                if "HTTP 402" in str(exc):
                    self.trouble[self.cooldown_key(provider)] = (monotonic(), str(exc))
                errors.append(str(exc))
            except (TimeoutError, httpx.TimeoutException):
                errors.append(READERS[provider] + " timed out")
            except httpx.HTTPError:
                errors.append(READERS[provider] + " couldn't connect")
            except Exception as exc:
                errors.append(str(exc)[:120] or READERS[provider] + " failed")
        raise ValueError("; ".join(errors) or "No reader available")

    async def search(
        self, queries: list[str], freshness: str
    ) -> tuple[list[list[SearchResult]], list[str]]:
        key = self.cache_key(queries, freshness)
        date = datetime.now(UTC)
        cached = await self.store.one(
            "SELECT results_json FROM search_cache WHERE key=? AND expires_at>?",
            (key, date.isoformat()),
        )
        if cached and not self.fixtures.recording:
            return [
                [SearchResult.model_validate(r) for r in batch]
                for batch in json.loads(str(cached["results_json"]))
            ], []
        batches = await asyncio.gather(*(self.query(q, freshness) for q in queries))
        results = [r for r, _ in batches]
        errors = [e for _, e in batches if e]
        if any(results):
            await self.store.execute(
                "INSERT OR REPLACE INTO search_cache VALUES (?,?,?)",
                (
                    key,
                    json.dumps([[r.model_dump() for r in batch] for batch in results]),
                    (date + timedelta(minutes=30)).isoformat(),
                ),
            )
        return results, errors
