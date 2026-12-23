"""Notes put back into their layout, without a model.

The notes guide gives a layout (SPEC §F14, office/intent.py): a title, a table, boxes, then
numbered sections from the summary to the open questions. A local model follows it most of the
time, but not every time: a section's heading is missing or on the wrong level, one comes out of
order or empty, a citation marker or a closing remark slips in. `repair` fixes those in code, so
the chat and the Word file always show the layout. It never rewrites a sentence: it moves, names,
numbers and trims around the model's own lines, and it leaves text alone that isn't notes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .days import undated
from .naming import OPENING

SUMMARY, DISCUSSION, COVERING = "Summary", "Discussion, in order", "What still needs covering"
DECISIONS, ACTIONS, QUESTIONS = "Decisions", "Action items", "Open questions"
# What a section's heading has to say to be one of these, checked in this order.
KINDS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^(?:the )?(?:summary|at a glance|key points|overview)\b"), SUMMARY),
    (re.compile(r"^discussion\b"), DISCUSSION),
    (re.compile(r"\bstill (?:needs?|to be|to) cover"), COVERING),
    (re.compile(r"^(?:key )?decisions?\b"), DECISIONS),
    (re.compile(r"^action(?:s| items?)\b"), ACTIONS),
    (re.compile(r"^(?:open|unanswered) (?:question|item)s?\b"), QUESTIONS),
)
LAST = (COVERING, DECISIONS, ACTIONS, QUESTIONS)
HOW = re.compile(r"^how\b|\bworking reference\b", re.I)
FENCE = re.compile(r"^\s*(```|~~~)")
CITATION = re.compile(r"\s?\[\d{1,2}\](?!\()")
NUMBER = r"(?:\d+(?:\.\d+)+[.)]?|\d+[.)])\s+"  # "2. " and "2.1 ", not the 3 of "3 ways to".
NUMBERED = re.compile(rf"^{NUMBER}")
BOLD_LINE = re.compile(r"^\*\*([^*|]{2,80}?):?\*\*:?\s*$")
READINGS = re.compile(r"^(>\s*\*\*Readings used:?\*\*:?)\s*(\S.*)$", re.I)
QUOTED = re.compile(r'["“”]([^"“”]+)["“”]')
LABELLED = re.compile(r"^\*\*[^*]+\*\*")
LISTED = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")
STRUCTURED = re.compile(r"^(\s+\S|\s*(\||[-*+]\s|\d+[.)]\s|>|```|~~~))")
BOX = re.compile(r"^\s*>\s*\[!\w+\]")
DIVIDER = re.compile(r"^\s*\|(?:\s*:?-+:?\s*\|)+\s*$")
NOTHING = re.compile(r"^\W*(?:none|nothing|n/?a|not applicable)\b[^|]{0,60}$", re.I)
BLANK = re.compile(r"^<[^<>]*>$")  # A place in the layout that wasn't filled in.


@dataclass
class Section:
    title: str
    lines: list[str] = field(default_factory=list)

    @property
    def kind(self) -> str | None:
        words = self.title.casefold()
        return next((name for pattern, name in KINDS if pattern.search(words)), None)


def _fenced(lines: list[str]) -> list[bool]:
    """For each line, whether it sits inside (or opens or closes) a code fence."""
    inside, marks = False, []
    for line in lines:
        if FENCE.match(line):
            marks.append(True)
            inside = not inside
        else:
            marks.append(inside)
    return marks


def _flows(lines: list[str]) -> tuple[list[list[str]], list[str]]:
    """The ```flow blocks in these lines, and the lines without them."""
    blocks: list[list[str]] = []
    rest: list[str] = []
    block: list[str] | None = None
    for line in lines:
        if block is None and re.match(r"^\s*```\s*flow\b", line):
            block = [line]
        elif block is not None:
            block.append(line)
            if FENCE.match(line):
                blocks.append(block)
                block = None
        else:
            rest.append(line)
    if block is not None:  # An unclosed fence stays where it was.
        rest.extend(block)
    return blocks, rest


def _strip_blank(lines: list[str]) -> list[str]:
    start, end = 0, len(lines)
    while start < end and not lines[start].strip():
        start += 1
    while end > start and not lines[end - 1].strip():
        end -= 1
    return lines[start:end]


