"""What a watch sees: on a page, the part it's about and what the shop's own data says; in the
news, the stories it hasn't seen. The model is only asked when something here is different."""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlsplit

from ..brief import desk
from ..schemas import Passage, SearchResult
from ..search.chunk import chunk
from ..search.extract import Page
from ..search.rank import rank, tokenize

PART = 6000  # Characters of a page the model reads: about 1,500 tokens.
WHOLE = 100_000  # And the ones compared with the last time, so a change anywhere counts.
LINES = 12  # Changed sentences shown each way.
SENTENCE = re.compile(r"\n+|(?<=[.!?])\s+")
SEEN = 300  # Headlines a news watch remembers.
SHOWN = 8  # New ones the model gets at once.
# Clocks and "5 minutes ago" change by themselves.
MOVING = re.compile(
    r"\b\d+\s*(?:seconds?|secs?|minutes?|mins?|hours?|hrs?)\s+ago\b|\b\d{1,2}:\d{2}(?::\d{2})?"
    r"(?:\s*[ap]\.?m\.?)?",
    re.I,
)


@dataclass
class Seen:
    """One look. `text` is what the next one is compared with."""

    pages: list[tuple[SearchResult, list[Passage]]] = field(default_factory=list)
    text: str = ""
    titles: list[str] = field(default_factory=list)
    changes: list[str] = field(default_factory=list)
    same: bool = False


def part(page: Page, what: str) -> list[Passage]:
    """The passages of a page that are about what's watched, in the page's order."""
    passages = chunk(page.url, page.text) if page.text else []
    chosen: list[Passage] = []
    used = 0
    for passage, _ in rank(passages, what, [page.url]) if passages else []:
        if used + len(passage.text) <= PART:
            chosen.append(passage)
            used += len(passage.text)
    if passages and not chosen:
        chosen = [passages[0].model_copy(update={"text": passages[0].text[:PART]})]
    return sorted(chosen, key=lambda passage: passage.ord)


def steady(text: str) -> str:
    return " ".join(MOVING.sub(" ", text).casefold().split())


def changed(before: str, after: str, what: str) -> list[str]:
    """The sentences that went, then the ones that came. When there are many, the ones that
    share the most words with what's watched."""
    old, new = (
        {key: part.strip() for part in SENTENCE.split(text) if (key := steady(part))}
        for text in (before, after)
    )
    wanted = set(tokenize(what))

    def most(sign: str, parts: list[str]) -> list[str]:
        ranked = sorted(parts, key=lambda part: -len(wanted & set(tokenize(part))))[:LINES]
        return [f"{sign} {part[:240]}" for part in parts if part in ranked]

    gone = [part for key, part in old.items() if key not in new]
    came = [part for key, part in new.items() if key not in old]
    return most("-", gone) + most("+", came)


def at_page(url: str, what: str, page: Page, facts: list[str], before: str) -> Seen:
    chosen = part(page, what)
    if facts:
        says = "For sale here, as the shop's own data says:\n" + "\n".join(facts)
        chosen.insert(0, Passage(source_url=url, ord=-1, text=says))
    text = "\n".join([*facts, page.text])[:WHOLE]
    changes = changed(before, text, what) if before else []
    result = SearchResult(
        url=url,
        title=page.title or urlsplit(url).hostname or url,
        site_name=page.site_name,
        published_at=page.published_at,
    )
    return Seen(
        pages=[(result, chosen)],
        text=text,
        changes=changes,
        same=bool(before) and not changes,
    )


def in_the_news(
    found: list[SearchResult], topic: str, before: list[str], now: datetime | None = None
) -> tuple[list[SearchResult], list[str]]:
    """The articles about it that weren't there before, the likeliest first, and every headline
    to remember. Only the same headline is the same news: "votes on it" and "voted for it" are
    alike, and the second is what's waited for."""
    now = now or datetime.now(UTC)
    words = frozenset(tokenize(topic)) - desk.GENERAL
    heard = {steady(title) for title in before}
    titles = [desk.headline(page.title)[:160] for page in found]
    fresh = [page for page, title in zip(found, titles, strict=True) if steady(title) not in heard]
    stories = [
        story
        for story in desk.stories(fresh, topic, now)
        # Engines let through what only touches on it.
        if desk.about(story, words) >= (0.6 if len(words) > 1 else 1)
    ]
    pages = [story.pages[0] for story in stories]
    pages += [page for story in stories for page in story.pages[1:]]
    return pages[:SHOWN], list(dict.fromkeys([*titles, *before]))[:SEEN]
