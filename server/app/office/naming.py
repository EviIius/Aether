"""What notes and documents made from answers are called: the words of their title joined by
underscores, "Notes" for notes, and the day they're about, such as
"Garden_Co-op_Budget_2_Seed_Costs_Notes_2026-12-22".

Notes are about the day of their recording, anything else about the day it was written. The
title of notes is a sentence, so the model that wrote them says in a few words what to call them
(`ASK`, frozen in tests/test_prompt_hashes.py). Everything else, and notes whose name didn't
come, is called after its title by the code here.
"""

from __future__ import annotations

import re
from datetime import date, datetime

from ..schemas import Chat, Message
from .days import dated, undated
from .markdown import first_heading, parse

LONGEST = 64  # Characters of the title's words: with "_Notes_2026-12-22" a chat title fits too.
ASK = (
    "Name the file these meeting notes are saved in: the name of the meeting or series, with "
    "its number in digits if it has one, then what it was about in one to three words. Words "
    "only, each with a capital letter, ten at most. No date, and not the word Notes. Examples: "
    "Storage Sync 3 Backup Rules; Garden Co-op Budget Review; Priya and Drew Hiring Plan. Reply "
    "with the name and nothing else.\n\n"
)
ASKED = 2_000  # Characters of the notes it's shown: their title, who was there, the summary.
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


def short(title: str, notes: bool = False) -> str:
    """A title without what its name says anyway (notes, a date) and, where it's long, without
    what follows its colon."""
    if notes:
        title = OPENING.sub("", title)
    title = undated(title)
    head, _, rest = title.partition(":")
    long = notes or len(joined(words(title), 1000)) > LONGEST
    return head if rest.strip() and long and len(words(head)) > 1 else title


def said(raw: str) -> str:
    """The name in a model's reply, or nothing when it says something else."""
    text = re.sub(r"<think>.*?</think>", "", raw, flags=re.S).strip()
    line = text.splitlines()[0] if text else ""
    line = re.sub(r"^\s*(?:file\s*)?name\s*:\s*", "", line, flags=re.I)
    line = undated(re.sub(r"\.(?:docx|md|pdf)\b", "", line.replace("_", " "), flags=re.I))
    found = words(line)
    return " ".join(found) if 1 < len(found) <= 14 else ""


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