def cells(row: str) -> list[str]:
    return [cell.strip() for cell in row.strip().strip("|").split("|")]


def _filled(lines: list[str]) -> list[str]:
    """Without what the layout asks for and nothing was found for: a row or a line that still
    has its <place>, and a table with no rows."""
    kept = [
        line
        for line in lines
        if not any(BLANK.match(cell) for cell in cells(LISTED.sub("", line).lstrip("> ")))
    ]
    out: list[str] = []
    for index, line in enumerate(kept):
        header = index + 1 < len(kept) and DIVIDER.match(kept[index + 1])
        last = index + 2 >= len(kept) or not kept[index + 2].lstrip().startswith("|")
        divider = DIVIDER.match(line) and (index + 1 >= len(kept) or "|" not in kept[index + 1])
        if not (header and last and line.lstrip().startswith("|")) and not divider:
            out.append(line)
    return out


def _empty(section: Section) -> bool:
    said = [line for line in section.lines if line.strip() and not line.startswith("### ")]
    return not said or (len(said) == 1 and bool(NOTHING.match(said[0])))


def _head(lines: list[str]) -> tuple[list[str], list[str]]:
    """What belongs above the sections (one table, then the boxes, each once), and what a model
    wrote there of a section whose heading it forgot."""
    table: list[str] = []
    boxes: list[list[str]] = []
    rest: list[str] = []
    boxed = False
    for line, inside in zip(lines, _fenced(lines), strict=True):
        if inside or not line.lstrip().startswith(("|", ">")):
            if line.strip() or rest:
                rest.append(line)
        elif line.lstrip().startswith("|"):  # A table that was broken off goes on.
            if not DIVIDER.match(line) or len(table) == 1:
                table.append(line)
        elif boxed and not BOX.match(line):
            boxes[-1].append(line)
        else:
            boxes.append([line])
        boxed = line.lstrip().startswith(">")
    top = list(table)
    for index, box in enumerate(boxes):
        if box[0] not in [other[0] for other in boxes[:index]]:
            top += ["", *box]
    return top, _strip_blank(rest)


def _misheard(line: str) -> str:
    """The readings used, without the names that were heard as they're written: 'ORP ("ORP")'
    tells a reader nothing."""
    if not (found := READINGS.match(line)):
        return line

    def bare(text: str) -> str:
        return re.sub(r"[\W_]+", "", text).casefold()

    kept = [
        item
        for item in found[2].split(";")
        if not (heard := QUOTED.findall(item))
        or any(bare(form) != bare(QUOTED.sub("", item)) for form in heard)
    ]
    return f"{found[1]} {';'.join(kept).strip()}" if any(map(str.strip, kept)) else ">"


def _numbered(lines: list[str]) -> list[str]:
    """A summary written as paragraphs that open with a **label** is the numbered list the
    layout asks for."""
    said = [line for line in lines if line.strip()]
    if any(LISTED.match(line) for line in said) or sum(map(bool, map(LABELLED.match, said))) < 2:
        return lines
    out: list[str] = []
    number = 0
    for line in lines:
        if LABELLED.match(line):
            number += 1
            line = f"{number}. {line}"
        elif not line.strip() and out and re.match(r"^\d+\. ", out[-1]):
            continue
        out.append(line)
    return out


def _owner_second(lines: list[str]) -> list[str]:
    """The action table with its columns in order: Action, Owner, When."""
    table = [index for index, line in enumerate(lines) if line.lstrip().startswith("|")]
    if not table or [c.casefold() for c in cells(lines[table[0]])[:2]] != ["owner", "action"]:
        return lines
    out = list(lines)
    for index in table:
        first, second, *more = cells(lines[index])
        out[index] = "| " + " | ".join([second, first, *more]) + " |"
    return out


def _closed(lines: list[str]) -> list[str]:
    """The last section without a closing remark: what stands after its list or table."""
    body = _strip_blank(lines)
    while body and not STRUCTURED.match(body[-1]) and any(map(STRUCTURED.match, body)):
        body = _strip_blank(body[:-1])
    return body


