"""Names and terms for notes: the user's own list of people, teams, systems and acronyms, with
the ways a transcript mishears them (Settings › Routines › Meeting notes).

A transcript says "Avary" where the user means Avery, or "seed bank" for SEEDBNK. The list
tells the model who and what these are. Only the entries a source actually mentions are sent,
so a long list costs nothing on a short call, and nothing in it leaves for a model that doesn't
run on this Mac (runs/generate.py checks).

One entry per line:

    # Garden co-op
    Avery: runs the budget (heard as "Avary", "Ivory")
    SEEDBNK: the seed inventory sheet (heard as "seed bank")

A line starting with # names a group for the lines under it. "- " bullets and **bold** are
ignored, so a list pasted from elsewhere mostly works. A group named "Me" or "About me" is
always sent: it says whose notes these are.

Frozen in tests/test_prompt_hashes.py ("office/terms.py header").
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

LIMIT = 20_000  # Characters the setting may hold.
SENT, SENT_CHARS = 60, 6_000  # At most this many entries, and characters, go to the model.
ALWAYS = {"me", "about me"}
HEADER = (
    "Names and terms (from the user's own list; only the entries this source mentions). Use "
    "these spellings and meanings where the source has the name or a misheard form of it and "
    "the context fits:"
)
QUOTED = re.compile(r"[\"“”]([^\"“”]{1,60})[\"“”]")


@dataclass
class Entry:
    group: str
    name: str
    line: str
    keys: list[str] = field(default_factory=list)


def plain(line: str) -> str:
    return re.sub(r"^\s*(?:[-*•]|\d{1,3}[.)])\s+", "", line).replace("**", "").strip()


def parse(text: str) -> list[Entry]:
    """Every entry in the list, in order, with the words that find it in a source."""
    group = ""
    entries: list[Entry] = []
    for raw in text[:LIMIT].splitlines():
        line = plain(raw)
        if not line:
            continue
        if line.startswith("#"):
            group = line.lstrip("#").strip()[:80]
            continue
        before = line.split("(", 1)[0]
        name = (before.split(":", 1)[0] if ":" in before else before).strip().rstrip(".")
        keys = {part.strip() for part in re.split(r"\s+(?:=|/)\s+|\s*=\s*", name)}
        keys.add(name)
        keys.update(quoted.strip() for quoted in QUOTED.findall(line))
        keys = {key for key in keys if len(key) >= 2}
        if keys:
            entries.append(Entry(group, name, line[:300], sorted(keys)))
    return entries


@lru_cache(maxsize=2048)
def pattern(key: str) -> re.Pattern[str]:
    """A whole-word match, plural allowed. Short keys ("AJ", "ADS") keep their case."""
    flags = 0 if len(key) <= 3 else re.IGNORECASE
    return re.compile(rf"(?<![\w]){re.escape(key)}(?:s|es|'s|’s)?(?![\w])", flags)


def mentioned(entries: list[Entry], source: str) -> list[Entry]:
    """The entries the source mentions, by name or misheard form, plus the "Me" group."""
    found = [
        entry
        for entry in entries
        if entry.group.lower() in ALWAYS or any(pattern(key).search(source) for key in entry.keys)
    ]
    kept: list[Entry] = []
    size = 0
    for entry in found:
        if len(kept) == SENT or size + len(entry.line) > SENT_CHARS:
            break
        kept.append(entry)
        size += len(entry.line)
    return kept


def block(entries: list[Entry]) -> str:
    if not entries:
        return ""
    lines = [HEADER]
    for entry in entries:
        lines.append(f"- {entry.line}" + (f" [{entry.group}]" if entry.group else ""))
    return "\n".join(lines)


def for_source(text: str, source: str) -> str:
    """The part of the user's list a source needs, ready for the system prompt; "" if none."""
    if not text.strip() or not source.strip():
        return ""
    return block(mentioned(parse(text), source))
