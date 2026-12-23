"""A close reading of a transcript before notes are written from it (SPEC §F14).

The first call thinks, and puts down in keywords who is on the call, who said what, who took on
which action and which names were misheard. The second writes the notes from the transcript and
those findings, without thinking again. One call that did both thought for twice as long, planned
every line of the notes on the way, and mixed up more speakers.

Frozen in tests/test_prompt_hashes.py ("office/reading.py close reading").
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Literal

from ..schemas import ModelInfo

READ = """Read this transcript closely for the person who will write the notes on it, and put \
down your findings in keywords, {limit} words at most. Don't write the notes. Begin with the line \
"Kind: training" when someone shows step by step how work is done (a training, a walkthrough, a \
handover), or "Kind: meeting" for anything else.

## People
The sides of the call (usually one presents and the other asks), each called what it is, such as \
the platform team, and who speaks for each, with the words that show it. Then who is only talked \
about, and who they are.

## Points
In the order they came up, one line for each point that matters: the side that says it, or a name \
where the words make that plain, then the point; for a question, the answer too. Keep every \
number, date and name.

## Actions
One line each: the action; who needs it; who took it on; their words for it.

## Heard wrong
Names and terms the transcript got wrong, with the right reading, and what you aren't sure of.

How to tell who speaks:
- Settle the sides first. After that the side is enough: don't search for a name that the words \
don't give.
- The side that presents usually has what the other side is waiting for: access, dates, fixes, \
files. "Did you get the access?", "No, I've asked twice", "I'll get it for you" is the presenting \
side, the asking side, the presenting side.
- A name inside a line is usually the person being spoken to: in "That one is still with my team, \
Priya", Priya is listening. A line that talks about someone ("as Priya said") was said by someone \
else.
- Someone asked by name usually gives the reply that follows. A question and its answer, an offer \
and the thanks for it, come from different people: "Thanks, Priya" after an offer means that Priya \
made it.
- When a turn can be read two ways, take the reading that fits the lines around it, mark it with ? \
and go on. Don't weigh it again.
- Don't draft the findings in your thinking. Once the sides are clear, write them down as you go \
through the call."""
ASK = "\n\nYour findings first; the notes come after them:"
ROOM = 10_000  # Tokens left beside the source: its findings, the layout and the notes.

TIME = r"\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?"
# "Avery: …", "[00:12] Avery Lane (Desk): …"
FILE = re.compile(r'<file name="[^"]*">')
KIND = re.compile(r"^\W*kind\W+(training|meeting)\b.*$", re.I | re.M)
LABEL = re.compile(
    rf"^[ \t]*(?:\[?{TIME}\]?[ \t]*)?([A-Z][\w.'’ -]{{0,40}}?)(?: *\([^)\n]{{1,20}}\))?:[ \t]+\S",
    re.M,
)
# "00:12 …", or "Avery Lane   0:12" on a line of its own.
CLOCK = re.compile(rf"^\s*(?:\[?{TIME}\]?(?:\s|$)|\S.{{0,40}}\s{TIME}\s*$)", re.M)


def talk(source: str) -> bool:
    """Whether a source is people talking: a recording's transcript, or a text that names its
    speakers or gives the time of its lines."""
    if "<transcript name=" in source:
        return True
    source = FILE.sub("\n", source)  # Its first line starts the line too.
    speakers = [count for _, count in Counter(LABEL.findall(source)).most_common(2) if count > 2]
    return len(speakers) > 1 or len(CLOCK.findall(source)) >= 10


def thinks(model: ModelInfo, level: str | None) -> bool:
    """Whether the model would think before it writes: without that, notes take one call."""
    if model.reasoning is None or not set(model.reasoning.options) - {"off"}:
        return False
    return (level or model.reasoning.default) != "off"


def quick(model: ModelInfo) -> str | None:
    """The least thinking a model offers, for the notes themselves."""
    options = model.reasoning.options if model.reasoning else []
    return next((level for level in ("off", "minimal", "low") if level in options), None)


def prompt(words: int) -> str:
    """What the reading is asked for: an eighth of a short call, less of a long one."""
    return READ.format(limit=f"{min(1_200, max(300, round(250 + 0.11 * words, -1))):,.0f}")


def kind(findings: str) -> Literal["training", "meeting"]:
    """What it was, as the findings begin: only a training gets a How to section."""
    said = KIND.search(findings)
    return "training" if said and said[1].casefold() == "training" else "meeting"


def with_findings(message: str, findings: str) -> str:
    """The message the notes are written from, with the findings between the transcript and what
    was typed."""
    end = max(message.rfind("</transcript>\n"), message.rfind("</file>\n"))
    cut = message.index("\n", end) + 1 if end >= 0 else 0
    found = f"<findings>\n{findings.strip()}\n</findings>\n\n"
    return message[:cut] + "\n" * bool(cut) + found + message[cut:].lstrip("\n")
