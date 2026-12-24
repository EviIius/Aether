"""Talking with the model (SPEC §F26): how it answers someone who listens, and the names their
words may hold.

RULE is frozen in tests/test_prompt_hashes.py ("speech/talk.py"). Tried on Qwen4 without
thinking on 23 December 2026: without it, "What's the difference between a heat pump and a
furnace?" gets 255 words with five headings and a table; with it 40 to 60 words of plain speech,
first word after 0.2 seconds. A first version allowed "one to three short sentences" and got up
to 103 words, with an offer to go on at the end of nearly every answer. The short first sentence
is there sooner (after 0.38 instead of 0.50 seconds over eight questions) and sounds more like
talking: "About six minutes for a nice soft boil." The rule goes along with his words, not among
the system's rules: there it would change how everything begins, and the model would read the
whole chat again (runs/ahead.py). That made no difference to the answers.

It stands before his words and doesn't call him "the user". Behind them, and beginning with "The
user is talking with you", 7 of 153 answers to short remarks ("Got it.", "Nice.") were thoughts
said out loud, half of them the rule itself, word for word; before them 1 of 320, and without
"the user" none of 184. What's left is caught by runs/outloud.py.

Its name is in it, and what to do with small talk: a listener spells Aether in several ways, and
"How are you, Ather?" with a short remark after it sent the model to the recordings, to look for
an Ather, in 3 of 60 tries. With these two sentences it was 2 of 312, and agent/remarks.py
catches those.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import replace

from ..config import APP_NAME
from ..office import terms
from ..providers.base import ProviderMessage

RULE = (
    "This is a spoken conversation: a program writes down what was said, and your answer is "
    "read aloud. You are Aether, however the program spells it. Answer the way a friend who "
    "knows the subject would: the answer first, then what matters most about it, in two or "
    "three short sentences, about forty words in all. Keep the first sentence under ten words: "
    "it's heard while you write the rest. Only when asked for more, for each step, or for "
    "something to be written, say as much as that needs, up to about a hundred and twenty "
    "words. Small talk gets a short, warm reply, never a tool. No headings, lists, tables, "
    "links, code, emoji or symbols: they can't be heard. Don't close with an offer or a "
    "question, unless you need to know something to go on. When something makes no sense, a "
    "word was probably misheard: go by what was most likely meant, or ask in one short question."
)
BEGINS = "this is a spoken conversation"  # A model that reads its instructions out.
CUT = (
    "(They began to talk while your last answer was being read. The last they heard of it "
    'was: "{}")'
)
NAMES = 60  # That the listener is told at most.
# A capital letter inside a sentence is a name, more often than not.
INSIDE = re.compile(
    r"(?<=[a-z,;:] )(?:[A-Z][\w'’-]+)(?: (?:(?:and|of|the|&) )?[A-Z][\w'’-]+){0,3}|\b[A-Z]{3,8}\b"
)
COMMON = {"I", "I'm", "I'll", "I've", "I'd", "OK", "Okay", "AM", "PM", "USA", "CEO", "FAQ", "PDF"}


def names(raw: str, said: Iterable[str]) -> list[str]:
    """Names that may come up: Aether's own, those of this chat, then the ones on the user's
    list. Its own came out as Ether and Ather, and the model took that for someone else; with
    it here, "either" is still "either"."""
    found: dict[str, None] = {}
    for text in said:
        for match in INSIDE.finditer(text[-6_000:]):
            name = match[0].strip("'’-")
            if len(name) > 2 and name not in COMMON:
                found.setdefault(name)
    recent = list(found)[-NAMES // 2 :]
    listed = [entry.name.split(" = ")[0].strip() for entry in terms.parse(raw)]
    known = [APP_NAME, *recent, *(name for name in listed if len(name) <= 40)]
    return list(dict.fromkeys(known))[:NAMES]


def aloud(messages: list[ProviderMessage]) -> list[ProviderMessage]:
    """The same conversation, with the rule before his last words."""
    at = max((n for n, m in enumerate(messages) if m.role == "user"), default=None)
    if at is None:
        return messages
    said = replace(messages[at], content=f"<spoken>\n{RULE}\n</spoken>\n\n{messages[at].content}")
    return [*messages[:at], said, *messages[at + 1 :]]


def cut(heard: str) -> str:
    """Told to the model when they broke in: "wait, go back" means something then."""
    return CUT.format(" ".join(heard.replace('"', "'").split())[-200:])
