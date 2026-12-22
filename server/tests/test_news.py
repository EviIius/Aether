"""News through SearXNG's news engines, and rows no one could open.

The rows follow what SearXNG 2026.12 returned on the Mac on 22 December 2026, with invented
stories and addresses."""

from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI

from app.search import news
from app.search.fixtures import Fixtures
from app.search.providers import Providers
from tests.test_chat import chat_app  # noqa: F401

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
SCRAMBLED = "http:///go/v1/AU0DsIt_ag7xaypy6AEmaQ7CeLpxagCtaBFq2b4RgHKpLukyQuei3DTw8wqnxcCOF3Jk"


def brave(title: str, host: str, ago: str) -> dict[str, Any]:
    return {
        "url": f"https://{host}/2026/story",
        "title": title,
        "content": f"{title} in more words.",
        "engine": "brave.news",
        "metadata": "",
        "pubdate": ago,
        "publishedDate": None,
    }


def bing(title: str, host: str, metadata: str) -> dict[str, Any]:
    return {
        "url": f"https://{host}/story",
        "title": title,
        "content": f"{title} ...",
        "engine": "bing news",
        "metadata": metadata,
        "publishedDate": None,
    }


def test_a_storys_age_and_publisher_are_read_from_what_the_engines_say() -> None:
    def when(**row: Any) -> str | None:
        return news.result({"url": "https://a.example/x", **row}, "SearXNG", NOW).published_at

    assert when(pubdate="19 hours ago") == "2026-12-21T17:00+00:00"
    assert when(metadata="53 minutes ago | Example Post") == "2026-12-22T11:07+00:00"
    assert when(pubdate="1 day ago") == "2026-12-21"
    assert when(metadata="2 days ago | Example Post") == "2026-12-20"
    assert when(metadata="12/1/2026 | Example Post") == "2026-12-01"
    assert when(metadata="13/40/2026 | Example Post") is None
    # What Bing says for a wide topic.
    assert when(metadata="17h | Example Post") == "2026-12-21T19:00+00:00"
    assert when(metadata="40m | Example Post") == "2026-12-22T11:20+00:00"
    assert when(metadata="3d | Example Post") == "2026-12-19"
    assert when(metadata="5G | Example Post") is None and when(metadata="4 many") is None
    assert when(publishedDate="2026-12-21T17:23:02") == "2026-12-21T17:23+00:00"
    assert when(pubdate="2026-11-06 00:00:00", publishedDate="2026-11-06T00:00:00") == "2026-11-06"
    assert when() is None
    assert news.outlet({"metadata": "15 hours ago | Example Wire on MSN"}) == "Example Wire"
    assert news.outlet({"metadata": "Example"}) == "" and news.outlet({}) == ""


def test_a_wide_topic_is_asked_about_as_news() -> None:
    assert news.question("Business") == "Business news"
    assert news.question("Kiln business") == "Kiln business"
    assert news.question("World news") == "World news"


def test_only_recent_stories_that_say_so_are_kept() -> None:
    rows = [
        brave("New kiln opens", "kiln.example", "10 hours ago"),
        brave("Old kiln closes", "old.example", "5 days ago"),
        bing("Kiln prices fall", "prices.example", "1 day ago | Example Ledger"),
        bing("A kiln guide", "guide.example", ""),  # No date: it may be years old.
        {
            **brave("Something else entirely", "wiki.example", ""),
            "engine": "wikinews",
            "publishedDate": "2026-12-22T02:22:11",
        },
    ]

    def titles(freshness: str) -> list[str]:
        return [r.title for r in news.recent(rows, "SearXNG", freshness, NOW)]

    assert titles("day") == ["New kiln opens", "Kiln prices fall"]
    assert titles("week") == ["New kiln opens", "Old kiln closes", "Kiln prices fall"]


def test_an_address_without_a_host_is_no_result() -> None:
    assert not news.usable({"url": SCRAMBLED}) and not news.usable({}) and not news.usable("x")
    assert news.usable({"url": "https://example.org/a"})


@pytest.fixture
def searx() -> Any:
    with respx.mock:
        yield respx.get("http://searx.test/search")


