"""What notes and documents made from answers are called: the words of their title joined by
underscores, "Notes" for notes, and the day they're about, such as
"Garden_Co-op_Budget_2_Seed_Costs_Notes_2026-12-22".

Notes are about the day of their recording, anything else about the day it was written. The
title of notes is "<meeting>: <its subject>": the meeting's name stays as it is, and the model
that wrote them puts the subject in two words or so (`ASK`, frozen in
tests/test_prompt_hashes.py). Everything else is called after its title by the code here.
"""

from __future__ import annotations

import re
from datetime import date, datetime

from ..schemas import Chat, Message
from .days import dated, undated
from .markdown import first_heading, parse

LONGEST = 64  # Characters of the title's words: with "_Notes_2026-12-22" a chat title fits too.
ASK = (
    "Label a folder: put the subject of a meeting in its two most telling words. Keep its own "
    "words where you can. How something is done is its process. Examples:\n"
    "Who Restores What From the Nightly Backups -> Backup Restores\n"
    "How a Garden Plot Request Is Handled and Who Signs It -> Plot Process\n"
    "Priya and Drew on hiring for the spring -> Spring Hiring\n"
    "Reply with the two words alone, without marks. The subject:\n"
)
SMALL = set("a an and as at but by for from in into of on or the to via vs with".split())
WORD = re.compile(r"[^\W_]+(?:-[^\W_]+|(?<=\d)\.(?=\d)[^\W_]+)*")
NAMED = re.compile(r"^[\w.-]+_\d{4}-\d{2}-\d{2}$")
OPENING = re.compile(
    r"^\s*(?:detailed\s+|meeting\s+)?notes\b\s*(?:[:—–-]|\bon\b|\bfrom\b|\bof\b|\bfor\b)?\s*", re.I
)


def words(title: str) -> list[str]:
    title = re.sub(r"\s&\s", " and ", title)
    title = re.sub(r"[’'`´]|(?<=\w)&(?=\w)", "", title)  # "Drew's" and "Q&A" stay one word.
    return WORD.findall(title)


def joined(found: list[str], longest: int = LONGEST) -> str:
    """As many of the words as fit, each with a capital, except the small ones in between
    ("of", "v6.2")."""
    out: list[str] = []
    for word in found:
        if out and word.casefold() in SMALL:
            word = word.casefold()
        elif not any(char.isdigit() for char in word):
            word = word[0].upper() + word[1:]
        if out and len("_".join([*out, word])) > longest:
            break
        out.append(word[:longest])
    while len(out) > 1 and out[-1].casefold() in SMALL:
        out.pop()
    return "_".join(out)


def stem(title: str, day: date, notes: bool = False) -> str:
    """The name without its ending: "Seed_Costs_Notes_2026-12-22"."""
    found = words(title)
    while notes and len(found) > 1 and found[-1].casefold() == "notes":
        found.pop()
    name = joined(found) or ("Meeting" if notes else "Aether_Answer")
    return "_".join([name, *(["Notes"] if notes else []), day.isoformat()])


def meeting(title: str) -> tuple[str, str]:
    """The meeting's name and its subject, from the title of notes: "Storage Sync 3" and "Who
    Restores What" from "Storage Sync 3: Who Restores What"."""
    title = undated(OPENING.sub("", title))
    name, _, subject = title.partition(":")
    if subject.strip() and len(words(name)) > 1:
        return name.strip(), subject.strip()
    return title, ""


def short(title: str, notes: bool = False) -> str:
    """A title without what its name says anyway (notes, a date) and, where it's long, without
    what follows its colon."""
    if notes:
        return meeting(title)[0]
    title = undated(title)
    head, _, rest = title.partition(":")
    long = len(joined(words(title), 1000)) > LONGEST
    return head if rest.strip() and long and len(words(head)) > 1 else title


def label(subject: str) -> str:
    """A subject that's a label already: one or two words. Nothing for a longer one, which a
    model shortens."""
    return subject if len(words(subject)) <= 2 else ""


def about(name: str, raw: str) -> str:
    """The meeting's name and the words a model shortened its subject to, without the ones the
    name has already. Nothing is added when it began to explain itself instead."""
    text = re.sub(r"<think>.*?</think>", "", raw, flags=re.S).strip()
    line = undated((text.splitlines() or [""])[0].replace("_", " ")).strip(' *"“”')
    had = {part.casefold() for word in words(name) for part in (word, *word.split("-"))}
    found = words(line)
    if len(found) > 4 or line.endswith(":"):
        return name
    return " ".join([name, *(word for word in found if word.casefold() not in had)])


def local(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone()


def is_notes(message: Message) -> bool:
    """Whether an answer is notes; ones from before answers were named say so in their title."""
    if message.document:
        return message.document.notes
    return bool(re.match(r"\s*#\s+(?:detailed|meeting)\s+notes\b", message.content, re.I))


def of(message: Message, chat: Chat | None) -> str:
    """What the files of an answer are called: the name it was given when it was finished, or,
    for answers from before that and any other answer, one from its title."""
    if message.document:
        return message.document.name
    blocks, notes = parse(message.content), is_notes(message)
    title = short(first_heading(blocks) or (chat.title if chat else ""), notes)
    day = (dated(blocks) if notes else None) or local(message.created_at).date()
    return stem(title, day, notes)


def of_chat(chat: Chat) -> str:
    """What a whole chat is called as a Word document. A chat with notes has their name, which
    ends with a day already; any other is about the day it was last written in."""
    if NAMED.search(chat.title):
        return chat.title
    return stem(undated(chat.title) or "Chat", local(chat.updated_at).date())
