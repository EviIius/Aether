"""What the model says about a look, read from its lines, and what Aether tells the user."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from ..schemas import RoutineSchedule, WatchState
from ..search import citations
from .prompt import STANDING

LINE = re.compile(r"^[\s*#>-]*(NOW|TELL|HEAD|SAY)\b[\s*]*[:.–-][\s*]*(.*)$", re.I)
SETUP_LINE = re.compile(r"^[\s*#>-]*(TITLE|SEARCH)\b[\s*]*[:.–-][\s*]*(.*)$", re.I)
UNSAID = re.compile(r"\b(?:page|sources?)\b.*\b(?:doesn['’]t|does not|don['’]t|do not)\s+say", re.I)
ANYTHING = "Tell me when something on this page changes"
HERE = "\0"
CADENCE = {15: "every 15 minutes", 60: "every hour", 360: "every 6 hours", 1440: "once a day"}


# "https://…", "www.…", or a name with a path. "next.js 17" isn't an address.
ADDRESS = re.compile(r"https?://\S+|www\.\S+|(?<![\w@.-])(?:[a-z0-9-]+\.)+[a-z]{2,}/\S*", re.I)
OFTEN = re.compile(
    r"[\s,;(]*\b(?:(?:look|check)(?:ing)?\s+(?:it\s+)?)?(?:"
    r"every\s+(?:(\d{1,4})\s*)?(minutes?|mins?|hours?|hrs?|days?)|(hourly|daily)|"
    r"once\s+(?:an?|per)\s+(hour|day))\b[)]?",
    re.I,
)
ONCE = re.compile(r"[\s,;(]*\b(?:(?:just|only)\s+once|once\s+only)\b[)]?", re.I)


@dataclass
class Asked:
    """A watch as it's asked for in a message."""

    what: str
    url: str | None
    every: int | None  # Minutes, when it's said.
    once: bool


def asked(text: str) -> Asked:
    """What to watch for, where, and how often, from what was typed."""
    address = ADDRESS.search(text)
    url = address[0].rstrip(".,;:!?'\")]}>") if address else None
    # The address steps aside meanwhile: "…/daily" isn't how often.
    rest = text.replace(url, HERE, 1) if url else text
    minutes: int | None = None
    if often := OFTEN.search(rest):
        unit = (often[2] or often[3] or often[4]).lower()
        each = 1 if unit.startswith("min") else 1440 if unit.startswith("da") else 60
        minutes = min(1440, max(15, int(often[1] or 1) * each))
        rest = rest[: often.start()] + " " + rest[often.end() :]
    once = bool(ONCE.search(rest))
    before, address_at, after = ONCE.sub(" ", rest).partition(HERE)
    if not address_at:
        rest = before
    elif not after.strip(
        " .,;:!?'\")]}>\n"
    ):  # At the end, with what led to it: "…, see https://…".
        rest = re.sub(r"[\s,;:(<-]+(?:(?:at|here|on|from|see)[\s:]*)?$", "", before + " ")
    else:
        rest = f"{before}this page{after}" if before.strip() else after
    rest = re.sub(r"\s+([.,;:!?])", r"\1", " ".join(rest.split())).strip(" .,;:-")
    rest = re.sub(r"^(?:and|then|please)\s+", "", rest, flags=re.I)
    what = rest[:1].upper() + rest[1:] if len(rest) >= 3 else ANYTHING
    return Asked(what, url, minutes, once)


@dataclass
class Verdict:
    now: str  # How it stands, in a few words: "Out of stock, $449".
    tell: bool = False
    head: str = ""  # What happened, in a few words.
    say: str = ""  # The details, with their sources.

    @property
    def unsaid(self) -> bool:
        return self.now == "?" or bool(UNSAID.search(self.now))


def tidy(text: str) -> str:
    return " ".join(text.replace("**", "").replace("`", "").split()).strip(' "“”.')


def verdict(text: str, sources: int) -> Verdict | None:
    """The model's lines, or None when they can't be used."""
    said: dict[str, str] = {}
    last = ""
    for line in text.splitlines():
        match = LINE.match(line)
        if match:
            last = match[1].upper()
            said.setdefault(last, match[2].strip())
        elif last == "SAY" and line.strip():
            said["SAY"] += " " + line.strip()
    now = citations.renumber(tidy(said.get("NOW", "")), {})[:120]
    if not now or not said.get("TELL"):
        return None
    say = citations.normalize(" ".join(said.get("SAY", "").replace("**", "").split()), sources)
    if say and sources == 1:  # Its label once, at the end: there's nothing to tell apart.
        say = f"{citations.renumber(say, {}).strip().rstrip('.')} [1]."
    tell = said["TELL"].strip(" *").lower().startswith("yes") and bool(say)
    head = citations.renumber(tidy(said.get("HEAD", "")), {})[:100] or now
    return Verdict(now, tell, head[:1].upper() + head[1:], say)


