"""An invented shop, council and class for watches: no bicycle, vote or place here is real."""

import asyncio
import json
import re
from typing import Any
from urllib.parse import urlsplit

from app.schemas import SearchResult
from app.search.extract import Page
from app.search.fetch import RawPage
from app.watch.reading import words_of

BIKE = "https://larch.example/bikes/larch-250"
CLASS = "https://harbor.example/spring-pottery"  # Says nothing until a browser draws it.
WHAT = "Tell me when the Larch 250 is back in stock"
VOTE = "Tell me when the city council decides on the Elm Street bike lane"


def story(title: str, text: str, site: str = "post.example", day: str = "22") -> SearchResult:
    return SearchResult(
        url=f"https://{site}/" + re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-"),
        title=title,
        site_name=site,
        snippet=text,
        published_at=f"2026-12-{day}T08:00:00+00:00",
    )


def public(url: str) -> None:
    """Every invented site is on the public web, and nothing else is."""
    if not (urlsplit(url).hostname or "").endswith(".example"):
        raise ValueError("not a public address")


class Shop:
    """What the pages say now. A test changes it, and counts who looked."""

    def __init__(self) -> None:
        self.stock, self.price, self.others = "OutOfStock", "3690.00", "Moss Carrier, $2,990."
        self.registration = "Dates will be announced soon."
        self.problem = ""
        self.stories: list[SearchResult] = []
        self.looks: list[tuple[str, bool]] = []
        self.pause: Any = None
        self.seconds = 0.0  # What a look takes: browser tests set it, to see it at work.

    def html(self, url: str, draw: bool) -> str:
        if url == CLASS:
            says = self.registration if draw else "Loading the class."
            return (
                "<html><head><title>Spring pottery class</title></head><body><main><h1>Spring "
                f"pottery class</h1><p>{says}</p><p>The class has twelve places and costs $180. "
                "It meets in the old harbor hall on ten Tuesday evenings, with all the clay and "
                "glazes you need. Bring an apron and shoes that may get dirty.</p></main></body>"
                "</html>"
            )
        thing = {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": "Larch 250",
            "offers": {
                "@type": "Offer",
                "availability": f"https://schema.org/{self.stock}",
                "price": self.price,
                "priceCurrency": "USD",
            },
        }
        return (
            "<html><head><title>Larch 250 electric cargo bike</title><meta property='og:site_name'"
            f" content='Larch'><script type='application/ld+json'>{json.dumps(thing)}</script>"
            "</head><body><main><h1>Larch 250</h1><p>The Larch 250 carries 210 kg and comes with "
            "a 75 Nm motor and a battery for 60 km. Two children fit in the box, or a week of "
            "shopping for the garden co-op.</p><p>Delivery in 5 to 8 days, and free returns "
            f"within 30 days.</p><p>You may also like: {self.others}</p></main></body></html>"
        )

    async def read(self, url: str, draw: bool = False) -> tuple[Page, list[str], bool]:
        self.looks.append((url, draw))
        await asyncio.sleep(self.seconds)
        if self.pause:
            await self.pause.wait()
        if self.problem:
            raise ValueError(self.problem)
        raw = RawPage(url, self.html(url, draw).encode(), "text/html; charset=utf-8")
        return *(await words_of(raw)), draw

    async def news(self, store: Any, values: Any, fixtures: Any, topic: str) -> list[SearchResult]:
        self.looks.append((topic, False))
        await asyncio.sleep(self.seconds)
        if self.problem:
            raise ValueError(self.problem)
        return list(self.stories)


def watch_text(system: str, prompt: str) -> str:
    """What a small model answers for a watch: a name and search words, or how things stand."""
    if "TITLE:" in system:
        words = re.sub(r"(?i)^(?:tell|let) me (?:know )?(?:when|if)\s+(?:the\s+)?", "", prompt)
        name = " ".join(words.split()[:6])
        return f"TITLE: {name[:1].upper()}{name[1:]}\nSEARCH: {name}"
    before = re.search(r"How it stood the last time, .*? [AP]M: (.*)", prompt)
    last = before[1] if before else ""
    offer = re.search(r"Larch 250: ([A-Z][a-z ]+), ([\d.]+) USD", prompt.split("The page now:")[-1])
    if offer:
        now = f"{offer[1]}, ${float(offer[2]):,.0f}"
        if offer[1] == "In stock" and not last.startswith("In stock"):
            return (
                f"**NOW:** {now}\n**TELL:** Yes\nHEAD: back in stock\nSAY: The Larch 250 is in "
                f"stock at ${float(offer[2]):,.0f} [1]. Delivery takes 5 to 8 days [1]."
            )
        return f"NOW: {now} [1]\nTELL: no"
    if opens := re.search(r"Registration opens [A-Z][a-z]+ \d+", prompt.split("page now:")[-1]):
        return f"NOW: {opens[0]}\nTELL: yes\nHEAD: The date is out\nSAY: {opens[0]} at 9 AM [1]."
    if "Dates will be announced" in prompt:
        return "NOW: Dates not announced\nTELL: no"
    if "approves" in prompt:
        n = re.search(r'id="(\d+)" title="[^"]*approves', prompt)
        label = f"[{n[1]}]" if n else ""
        return (
            f"NOW: Approved 7 to 2\nTELL: yes\nHEAD: The council said yes\nSAY: The vote was 7 "
            f"to 2, and work starts in April {label}."
        )
    if "debates" in prompt:
        return "NOW: Vote planned for January 12\nTELL: no"
    return "NOW: ?\nTELL: no"
