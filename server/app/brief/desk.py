"""The news desk: which stories a brief gets, chosen by rules, not by a model.

Engines return one row per page, so one event fills a list ten times over. Rows whose
headlines say the same thing become one story; how many outlets carry it, how fresh it is, how
much of the topic it's about and where the engines ranked it decide its place. What an earlier
day's brief already told is left out, unless something new has happened (a different
headline). A few more than the brief tells go to the model, which is the better judge of what
matters among them. Tuned on real result lists (22 December 2026).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlsplit

from ..schemas import SearchResult
from ..search.news import WIDE
from ..search.rank import tokenize

MOST = 5  # Stories a topic gives the model to choose from.
MOST_WIDE = 8  # "Business", "World": the engines' order says little about what matters.
# Pages a reader rarely gets past: the same story from another outlet is read first.
CLOSED = {
    "barrons.com",
    "bloomberg.com",
    "economist.com",
    "ft.com",
    "msn.com",
    "nytimes.com",
    "seekingalpha.com",
    "theinformation.com",
    "wsj.com",
}
# Headlines that sell or rank rather than tell, unless the topic itself is about that.
FILLER = re.compile(
    r"\b\d+ (?:of the )?best\b|^(?:the )?best\b|\btop \d+\b|\bbest\b.*\bdeals?\b|"
    r"^(?:the )?\d{1,2} (?:[\w'\u2019-]+ ){0,4}(?:apps|books|companies|deals|films|gadgets|games|"
    r"gifts|llms|models|movies|products|reasons|shows|stocks|things|tips|tools|ways)\b|"
    r"(?:\$\d[\d.,]*|\d+ ?%) off\b|\bdiscount\b|\bhonest (?:answer|take|review)\b|"
    r"\b(?:christmas|holiday|black friday|cyber monday|prime day|weekend|last-minute) deals?\b|"
    r"\b(?:coupons?|promo codes?|gift guide|buying guide|where to buy|how to (?:watch|buy|get)|"
    r"price (?:target|prediction)|horoscopes?|wordle|sponsored)\b|"
    r"\bstock (?:out|under)performs\b|"
    # A page of news, not a story.
    r"\bnews (?:at (?:\d|noon|midday|five|six|ten)|briefs?|digest|headlines|roundup|summary)\b|"
    r"\bpress digest\b|\bnewsletter\b",
    re.I,
)
# What a company says about itself, sent to every paper.
PRESS = re.compile(
    r"/(?:press|news)-releases?/|"
    r"//(?:www\.)?(?:accesswire|businesswire|einpresswire|globenewswire|openpr|prnewswire)\.",
    re.I,
)
# Words of a topic that good stories about it seldom say: "World news", "Business".
GENERAL = frozenset(tokenize(" ".join(("news", *sorted(WIDE)))))
SHOPPING = re.compile(r"\b(?:best|deals?|coupons?|prices?|buy|gifts?)\b", re.I)
PUBLISHER = re.compile(r"\s+(?:[|\u2013\u2014]|-(?=\s))\s*[^|\u2013\u2014-]{2,40}$")
SECTION = re.compile(r"\s+\|\s*[^|]{0,40}$")


def headline(title: str) -> str:
    """A title without the publisher, and the section, some pages add at its end ("… | US news |
    Example Post")."""
    title = title.strip()
    for ending in (PUBLISHER, SECTION):
        short = ending.sub("", title).strip()
        title = short if len(short) >= 20 else title
    return title


def gist(title: str, topic: str = "") -> frozenset[str]:
    """The words that tell one headline from another within a topic."""
    return frozenset(tokenize(headline(title))) - frozenset(tokenize(topic))


def alike(a: frozenset[str], b: frozenset[str]) -> bool:
    """Whether two headlines tell the same story: they share at least half the shorter one."""
    shared = len(a & b)
    return shared >= 2 and shared * 2 >= min(len(a), len(b))


@dataclass
class Story:
    """One event, from the outlet that ranked best, with the others that carry it."""

    rank: int
    gist: frozenset[str]
    pages: list[SearchResult] = field(default_factory=list)

    def published(self) -> datetime | None:
        moments = [m for p in self.pages if (m := moment(p.published_at))]
        return max(moments) if moments else None

    def order(self) -> list[SearchResult]:
        """The pages to try reading, the ones that usually open first."""
        return sorted(self.pages, key=lambda page: host(page.url) in CLOSED)


def host(url: str) -> str:
    name = (urlsplit(url).hostname or "").removeprefix("www.")
    return next((site for site in CLOSED if name == site or name.endswith("." + site)), name)


def moment(stamp: str | None) -> datetime | None:
    if not stamp:
        return None
    try:
        parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def about(story: Story, words: frozenset[str]) -> float:
    """How many of the topic's words a story has, from 0 to 1: engines ranking a list of news
    let through stories that only touch on it."""
    page = story.pages[0]
    found = frozenset(tokenize(f"{page.title} {page.snippet}"))
    return len(words & found) / len(words) if words else 1.0


def says(page: SearchResult) -> str:
    """What the search result says about its story. Some engines give the page's menu or its
    list of other stories instead ("A look back · Where is the sleigh"): words that share
    nothing with the headline."""
    shared = len(gist(page.title) & frozenset(tokenize(page.snippet)))
    listed = page.snippet.count(" \u00b7 ") >= 2
    return page.snippet if shared >= (3 if listed else 1) else ""


def score(story: Story, topic: str, now: datetime) -> float:
    value = 1 / (10 + story.rank)
    value *= 0.5 + 0.5 * about(story, frozenset(tokenize(topic)) - GENERAL)
    value *= 1 + 0.5 * min(4, len({host(p.url) for p in story.pages}) - 1)
    out = story.published()
    if out is not None:
        hours = (now - out).total_seconds() / 3600
        value *= 1.3 if hours <= 24 else 1.0 if hours <= 48 else 0.7
    if FILLER.search(story.pages[0].title) and not SHOPPING.search(topic):
        value *= 0.4
    if PRESS.search(story.pages[0].url):
        value *= 0.4
    return value


def stories(
    results: Iterable[SearchResult],
    topic: str,
    now: datetime,
    told: Iterable[SearchResult] = (),
) -> list[Story]:
    """The stories worth telling about a topic, best first. `told` is what earlier briefs, or
    this brief's other topics, already used."""
    before = [(page.url, gist(page.title, topic)) for page in told]
    urls = {url for url, _ in before}
    found: list[Story] = []
    for rank, page in enumerate(results):
        words = gist(page.title, topic)
        if page.url in urls or any(alike(words, old) for _, old in before):
            continue
        urls.add(page.url)
        same = next((story for story in found if alike(words, story.gist)), None)
        if same:
            same.pages.append(page)
        else:
            found.append(Story(rank, words, [page]))
    found.sort(key=lambda story: -score(story, topic, now))
    return found[: MOST_WIDE if topic.strip().lower() in WIDE else MOST]
