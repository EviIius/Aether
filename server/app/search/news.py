"""What SearXNG's news engines return: how old a story is, and who published it.

General web search ranks pages that have been around for years above what happened today, so a
question about something recent asks the news engines too. The best of them can't limit results
by date, and SearXNG skips an engine that can't when a time range is set. So news is asked for
without one, and each story's own age decides here whether it's recent enough.

What SearXNG 2026.12 returns (checked on the Mac, 22 December 2026):
- Brave's news engine says "19 hours ago" in `pubdate`; Bing's says "2 days ago | CNET",
  "17h | CNBC" (for a wide topic) or "12/1/2026 | IGN" (month first) in `metadata`;
  `publishedDate` is usually empty for both.
- Wikinews answers with years-old stories about something else, dated by their last edit.
"""

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from ..schemas import SearchResult
from .merge import canonical

# How old a story may be. "1 day ago" covers anything up to two days.
HOURS = {"day": 48, "week": 8 * 24, "month": 32 * 24}
UNHELPFUL = {"wikinews"}
AGO = re.compile(r"\b(\d{1,3}|an?)\s+(minute|min|hour|hr|day|week|month|year)s?\s+ago\b", re.I)
SHORT = re.compile(r"^\s*(\d{1,3})\s?([mhd])\s*(?:\||$)")
SLASHED = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
MINUTES = {
    "minute": 1,
    "min": 1,
    "hour": 60,
    "hr": 60,
    "day": 1440,
    "week": 7 * 1440,
    "month": 30 * 1440,
    "year": 365 * 1440,
    "m": 1,
    "h": 60,
    "d": 1440,
}


# Topics so wide that the word alone finds shops and columns with it in their name.
WIDE = {
    "business",
    "economy",
    "entertainment",
    "finance",
    "health",
    "movies",
    "music",
    "politics",
    "science",
    "sport",
    "sports",
    "tech",
    "technology",
    "world",
}


def question(topic: str) -> str:
    """What to ask the news engines about a topic: "Business" alone finds a shop's opening."""
    return f"{topic} news" if topic.strip().lower() in WIDE else topic


def usable(row: Any) -> bool:
    """Whether a result has an address a person could open. Brave has scrambled its web links
    since 11 November 2026 (http:///go/v1/…), so those rows are no result at all."""
    if not isinstance(row, dict):
        return False
    try:
        return bool(canonical(str(row.get("url") or "")))
    except (ValueError, UnicodeError):
        return False


def published(row: dict[str, Any], now: datetime) -> tuple[datetime, bool] | None:
    """When a story came out, and whether that's known to the minute; None when not said."""
    for key in ("pubdate", "metadata"):
        text = str(row.get(key) or "")
        if ago := AGO.search(text) or SHORT.match(text):
            count = int(ago[1]) if ago[1].isdigit() else 1
            unit = ago[2].lower()
            return now - timedelta(minutes=count * MINUTES[unit]), MINUTES[unit] <= 60
        if date := SLASHED.search(text):
            try:
                return datetime(int(date[3]), int(date[1]), int(date[2]), tzinfo=now.tzinfo), False
            except ValueError:
                continue
    stamp = str(row.get("publishedDate") or "").strip()
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    exact = "T" in stamp and not stamp.endswith("T00:00:00")
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)), exact


def outlet(row: dict[str, Any]) -> str:
    """The publisher a news engine names: "CNET" in "2 days ago | CNET"."""
    _, bar, name = str(row.get("metadata") or "").partition(" | ")
    return re.sub(r"\s+on MSN$", "", name.strip())[:80] if bar else ""


def result(row: dict[str, Any], provider: str, now: datetime) -> SearchResult:
    when = published(row, now)
    return SearchResult(
        url=str(row["url"]),
        title=str(row.get("title") or row["url"]),
        snippet=str(row.get("content") or row.get("description") or ""),
        published_at=(
            when[0].isoformat(timespec="minutes") if when[1] else when[0].date().isoformat()
        )
        if when
        else None,
        provider=provider,
        site_name=outlet(row),
    )


def recent(
    rows: list[dict[str, Any]], provider: str, freshness: str, now: datetime | None = None
) -> list[SearchResult]:
    """The stories young enough for `freshness`, in the engines' order. A story that doesn't say
    when it came out is left out: it may be years old."""
    now = now or datetime.now(UTC)
    oldest = now - timedelta(hours=HOURS[freshness])
    found = []
    for row in rows:
        when = published(row, now)
        if when and when[0] >= oldest and str(row.get("engine")) not in UNHELPFUL:
            found.append(result(row, provider, now))
    return found
