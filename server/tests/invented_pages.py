"""Invented web pages for deep research: no bicycle, outlet or number here is real."""

import asyncio
import re
from typing import Any

from app.agent.loop import AgentRun
from app.schemas import SearchResult
from app.search.extract import Page

REQUEST = "Which electric cargo bike should our garden co-op buy for under $4,000?"
PLAN = """TITLE: Cargo bikes for a garden co-op
Q: Which electric cargo bikes under $4,000 carry at least 180 kg?
S: electric cargo bike under $4000 180 kg load
S: cargo bike payload comparison
Q: How far do they go with a full load?
S: cargo bike range full load test
Q: What do owners say goes wrong with them?
S: electric cargo bike common problems owners
"""

PAGES: dict[str, dict[str, Any]] = {
    "https://trail.example/cargo-bikes-compared": {
        "title": "Five electric cargo bikes compared",
        "site": "Trail Example",
        "date": "2026-10-04",
        "words": "electric cargo bike under $4000 load payload comparison range",
        "text": "The Larch 250 costs $3,690 and carries 210 kg. The Moss Carrier costs $3,290 and "
        "carries 180 kg. The Fennel Long costs $4,450 and carries 220 kg.",
    },
    "https://makers.example/larch-250": {
        "title": "Larch 250 | Larch Makers",
        "site": "Larch Makers",
        "date": "2026-05-12",
        "words": "larch cargo bike load payload 180 kg",
        "text": "The Larch 250 is rated for a load of 210 kg and has a 960 Wh battery. The frame "
        "has a ten year warranty.",
    },
    "https://ledger.example/full-load-range-test": {
        "title": "We rode six cargo bikes until the battery died",
        "site": "Example Ledger",
        "date": "2026-08-21",
        "words": "cargo bike range full load test battery",
        "text": "With a full load of 150 kg, the Larch 250 went 61 km and the Moss Carrier went "
        "44 km. In the cold both lost about a fifth of that.",
    },
    "https://post.example/what-breaks-on-cargo-bikes": {
        "title": "What breaks on cargo bikes",
        "site": "Example Post",
        "date": "2026-11-02",
        "words": "electric cargo bike common problems owners brakes spokes",
        "text": "Owners name rear spokes and brake pads first. On the Moss Carrier, 14 of 90 "
        "owners had replaced a rear wheel within two years.",
    },
    "https://wire.example/cargo-bike-grants": {
        "title": "Cities pay part of a cargo bike for community groups",
        "site": "Example Wire",
        "date": "2026-12-01",
        "words": "grant discount community group cargo bike 2026",
        "text": "Community groups can get back 25% of the price of a cargo bike, up to $900, until "
        "31 March 2027.",
    },
    "https://closed.example/cargo-bike-guide": {
        "title": "The cargo bike guide",
        "site": "Closed Example",
        "date": None,
        "words": "electric cargo bike under $4000 load range problems",
        "text": "",  # Never opens.
    },
}
pause = 0.0  # Seconds a search and a page take: browser tests set it, to see the steps.


async def find(host: AgentRun, query: str) -> tuple[list[SearchResult], list[str]]:
    await asyncio.sleep(pause)
    words = set(re.findall(r"[a-z0-9$]+", query.lower()))
    rows = []
    for url, page in PAGES.items():
        shared = len(words & set(page["words"].split()))
        if shared >= 2:
            rows.append((-shared, url, page))
    return [
        SearchResult(
            url=url,
            title=page["title"],
            snippet=page["text"][:120] or "A guide to cargo bikes.",
            site_name=page["site"],
            provider="SearXNG",
        )
        for _, url, page in sorted(rows, key=lambda row: row[:2])
    ], []


async def open_page(host: AgentRun, url: str) -> Page:
    await asyncio.sleep(pause)
    page = PAGES[url]
    if not page["text"]:
        raise ValueError("HTTP 403")
    return Page(
        url, page["title"], page["site"], page["date"], f"# {page['title']}\n\n{page['text']}"
    )
