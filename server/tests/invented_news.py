"""Invented news and weather for the daily brief's tests: no story, name or outlet is real."""

from datetime import UTC, datetime, timedelta
from typing import Any

from app.agent.loop import AgentRun
from app.schemas import SearchResult
from app.search.extract import Page
from app.search.news import recent


def row(title: str, site: str, ago: str, text: str, outlet: str = "") -> dict[str, Any]:
    slug = "-".join(title.lower().replace(",", "").split()[:6])
    return {
        "url": f"https://{site}/{slug}",
        "title": title,
        "content": text,
        "engine": "bing news" if outlet else "brave.news",
        "metadata": f"{ago} | {outlet}" if outlet else "",
        "pubdate": "" if outlet else ago,
    }


STORIES: dict[str, list[dict[str, Any]]] = {
    "Small AI models": [
        row(
            "The 9 best laptops for Larkspur this winter",
            "shop.example",
            "2 hours ago",
            "Our favourite laptop deals of the week.",
        ),
        row(
            "Larkspur 3 runs on a laptop and beats its bigger sibling",
            "wire.example",
            "3 hours ago",
            "Larkspur 3 needs 6 GB of memory and scored 81 on the shared reading test, four "
            "points above the model it replaces.",
            "Example Wire",
        ),
        row(
            "Larkspur 3 beats bigger sibling while it runs on a laptop | Daily Example",
            "daily.example",
            "4 hours ago",
            "The small model needs 6 GB of memory.",
        ),
        row(
            "Finch, a model that reads charts, gets open weights",
            "ledger.example",
            "9 hours ago",
            "The Finch team published the weights on Monday under a licence that allows "
            "commercial use.",
            "Example Ledger",
        ),
        row(
            "Model makers agree on one shared safety test",
            "post.example",
            "1 day ago",
            "Six laboratories will publish their scores on the same test from March.",
            "Example Post",
        ),
        row("An old story about Larkspur 1", "old.example", "9 days ago", "Long ago."),
    ],
    "Data rules for banks": [
        row(
            "Banks get until June to show where their data comes from",
            "post.example",
            "11 hours ago",
            "The invented Harbor Authority moved the deadline from March to 30 June and dropped "
            "the yearly audit for banks with under 500 staff.",
            "Example Post",
        ),
        row(
            "Tern Credit Union fined 2 million over missing records",
            "ledger.example",
            "20 hours ago",
            "The fine covers 14 months in which transfers were kept without their origin.",
        ),
    ],
    "Rooftop gardens": [],
}


async def find(host: AgentRun, topic: str) -> tuple[list[SearchResult], list[str]]:
    if topic == "Unreachable":
        return [], ["SearXNG isn't running"]
    return recent(STORIES.get(topic, []), "SearXNG", "week", datetime.now(UTC)), []


async def open_page(host: AgentRun, url: str) -> Page:
    """Every page opens except Example Wire's, whose story another outlet carries too."""
    if "wire.example" in url:
        raise ValueError("HTTP 403")
    found = next(r for rows in STORIES.values() for r in rows if r["url"] == url)
    return Page(url, found["title"], "", None, f"# {found['title']}\n\n{found['content']}")


def weather(name: str = "Denver, CO", first: str = "light snow", then: str = "cloudy") -> Any:
    """Two degrees below freezing with snow until 14:00, or `first` all day when `then` is it."""

    async def look(base_url: str, place: str) -> list[dict[str, Any]]:
        if place == "Nowhere":
            return []
        where = {
            "name": name,
            "latitude": 39.74,
            "longitude": -104.99,
            "country_code": "US",
            "timezone": "America/Denver",
        }

        def item(celsius: float, sky: str, at: str | None = None) -> dict[str, Any]:
            return {
                "location": where,
                "temperature": {"val": celsius, "unit": "°C"},
                "condition": sky,
                "feels_like": {"val": celsius - 4, "unit": "°C"},
                "datetime": {"datetime": at} if at else None,
            }

        now = datetime.now(UTC)
        hours = [
            now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=h) for h in range(40)
        ]
        return [
            {
                "service": "duckduckgo weather",
                "current": item(-2.0, first),
                "forecasts": [
                    item(
                        -2.0 + index % 6,
                        first if index < 4 else then,
                        hour.isoformat().replace("+00:00", "Z"),
                    )
                    for index, hour in enumerate(hours)
                ],
            }
        ]

    return look
