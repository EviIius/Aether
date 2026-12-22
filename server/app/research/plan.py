"""What a research run looks into: its questions, how deep it goes, and the plain lines the
model writes them in. Lines, not JSON: a small model keeps to them, and half a plan still
reads."""

import asyncio
import re
from dataclasses import dataclass, field

from ..schemas import ResearchDepth, ResearchPlan


@dataclass(frozen=True)
class Depth:
    questions: int  # Asked in the first round, at most.
    searches: int  # For each question.
    pages: int  # Read for each question.
    rounds: int  # How often it may look for what's still missing.
    extra: int  # Questions such a round may add.
    words: str  # Asked of the report; it comes out a little longer.
    seconds: float  # For everything before the writing.


DEPTHS: dict[ResearchDepth, Depth] = {
    "quick": Depth(3, 2, 3, 0, 0, "300 to 450", 180),
    "standard": Depth(5, 2, 4, 1, 3, "700 to 1,000", 480),
    "thorough": Depth(7, 3, 6, 2, 4, "1,400 to 2,000", 1500),
}
QUERIES = 3  # Kept for one question; how many are used is up to the depth.
LINE = re.compile(
    r"^\s*(?:[-*•]\s+|\d{1,2}[.)]\s+)?\**\s*(TITLE|QUESTION|SEARCH|Q|S)\s*\d*\s*\**\s*[:.)]\s*\**\s*"
    r"(.+?)\s*\**\s*$",
    re.I,
)


@dataclass
class Question:
    text: str
    queries: list[str] = field(default_factory=list)


def parse(text: str, most: int) -> tuple[str, list[Question]]:
    """The title and the questions in a model's plan, with what to search for."""
    title = ""
    found: list[Question] = []
    for line in text.splitlines():
        match = LINE.match(line)
        if not match:
            continue
        kind, words = match[1][0].upper(), match[2].strip().strip('"“”').strip()
        if not words:
            continue
        if kind == "T":
            title = title or words[:120]
        elif kind == "Q":
            if len(found) == most:
                break
            found.append(Question(words[:300]))
        elif found and len(found[-1].queries) < QUERIES:
            query = " ".join(words.split())[:200]
            if query.casefold() not in {q.casefold() for q in found[-1].queries}:
                found[-1].queries.append(query)
    for question in found:
        question.queries = question.queries or [question.text[:200]]
    return title, found


class Waiting:
    """A plan before it starts: the user may change it, hold it, or start it."""

    def __init__(self) -> None:
        self.changed = asyncio.Event()
        self.start = self.held = False
        self.questions: list[str] | None = None
        self.depth: ResearchDepth | None = None

    def change(self, body: ResearchPlan) -> None:
        self.questions = body.questions or self.questions
        self.depth = body.depth or self.depth
        self.held = self.held or body.hold
        self.start = self.start or body.start
        self.changed.set()