def setup(text: str, what: str) -> tuple[str, str]:
    """A name for the watch, and what to search the news for."""
    said = {m[1].upper(): tidy(m[2]) for line in text.splitlines() if (m := SETUP_LINE.match(line))}
    return said.get("TITLE", "")[:60], (said.get("SEARCH") or what)[:120]


def every(minutes: int) -> str:
    hours = f"every {minutes // 60} hours" if minutes % 60 == 0 else f"every {minutes} minutes"
    return CADENCE.get(minutes, hours)


def site(url: str) -> str:
    return (urlsplit(url).hostname or url).removeprefix("www.")


def begun(
    seen: Verdict | None,
    url: str | None,
    topic: str,
    minutes: int,
    once: bool,
    phone: bool,
    found: int,
) -> str:
    """What the first look found."""
    often = every(minutes)
    if seen and seen.tell:
        after = (
            "That's what you asked for, so I've stopped looking."
            if once
            else f"I'll keep looking {often}, and tell you when it happens again."
        )
        return f"**It's already so: {seen.head}.** {seen.say}\n\n{after}"
    said = seen is not None and not seen.unsaid
    label = "".join(["[1]", "[2]"][:found]) if said else ""
    # Its source opens the page; without one, the address does.
    page = f"[{site(url)}]({url})" if url and not label else site(url) if url else ""
    where = page or f"the news on {topic}"
    if seen is None:
        now = "There's nothing about it yet."
    elif not said:
        now = "It doesn't say how that stands right now."
    else:
        now = f"Right now: {seen.now}. {label}".rstrip()
    where_told = "here and on your phone" if phone else "here"
    after = " Then I stop looking." if once else ""
    return (
        f"I'm watching {where} for this. {now}\n\n"
        f"I'll look {often}, and tell you {where_told} when it happens.{after}"
    )


def happened(seen: Verdict, once: bool) -> str:
    after = "\n\nThat's what you asked for, so I've stopped looking." if once else ""
    return f"**{seen.head}.** {seen.say}{after}"


REASONS = (
    (re.compile(r"HTTP (?:404|410)"), "that page isn't there any more"),
    (re.compile(r"HTTP (?:401|403|429)|blocked"), "the site doesn't let Aether in"),
    (re.compile(r"HTTP 5"), "the site has a problem of its own, or doesn't let Aether in"),
    (re.compile(r"JavaScript|readable text"), "there's no text on it that Aether can read"),
    (re.compile(r"timed out|timeout", re.I), "it took too long to open"),
    (re.compile(r"public address"), "it isn't a public web page"),
)


def reason(problem: str) -> str:
    """Why a look didn't work, for a person."""
    return next((words for sign, words in REASONS if sign.search(problem)), "it didn't open")


def blind(url: str | None, topic: str, problem: str, minutes: int, first: bool) -> str:
    """The page can't be read: said at the start, or once when it has been so for a while."""
    what = f"[{site(url)}]({url})" if url else f"the news on {topic}"
    why = reason(problem)
    lead = f"I couldn't look at {what}: {why}." if first else f"I can't look at {what} now: {why}."
    hint = (
        " If it stays that way, change the watch and leave the address empty: then I follow the "
        "news on it instead."
        if url
        else ""
    )
    return f"{lead} I'll keep trying {every(minutes)}.{hint}"


def clock(moment: str) -> str:
    """ "today at 10:05 AM", for the model, which knows today's date."""
    at, today = datetime.fromisoformat(moment).astimezone(), datetime.now().astimezone()
    day = "today" if at.date() == today.date() else f"on {at:%A, %B %-d}"
    return f"{day} at {at:%-I:%M %p}"


def standing(row: dict[str, Any]) -> str:
    """What the model has to know about the watch whose chat it answers in."""
    watch = WatchState.model_validate_json(str(row["watch_json"]))
    minutes = RoutineSchedule.model_validate_json(str(row["schedule_json"])).every or 60
    if row["enabled"]:
        state = ["it's on"]
    elif watch.once and watch.told_at:
        state = ["it's off, because the user wanted to be told once and was"]
    else:
        state = ["the user switched it off"]
    if not watch.checked_at:
        state.append("it hasn't looked yet")
    elif watch.problem:
        state.append(f"its last look {clock(watch.checked_at)} didn't work: {watch.problem}")
    else:
        saw = f" and saw: {watch.now}" if watch.now else ""
        state.append(f"it last looked {clock(watch.checked_at)}{saw}")
    state.append(
        f"it last told the user {clock(watch.told_at)}"
        if watch.told_at
        else "it hasn't happened yet"
    )
    return STANDING.format(
        where=watch.url or "the news", often=every(minutes), what=watch.what, state="; ".join(state)
    )