def _sections(lines: list[str]) -> tuple[list[str], list[Section]]:
    """What comes before the first section, and the sections, each under its "## " heading. One
    of the layout's own that was put on another level is a section too."""
    head: list[str] = []
    sections: list[Section] = []
    for line, inside in zip(lines, _fenced(lines), strict=True):
        heading = None if inside else re.match(r"^(#{1,4})\s+(.*?)\s*#*\s*$", line)
        title = NUMBERED.sub("", heading[2].replace("**", "")).rstrip(":") if heading else ""
        if heading and (len(heading[1]) <= 2 or Section(title).kind):
            sections.append(Section(title))
        elif heading and sections:
            sections[-1].lines.append(f"### {title}")
        else:
            (sections[-1].lines if sections else head).append(line)
    return head, sections


def renumbered(text: str) -> str:
    """The numbered sections and their parts, counted again after one came or went."""
    lines = text.split("\n")
    section = part = 0
    for index, (line, inside) in enumerate(zip(lines, _fenced(lines), strict=True)):
        heading = None if inside else re.match(rf"^(##|###)\s+({NUMBER})?(.*)$", line)
        if not heading:
            continue
        if heading[1] == "##":
            section, part = section + 1, 0
            number = f"{section}."
        else:
            part += 1
            number = f"{section}.{part}"
        if heading[2]:  # One that never had a number doesn't get one, but counts.
            lines[index] = f"{heading[1]} {number} {heading[3]}"
    return "\n".join(lines)


def repair(text: str, figures: int | None = None) -> str:
    """The notes in their layout: see the module's docstring. Text without a "# " title is
    returned unchanged."""
    lines = text.replace("\r\n", "\n").split("\n")
    lines = [
        line if inside else CITATION.sub("", line)
        for line, inside in zip(lines, _fenced(lines), strict=True)
    ]
    first = next(
        (
            i
            for i, (line, inside) in enumerate(zip(lines, _fenced(lines), strict=True))
            if line.startswith("# ") and not inside
        ),
        None,
    )
    if first is None:
        return text
    title = undated(OPENING.sub("", lines[first][2:])) or lines[first][2:].strip()
    head, sections = _sections(lines[first + 1 :])
    if not sections:
        return text
    head, loose = _head(head)
    drawn, loose = _flows(loose)
    sections[-1].lines = _closed(sections[-1].lines)
    summary = next((s for s in sections if s.kind == SUMMARY), None)
    if summary is None and _strip_blank(loose):
        summary = Section(SUMMARY, loose)
        sections.insert(0, summary)
        loose = []
    for section in sections:
        section.title = section.kind or section.title
        if section.kind == DISCUSSION or HOW.search(section.title):
            section.lines = [BOLD_LINE.sub(r"### \1", line) for line in section.lines]
        elif section.kind == ACTIONS:
            section.lines = _owner_second(section.lines)
        elif section is summary:
            section.lines = _numbered(section.lines)
        section.lines = _filled(section.lines)
    top = summary or sections[0]
    for block in drawn:  # Drawn above the sections: it shows the whole, after the summary.
        top.lines += ["", *block]
    sections = [section for section in sections if not _empty(section)]
    rank = {name: place for place, name in enumerate(LAST, 3)}

    def place(section: Section) -> int:
        if section.kind == SUMMARY:
            return 0
        return 1 if HOW.search(section.title) else rank.get(section.kind or "", 2)

    sections.sort(key=place)
    head = _strip_blank(_filled([_misheard(line) for line in head]))
    out = [f"# {title}", "", *head, "", *loose]
    for number, section in enumerate(sections, 1):
        out += ["", f"## {number}. {section.title}", ""]
        part = 0
        for line, inside in zip(
            _strip_blank(section.lines), _fenced(_strip_blank(section.lines)), strict=True
        ):
            if line.startswith("### ") and not inside:
                part += 1
                line = f"### {number}.{part} {line[4:]}"
            out.append(line)
    result = "\n".join(out)
    if figures is not None:  # At most the figure budget, keeping the first ones.
        blocks, _ = _flows(result.split("\n"))
        for block in blocks[figures:]:
            result = result.replace("\n".join(block), "", 1)
    return re.sub(r"\n{3,}", "\n\n", result).strip() + "\n"
