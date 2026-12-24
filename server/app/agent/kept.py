"""What the user's recordings say stays on this Mac, and the web stays open (SPEC §F24).

A chat that has looked in the recordings could put their words in a web search. So the web used
to close for the rest of such a chat. But a model that doesn't think first looks at the list of
them for no reason now and then ("Good, you?", "Who won the game last night?"), and every
question after that was told that the web is out of reach. Now each search is held to its words
instead: none that a recording brought into the chat, unless the user said it too. Once an answer
has read what was said in one, its searches hold nothing but the user's own words, and plain ones
such as "news" or a date: another word for the same thing would tell as much.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from ..db.core import Store
from ..speech.talk import INSIDE
from .outcome import Outcome

WORD = re.compile(r"[^\W_]+")
ENDING = re.compile(r"(?<=\w\w\w)(?:ings?|ies|ied|e[ds]?|s|y)$")
# Years, and the days of a month.
DATED = re.compile(r"(?:19|20)\d\d|[12]?\d(?:st|nd|rd|th)?|3[01](?:st|th)?")
# Found nothing, so nothing was read.
NOTHING = {"No matches", "No recordings"}
YES = re.compile(
    r"\W*(?:yes|yeah|yep|yup|sure|ok|okay|go ahead|please do|do it|do that|of course|"
    r"absolutely|definitely|sounds good)\b(?!.*\b(?:no|not|don't|dont)\b)",
    re.I,
)
SHORT = 12  # Words. A longer answer to a question is more than a yes.
WEB = re.compile(r"\b(?:web|online|internet|google|search|look\w* (?:\w+ ){0,5}up)\b", re.I)
OFFER = re.compile(r"\?|\b(?:I can|I'll|I will|say the word|let me know)\b", re.I)


def root(word: str) -> str:
    """A word without its ending, so that "hearing" goes with "hearings"."""
    return ENDING.sub("", word.casefold())


def roots(text: str) -> set[str]:
    return {root(word) for word in WORD.findall(text)}


PLAIN = roots(
    # What holds a sentence together,
    "a an the and or but so if then than that this these those there here it its he his him she "
    "her they them their we us our you your i me my is are was were be been am do does did done "
    "has have had can could will would shall should may might must not no yes of in on at to from "
    "by for with without about into over under after before between during until since as like per "
    "via vs versus against out off up down near around all any both each every few more most much "
    "many some such own same too very just only also how what when where which who whose why "
    # when something is,
    "today tonight tomorrow yesterday now current currently latest newest recent recently new news "
    "update live next last past coming week weekend month year day daily weekly monthly yearly "
    "morning afternoon evening night hour minute time date schedule calendar monday tuesday "
    "wednesday thursday friday saturday sunday january february march april june july august "
    "september october november december jan feb mar apr jun jul aug sep sept oct nov dec spring "
    "summer autumn fall winter "
    # and what's looked for.
    "price cost cheap buy sale shop store review rating best top good better list guide tip "
    "tutorial definition meaning mean explain example difference compare comparison official site "
    "website page address phone number map direction open close hours weather forecast temperature "
    "rain snow score result winner game release version size fact history photo picture video "
    "recipe search find information info online"
)


def spoken(info: dict[str, Any]) -> bool:
    """Whether an answer read what was said in a recording. The list of them, or a search that
    found nothing, tells nothing of it."""
    steps = [
        step
        for step in info.get("steps") or []
        if step.get("kind") == "transcript" and step.get("status") == "done"
    ]
    if not steps:
        return bool(info.get("recordings"))  # Another chat of the project had it.
    return any(
        step.get("tool") != "list_recordings" and step.get("result") not in NOTHING
        for step in steps
    )


async def looked(store: Store, chat_id: str, message_id: str = "") -> list[tuple[str, bool]]:
    """The chat's answers that looked in the recordings, each with whether it read what was
    said in one, or only their names."""
    rows = await store.rows(
        "SELECT content,agent_json FROM messages WHERE chat_id=? AND id<>? AND agent_json LIKE ?",
        (chat_id, message_id, "%transcript%"),
    )
    found = []
    for row in rows:
        info = json.loads(row["agent_json"] or "{}")
        if info.get("recordings") or any(
            step.get("kind") == "transcript" and step.get("status") == "done"
            for step in info.get("steps") or []
        ):
            found.append((str(row["content"]), spoken(info)))
    return found


def agreed(asked: str, said: str) -> str:
    """What a yes lets out: the offer to search the web that an answer closed with, and the
    names in that answer. "It's Larch and Sons. Shall I look them up online?" means them."""
    if len(said.split()) > SHORT or not YES.match(said):
        return ""
    offer = " ".join(re.split(r"(?<=[.!?])\s+(?=[A-Z])|\n+", asked.strip())[-2:])
    if not (OFFER.search(offer) and WEB.search(offer)):
        return ""
    return " ".join([offer, *(match[0] for match in INSIDE.finditer(asked))])


@dataclass
class Kept:
    """The words a chat has from recordings, and those the user said in it."""

    heard: set[str] = field(default_factory=set)
    # This answer has read what was said in one, or a search of it was turned down.
    strict: bool = False
    _said: set[str] | None = None

    def take(self, text: str, read: bool = True) -> None:
        self.heard |= roots(text)
        self.strict = self.strict or read

    async def said(self, store: Store, chat_id: str, message_id: str) -> set[str]:
        """The user's own words in this chat: what was typed or spoken, never a file or a
        recording that came with it."""
        if self._said is None:
            rows = await store.rows(
                "SELECT content FROM messages WHERE chat_id=? AND role='user'", (chat_id,)
            )
            self._said = set().union(*(roots(str(row["content"])) for row in rows))
            last = await store.one(
                "SELECT user.content AS said,before.content AS asked FROM messages answer "
                "JOIN messages user ON user.id=answer.parent_id "
                "JOIN messages before ON before.id=user.parent_id WHERE answer.id=?",
                (message_id,),
            )
            if last:
                self._said |= roots(agreed(str(last["asked"]), str(last["said"])))
        return self._said

    def back(self, query: str, said: Iterable[str]) -> list[str]:
        """The words of a search that have to stay here."""
        free = PLAIN.union(said)
        return list(
            dict.fromkeys(
                word
                for word in WORD.findall(query)
                if root(word) not in free
                and not DATED.fullmatch(word)
                and (self.strict or root(word) in self.heard)
            )
        )


def refused(words: list[str]) -> Outcome:
    return Outcome(
        f"Refused, because of these words: {', '.join(words[:8])}. This chat has looked in the "
        "user's recordings, which stay on this Mac, so a search may hold only what the user said "
        "in this chat, a date, or a plain word such as news. Search again that way. If it can't "
        "do without the other words, close your answer with one question that says what you would "
        "search the web for: once the user says yes, you may.",
        "refused",
        "Kept words from a recording here",
    )
