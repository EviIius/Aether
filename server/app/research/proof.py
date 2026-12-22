"""The report against its sources, sentence by sentence: which sentences cite something, which
numbers in them their sources don't have, and the corrections that come back."""

import re
from dataclasses import dataclass, field

from ..schemas import Source

CITE = re.compile(r"\[(\d{1,3})\]")
# A sentence ends at a full stop, with its labels after or before it.
END = re.compile(r"[.!?][\"”’')*]*(?:\s*\[\d{1,3}\])*(?=\s+[\"“‘(*\[]*[A-Z0-9À-Þ]|\s*$)")
SHORT = re.compile(
    r"(?:\b[A-Z]|\b(?:Inc|Ltd|Co|Corp|Dr|Mr|Mrs|Ms|Prof|St|No|vs|approx|e\.g|i\.e|etc|Jan|Feb|"
    r"Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec))\.$"
)
NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")
PERCENT = re.compile(r"\s?(?:%|per ?cent\b)", re.I)


@dataclass
class Claim:
    start: int
    end: int
    text: str
    cites: list[int]
    row: bool = False  # A table's row: corrected, never cut.
    odd: list[str] = field(default_factory=list)  # Numbers its sources don't have.


def sentences(line: str) -> list[tuple[int, int]]:
    """Where each sentence of a line starts and ends."""
    spans, start = [], 0
    for match in END.finditer(line):
        if SHORT.search(line[start : match.start() + 1]) and match.end() < len(line.rstrip()):
            continue  # "U.S. Senate" is one sentence still.
        spans.append((start, match.end()))
        start = match.end()
    if line[start:].strip():
        spans.append((start, len(line)))
    return spans


def plain(number: str) -> str:
    whole, dot, part = number.replace(",", "").partition(".")
    part = part.rstrip("0")
    return (whole.lstrip("0") or "0") + (dot + part if part else "")


def numbers(text: str) -> list[str]:
    """The numbers worth looking for: not counts under ten, which sources spell out. A share
    is its own number: "40 cities" isn't in a source that only says 40%."""
    text = CITE.sub(" ", text)
    found = []
    for match in NUMBER.finditer(text):
        value = plain(match[0])
        if PERCENT.match(text, match.end()):
            found.append(value + "%")
        elif len(value) > 1:
            found.append(value)
    return found


def claims(report: str, sources: dict[int, Source]) -> list[Claim]:
    """Every sentence that cites a source, with the numbers that aren't in what it cites."""
    out: list[Claim] = []
    at, fenced = 0, False
    known = {
        n: set(
            numbers("\n".join((source.title, *(p.text for p in source.passages))))
            # Its date, which the model was given too.
            + re.findall(r"\d+", (source.published_at or "")[:10])
        )
        for n, source in sources.items()
    }
    for line in report.splitlines(keepends=True):
        bare = line.strip()
        if bare.startswith("```"):
            fenced = not fenced
        elif not fenced and bare and not bare.startswith("#"):
            row = bare.startswith("|")
            body = line.rstrip("\n")
            for start, end in [(0, len(body))] if row else sentences(body):
                text = body[start:end]
                lead = len(text) - len(text.lstrip(" \t"))
                if not row:  # A list's mark isn't part of its sentence.
                    mark = re.match(r"\s*(?:[-*•]|\d{1,3}[.)])\s+", text)
                    lead = mark.end() if mark and start == 0 else lead
                cites = [int(n) for n in CITE.findall(text) if int(n) in sources]
                if cites:
                    have = set().union(*(known[n] for n in cites))
                    odd = [n for n in dict.fromkeys(numbers(text)) if n not in have]
                    out.append(
                        Claim(
                            at + start + lead, at + end, text[lead:], sorted(set(cites)), row, odd
                        )
                    )
        at += len(line)
    return out


VERDICT = re.compile(r"^\s*(\d{1,3})[.):]?\s+(OK|FIX|CUT)\b\s*:?\s*(.*)$", re.I)


def listed(found: list[Claim]) -> str:
    lines = []
    for number, claim in enumerate(found, 1):
        note = f" (not in its sources: {', '.join(claim.odd[:4])})" if claim.odd else ""
        lines.append(f"{number}. {' '.join(claim.text.split())}{note}")
    return "\n".join(lines)


# A sentence's stop, before or behind its citations.
STOP = re.compile(r"[.!?…][\"'”’)*]*(?:\s*\[\d+\])*\s*$|\]\s*[.!?…]\s*$")
FROM_TO_ITSELF = re.compile(r"(\$?\d[\d.,]*)\s?[–-]\s?\1(?![\d.,]*\d)")  # "$2,730–$2,730"


def corrected(report: str, found: list[Claim], answer: str, known: set[int]) -> tuple[str, int]:
    """The report with the corrections in a model's answer, and how many there were. A fix
    without a citation, one that rewrites everything, or one that spoils a range isn't taken."""
    changes: dict[int, str | None] = {}
    for line in answer.splitlines():
        match = VERDICT.match(line)
        if not match or not 1 <= int(match[1]) <= len(found):
            continue
        claim, verdict = found[int(match[1]) - 1], match[2].upper()
        if verdict == "CUT" and not claim.row:
            changes[int(match[1]) - 1] = None
        elif verdict == "FIX":
            text = match[3].strip()
            cites = {int(n) for n in CITE.findall(text)}
            sound = cites and cites <= known and "\n" not in text
            if claim.row:
                sound = sound and text.count("|") == claim.text.count("|")
            elif STOP.search(claim.text) and not STOP.search(text):
                text += "."
            if FROM_TO_ITSELF.search(text) and not FROM_TO_ITSELF.search(claim.text):
                sound = False
            if sound and len(text) < 3 * len(claim.text) + 80 and text != claim.text:
                changes[int(match[1]) - 1] = text
    for index in sorted(changes, reverse=True):
        claim, text = found[index], changes[index]
        before, after = report[: claim.start], report[claim.end :]
        if text is None:
            line_start = before.rfind("\n") + 1
            alone = not before[line_start:].strip(" \t-*•0123456789.)") and (
                not after.strip(" ") or after.startswith("\n")
            )
            # A list item or paragraph with nothing left goes with its line.
            report = (
                before[:line_start] + after.strip(" ").removeprefix("\n")
                if alone
                else before.rstrip(" ") + after
            )
        else:
            report = before + text + after
    if changes:  # A heading whose words are all gone goes too.
        report = re.sub(r"(?m)^#{2,6} .*\n+(?=#{1,6} |\Z)", "", report.rstrip() + "\n")
    return re.sub(r"\n{3,}", "\n\n", report).strip(), len(changes)
