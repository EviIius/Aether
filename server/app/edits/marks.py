"""Text as a model writes it and as a file has it: bold and italic between stars, small slips in
a quotation, and what's different between two versions of a line."""

from __future__ import annotations

import re
from typing import Any

from ..files.words import origins, steps
from ..schemas import FilePiece

Run = dict[str, Any]
BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", re.S)
ITALIC = re.compile(r"(?<![\w*])\*(?=[^\s*])([^*]+?)(?<=[^\s*])\*(?![\w*])", re.S)
SAME = {
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-",
    "\u2011": "-", "\u00a0": " ", "\u202f": " ", "\t": " ", "\n": " ",
}  # fmt: skip


def plain(text: str) -> str:
    return ITALIC.sub(r"\1", BOLD.sub(r"\1", text))


def marked(text: str) -> bool:
    return plain(text) != text


def parse(text: str) -> list[Run]:
    """ "Pay **$450** today" as runs of text, the second one bold."""
    out: list[Run] = []

    def add(piece: str, **flags: bool) -> None:
        if piece:
            out.append({"text": piece, **flags})

    at = 0
    for bold in BOLD.finditer(text):
        slanted(text[at : bold.start()], add)
        slanted(bold[1], lambda piece, **flags: add(piece, b=True, **flags))
        at = bold.end()
    slanted(text[at:], add)
    return out


def slanted(text: str, add: Any) -> None:
    at = 0
    for match in ITALIC.finditer(text):
        add(text[at : match.start()])
        add(match[1], i=True)
        at = match.end()
    add(text[at:])


def show(runs: list[Run]) -> str:
    """Runs with their bold and italic as stars, where only part of a line is."""
    out = ""
    words = [run for run in runs if run.get("text", "").strip()]
    mixed = {key: len({bool(run.get(key)) for run in words}) > 1 for key in ("b", "i")}
    for run in runs:
        text = str(run.get("text") or "")
        star = ("**" if mixed["b"] and run.get("b") else "") + (
            "*" if mixed["i"] and run.get("i") else ""
        )
        bare = text.strip()
        if not star or not bare:
            out += text
            continue
        lead = text[: len(text) - len(text.lstrip())]
        out += lead + star + bare + star[::-1] + text[len(lead) + len(bare) :]
    return out.replace("****", "")


def same_letters(text: str) -> str:
    """Text with its curly quotes, long dashes and odd spaces made plain, letter for letter."""
    return "".join(SAME.get(char, char) for char in text)


def locate(text: str, wanted: str) -> list[tuple[int, int]]:
    """Where a quotation stands in a line, forgiving quotes, dashes, spaces and, when nothing
    else fits, capitals."""
    wanted = wanted.strip()
    if not wanted:
        return []
    there, piece = same_letters(text), same_letters(wanted)
    for flags in (0, re.I):
        pattern = r"\s+".join(re.escape(part) for part in piece.split())
        found = [match.span() for match in re.finditer(pattern, there, flags)]
        if found:
            return found
    return []


SIGNS = re.compile(r"[*_`]+")


def locate_marked(text: str, wanted: str) -> list[tuple[int, int]]:
    """The same in Markdown, whose stars a quotation often leaves out or puts in. Never a
    stretch that has the start of something bold without its end."""
    if found := locate(text, wanted):
        return found
    parts = [re.escape(SIGNS.sub("", part)) for part in same_letters(wanted).split()]
    if not any(parts):
        return []
    pattern = r"\s+".join(rf"[*_`]*{part}[*_`]*" for part in parts if part)
    found = [match.span() for match in re.finditer(pattern, same_letters(text), re.I)]
    return [(a, b) for a, b in found if text[a:b].count("**") % 2 == 0]


def pieces(old: str, new: str) -> list[FilePiece]:
    """What went and what came, word by word. A line that's mostly different is shown as one
    that went and one that came: a patchwork of single words says nothing."""
    if not old or not new:
        parts = [("out", old), ("in", new)]
        return [FilePiece(kind=kind, text=text) for kind, text in parts if text]  # type: ignore[arg-type]
    found: list[list[str]] = []  # [what stayed, what went, what came] in turn.
    for tag, a, b, c, d in steps(old, new):
        if tag == "equal":
            found.append([old[a:b], "", ""])
        elif found and not found[-1][0]:
            found[-1][1] += old[a:b]
            found[-1][2] += new[c:d]
        else:
            found.append(["", old[a:b], new[c:d]])
    joined: list[list[str]] = []
    for index, (kept, went, came) in enumerate(found):
        last = joined[-1] if joined else None
        inside = 0 < index < len(found) - 1
        if last and not last[0] and (not kept or (inside and len(re.sub(r"\W", "", kept)) < 3)):
            last[1] += kept + went
            last[2] += kept + came
        else:
            joined.append([kept, went, came])
    stayed = sum(len(kept.strip()) for kept, _, _ in joined)
    if stayed < 0.3 * max(len(old), len(new)) and len(joined) > 2:
        joined = [["", old, new]]
    out: list[FilePiece] = []
    for kept, went, came in joined:
        for kind, text in (("same", kept), ("out", went), ("in", came)):
            if text:
                out.append(FilePiece(kind=kind, text=text))  # type: ignore[arg-type]
    return out


def rebuilt(runs: list[Run], swaps: list[tuple[int, int, list[Run], bool]]) -> list[Run]:
    """A line's runs with stretches of its text replaced. New words take the look of those they
    replace, or of the ones before them; where the model set stars itself (`told`), bold and
    italic are as it wrote them."""
    letters = [(char, run) for run in runs for char in str(run.get("text") or "")]
    out: list[tuple[str, Run]] = []
    at = 0
    for start, end, fresh, told in sorted(swaps, key=lambda swap: swap[0]):
        out += letters[at:start]
        old = letters[start:end]
        text = "".join(run["text"] for run in fresh)
        flags = [run for run in fresh for _ in run["text"]]
        was = origins("".join(char for char, _ in old), text)
        beside = letters[start - 1][1] if start else letters[end][1] if end < len(letters) else {}
        for index, char in enumerate(text):
            look = dict(old[was[index]][1] if was else beside)
            if not was:
                for key in ("rid", "anchor", "link"):
                    look.pop(key, None)
            for key in ("b", "i"):
                if told or flags[index].get(key):
                    look[key] = bool(flags[index].get(key))
            out.append((char, look))
        at = end
    out += letters[at:]
    joined: list[Run] = []
    for char, run in out:
        look = {k: v for k, v in run.items() if k != "text" and v}
        if joined and {k: v for k, v in joined[-1].items() if k != "text"} == look:
            joined[-1]["text"] += char
        else:
            joined.append({"text": char, **look})
    return joined