async def test_scrambled_links_never_take_a_place_in_the_top_ten(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    searx: Any,
) -> None:
    app, _, _ = chat_app
    values = {"web.provider_order": ["searxng"], "web.searxng_url": "http://searx.test"}
    service = Providers(app.state.store, values, Fixtures())
    good = [{"url": f"https://site{n}.example/", "title": f"Page {n}"} for n in range(12)]
    mixed = [row for n in range(12) for row in ({"url": SCRAMBLED, "title": "Gone"}, good[n])]
    searx.mock(return_value=httpx.Response(200, json={"results": mixed}))
    found = await service.request("searxng", "fact", "any")
    assert [r.title for r in found] == [f"Page {n}" for n in range(10)]
    assert len(searx.calls) == 1  # Nothing recent was asked for: no news.
    # Nothing but scrambled links counts as no results, so the next service gets its turn.
    searx.mock(return_value=httpx.Response(200, json={"results": mixed[:1]}))
    assert await service.request("searxng", "fact", "any") == []


async def test_something_recent_asks_the_news_engines_without_a_time_limit(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    searx: Any,
) -> None:
    app, _, _ = chat_app
    values = {"web.provider_order": ["searxng"], "web.searxng_url": "http://searx.test"}
    service = Providers(app.state.store, values, Fixtures())
    asked: list[dict[str, str]] = []
    broken: set[str] = set()

    def answer(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        asked.append(params)
        if params["categories"] in broken:
            return httpx.Response(500)
        if params["categories"] == "news":
            return httpx.Response(
                200,
                json={
                    "results": [
                        brave("New kiln opens", "kiln.example", "10 minutes ago"),
                        brave("Old kiln closes", "old.example", "9 days ago"),
                    ]
                },
            )
        return httpx.Response(
            200, json={"results": [{"url": "https://guide.example/", "title": "A kiln guide"}]}
        )

    searx.mock(side_effect=answer)
    found = await service.request("searxng", "kilns", "week")
    assert [r.title for r in found] == ["New kiln opens", "A kiln guide"]
    assert found[0].published_at
    by_category = {params["categories"]: params for params in asked}
    assert by_category["general"]["time_range"] == "week"
    assert "time_range" not in by_category["news"]

    # Either half stands on its own; with both down, the failure is said.
    broken.add("news")
    assert [r.title for r in await service.request("searxng", "kilns", "day")] == ["A kiln guide"]
    broken.clear()
    broken.add("general")
    assert [r.title for r in await service.request("searxng", "kilns", "day")] == ["New kiln opens"]
    broken.add("news")
    with pytest.raises(ValueError, match="returned an error"):
        await service.request("searxng", "kilns", "day")


async def test_a_watch_asks_only_searxng_and_takes_nothing_for_an_answer(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    searx: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It looks every hour: the services that count or cost a search are left out."""
    app, _, _ = chat_app
    values = {"web.provider_order": ["searxng", "ddgs"], "web.searxng_url": "http://searx.test"}
    service = Providers(app.state.store, values, Fixtures())
    others: list[str] = []

    async def search(queries: list[str], freshness: str) -> tuple[list[Any], list[str]]:
        others.append(freshness)
        return [], []

    monkeypatch.setattr(service, "search", search)
    rows = [
        brave("New kiln opens", "kiln.example", "10 minutes ago"),
        brave("Kiln school grows", "school.example", "4 days ago"),
        brave("Old kiln closes", "old.example", "9 days ago"),
    ]
    searx.mock(return_value=httpx.Response(200, json={"results": rows}))
    found, _ = await service.news("kilns", sparing=True)
    assert [r.title for r in found] == ["New kiln opens", "Kiln school grows"]
    searx.mock(return_value=httpx.Response(200, json={"results": rows[2:]}))
    assert await service.news("kilns", sparing=True) == ([], []) and others == []
    # The brief, once a day, asks on.
    await service.news("kilns")
    assert others == ["day", "week"]
    # SearXNG down is trouble, not silence. Not set up at all, one search has to do.
    searx.mock(return_value=httpx.Response(500))
    found, errors = await service.news("kilns", sparing=True)
    assert (found, len(errors)) == ([], 1) and len(others) == 2
    service.values["web.provider_order"] = ["ddgs"]
    await service.news("kilns", sparing=True)
    assert others == ["day", "week", "week"]
