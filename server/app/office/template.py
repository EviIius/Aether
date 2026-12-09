"""Notes put back into the template's shape, without a model.

The notes guide asks for a fixed layout (SPEC §F14). A local model follows it most of the time,
but not every time: a figure lands above "At a glance", the registers come out of order or under
other names, a citation marker or a closing remark slips in. `repair` fixes those in code, so the
chat and the Word file always show the template. It never rewrites a sentence: it moves, renames,
renumbers and trims around the model's own lines, and it leaves text alone that isn't notes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

REGISTERS = (
    "Decisions",
    "Action items",
    "Numbers",
    "Open questions",
    "People",
    "Glossary",
    "Unsure readings",
)
# A heading's lowercase words → the register it is, checked in this order.
KINDS: tuple[tuple[str, str], ...] = (
    ("unsure", "Unsure readings"),
    ("as heard", "Unsure readings"),
    ("unclear", "Unsure readings"),
    ("open question", "Open questions"),
    ("question", "Open questions"),
    ("action", "Action items"),
    ("decision", "Decisions"),
    ("number", "Numbers"),
    ("figures", "Numbers"),
    ("people", "People"),
    ("who's who", "People"),
    ("participants", "People"),
    ("glossary", "Glossary"),
    ("terms", "Glossary"),
)
FENCE = re.compile(r"^\s*(```|~~~)")
CITATION = re.compile(r"\s?\[\d{1,2}\](?!\()")
NUMBERED = re.compile(r"^(\d+)[.)]?\s+")
SUBNUMBER = re.compile(r"^###\s+(\d+)\.(\d+)")
STRUCTURED = re.compile(r"^(\s+\S|\s*(\||[-*+]\s|\d+[.)]\s|>|```|~~~))")


@dataclass
class Section:
    title: str
    lines: list[str] = field(default_factory=list)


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


def _kind(title: str) -> str | None:
    words = title.lower()
    return next((kind for key, kind in KINDS if key in words), None)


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


def _registers(section: Section) -> Section:
    """Registers renamed to the template's names, in its order, empty ones dropped."""
    intro: list[str] = []
    parts: list[tuple[str, list[str]]] = []
    for line in section.lines:
        if line.startswith("### "):
            parts.append((line[4:].strip(), []))
        elif parts:
            parts[-1][1].append(line)
        else:
            intro.append(line)
    known: dict[str, list[str]] = {}
    other: list[tuple[str, list[str]]] = []
    for title, body in parts:
        if not _strip_blank(body):
            continue
        kind = _kind(title)
        if kind and kind not in known:
            known[kind] = body
        elif kind:
            known[kind] = known[kind] + [""] + body
        else:
            other.append((title, body))
    ordered = [(name, known[name]) for name in REGISTERS if name in known] + other
    if ordered:  # Anything after the last register's list or table is a closing remark.
        title, body = ordered[-1]
        body = _strip_blank(body)
        while body and not STRUCTURED.match(body[-1]) and body[-1].strip():
            body.pop()
            body = _strip_blank(body)
        ordered[-1] = (title, body)
    lines = _strip_blank(intro)
    for title, body in ordered:
        lines += ["", f"### {title}", "", *_strip_blank(body)]
    return Section(section.title, _strip_blank(lines))


def repair(text: str, figures: int | None = None) -> str:
    """The notes in the template's shape: see the module's docstring. Text without a
    "# " title is returned unchanged."""
    lines = text.replace("\r\n", "\n").split("\n")
    fenced = _fenced(lines)
    lines = [
        line if inside else CITATION.sub("", line)
        for line, inside in zip(lines, fenced, strict=True)
    ]
    fenced = _fenced(lines)
    first = next(
        (i for i, line in enumerate(lines) if line.startswith("# ") and not fenced[i]), None
    )
    if first is None:
        return text
    title = lines[first]
    head: list[str] = []
    sections: list[Section] = []
    for i in range(first + 1, len(lines)):
        line = lines[i]
        if line.startswith("## ") and not fenced[i]:
            sections.append(Section(line[3:].strip()))
        elif sections:
            sections[-1].lines.append(line)
        else:
            head.append(line)
    if not sections:
        return text
    glance = next((s for s in sections if "at a glance" in s.title.lower()), None)
    registers = next(
        (s for s in reversed(sections) if NUMBERED.sub("", s.title).lower().startswith("register")),
        None,
    )
    if glance is not None:  # Figures belong in "At a glance", before the things to know.
        moved, head = _flows(head)
        if moved:
            body = _strip_blank(glance.lines)
            glance.lines = ["", *[line for block in moved for line in [*block, ""]], *body]
        sections.remove(glance)
        sections.insert(0, glance)
    if registers is not None:
        sections.remove(registers)
        sections.append(_registers(registers))
    out = [title, *head]
    for number, section in enumerate(sections, 1):
        old = NUMBERED.match(section.title)
        name = NUMBERED.sub("", section.title)
        out += ["", f"## {number}. {name}"]
        body = section.lines
        if old:
            body = [
                SUBNUMBER.sub(f"### {number}.\\2", line) if line.startswith("### ") else line
                for line in body
            ]
        out += ["", *_strip_blank(body)]
    result = "\n".join(out)
    if figures is not None:  # At most the figure budget, keeping the first ones.
        blocks, _ = _flows(result.split("\n"))
        for block in blocks[figures:]:
            result = result.replace("\n".join(block), "", 1)
    result = re.sub(r"\n{3,}", "\n\n", result).strip() + "\n"
    return result
