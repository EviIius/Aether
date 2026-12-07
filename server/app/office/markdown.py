"""A small Markdown reader for turning answers into Word and Excel files.

It covers what Aether's answers use (CommonMark plus GitHub tables and task lists):
headings, paragraphs, bullet, numbered and task lists nested by indent, tables, fenced
code, quotes and rules, with bold, italic, strikethrough, code and links inside. Anything
else stays as plain text, so nothing an answer says is lost.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

# Escaped punctuation hides behind private-use characters while inline marks are read.
ESCAPED = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|~>])")
HIDE = {c: chr(0xE000 + i) for i, c in enumerate("\\`*_{}[]()#+-.!|~>")}
SHOW = {v: k for k, v in HIDE.items()}

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})\s*([\w+#.-]*)")
HEADING = re.compile(r"^ {0,3}(#{1,6})(?:\s+(.*?))?\s*#*\s*$")
RULE = re.compile(r"^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$")
SETEXT = re.compile(r"^ {0,3}(=+|-+)\s*$")
ITEM = re.compile(r"^( *)([-*+]|(\d{1,9})[.)])(?:[ \t]+(.*))?$")
TASK = re.compile(r"^\[([ xX])\]\s+(.*)$")
QUOTE = re.compile(r"^ {0,3}>\s?(.*)$")
ALERT = re.compile(r"^\s*\[!(note|tip|important|warning|caution|info|danger)\]\s*(.*)$", re.I)
ALERT_KINDS = {"info": "note", "danger": "caution"}
ALERT_TITLES = {
    "note": "Note",
    "tip": "Tip",
    "important": "Important",
    "warning": "Warning",
    "caution": "Caution",
}
DIVIDER = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
BREAK_TAG = re.compile(r"<br\s*/?>", re.I)
SAFE_LINK = re.compile(r"^(?:https?://|mailto:)[^\s<>\"]+$", re.I)


@dataclass(frozen=True)
class Run:
    text: str
    bold: bool = False
    italic: bool = False
    strike: bool = False
    code: bool = False
    link: str | None = None


@dataclass
class Heading:
    level: int
    runs: list[Run]


@dataclass
class Paragraph:
    runs: list[Run]
    quote: bool = False


@dataclass
class Item:
    level: int
    ordered: bool
    runs: list[Run]
    number: int = 1
    checked: bool | None = None  # A task list item: done or not.


@dataclass
class ListBlock:
    items: list[Item] = field(default_factory=list)


@dataclass
class Table:
    header: list[list[Run]]
    rows: list[list[list[Run]]]
    align: list[str | None]


@dataclass
class Code:
    text: str
    language: str = ""


@dataclass
class Rule:
    pass


@dataclass
class Callout:
    """A boxed aside: `> [!NOTE] Title` and the quote under it (GitHub's alert syntax)."""

    kind: str  # note, tip, important, warning or caution
    title: str
    blocks: list[Block]


Block = Heading | Paragraph | ListBlock | Table | Code | Rule | Callout


def plain(runs: list[Run]) -> str:
    return "".join(r.text for r in runs)


def safe_link(url: str) -> str | None:
    url = url.strip()
    return url if SAFE_LINK.match(url) else None


INLINE: list[tuple[str, re.Pattern[str]]] = [
    ("code", re.compile(r"(`+)(.+?)\1", re.S)),
    # A link's address may hold one level of balanced parentheses, as Wikipedia's do.
    (
        "link",
        re.compile(
            r"\[([^\]\n]+)\]\(\s*<?((?:[^\s()<>]|\([^\s()<>]*\))+)>?(?:\s+\"[^\"\n]*\")?\s*\)"
        ),
    ),
    ("auto", re.compile(r"<((?:https?://|mailto:)[^\s<>]+)>")),
    ("bolditalic", re.compile(r"\*\*\*(?=\S)(.+?)(?<=\S)\*\*\*", re.S)),
    ("bold", re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*|(?<![\w])__(?=\S)(.+?)(?<=\S)__(?!\w)", re.S)),
    (
        "italic",
        re.compile(
            r"\*(?=[^\s*])(.+?)(?<=[^\s*])\*|(?<![\w])_(?=[^\s_])(.+?)(?<=[^\s_])_(?!\w)", re.S
        ),
    ),
    ("strike", re.compile(r"~~(?=\S)(.+?)(?<=\S)~~", re.S)),
]


def inline(text: str, style: Run | None = None) -> list[Run]:
    """Inline marks to runs. Expects escapes already hidden (see `hide`)."""
    base = style or Run("")
    runs: list[Run] = []
    position = 0
    while position < len(text):
        found: tuple[str, re.Match[str]] | None = None
        for kind, pattern in INLINE:
            match = pattern.search(text, position)
            if match and (found is None or match.start() < found[1].start()):
                found = (kind, match)
        if found is None:
            break
        kind, match = found
        if match.start() > position:
            runs.append(replace(base, text=text[position : match.start()]))
        inner = next((g for g in match.groups()[1:] if g is not None), match.group(1))
        if kind == "code":
            body = match.group(2)
            if body.startswith(" ") and body.endswith(" ") and body.strip():
                body = body[1:-1]
            runs.append(replace(base, text=body, code=True))
        elif kind == "link":
            runs += inline(match.group(1), replace(base, link=safe_link(show(match.group(2)))))
        elif kind == "auto":
            url = show(match.group(1))
            runs.append(replace(base, text=url, link=safe_link(url)))
        elif kind == "bolditalic":
            runs += inline(match.group(1), replace(base, bold=True, italic=True))
        elif kind == "bold":
            runs += inline(inner, replace(base, bold=True))
        elif kind == "italic":
            runs += inline(inner, replace(base, italic=True))
        else:
            runs += inline(match.group(1), replace(base, strike=True))
        position = match.end()
    if position < len(text):
        runs.append(replace(base, text=text[position:]))
    return merge(runs)


def merge(runs: list[Run]) -> list[Run]:
    out: list[Run] = []
    for run in runs:
        clean = replace(run, text="".join(SHOW.get(c, c) for c in run.text))
        if not clean.text:
            continue
        if out and replace(out[-1], text="") == replace(clean, text=""):
            out[-1] = replace(out[-1], text=out[-1].text + clean.text)
        else:
            out.append(clean)
    return out


def hide(text: str) -> str:
    return ESCAPED.sub(lambda m: HIDE[m.group(1)], text)


def show(text: str) -> str:
    return "".join(SHOW.get(c, c) for c in text)


def runs_of(lines: list[str]) -> list[Run]:
    """A paragraph's lines: soft breaks become spaces, hard breaks (two trailing spaces,
    a backslash, or <br>) become newlines."""
    parts: list[str] = []
    for i, line in enumerate(lines):
        last = i == len(lines) - 1
        hard = not last and (line.endswith("  ") or line.endswith("\\"))
        body = line.rstrip()
        if hard and body.endswith("\\"):
            body = body[:-1]
        parts.append(body.strip() + ("\n" if hard else "" if last else " "))
    return inline(hide(BREAK_TAG.sub("\n", "".join(parts))))


def cells(line: str) -> list[str]:
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|") and not body.endswith("\\|"):
        body = body[:-1]
    return [c.strip() for c in re.split(r"(?<!\\)\|", body)]


def table_starts(lines: list[str], i: int) -> bool:
    return (
        i + 1 < len(lines)
        and "|" in lines[i]
        and bool(DIVIDER.match(lines[i + 1]))
        and ("|" in lines[i + 1] or len(cells(lines[i])) == 1)
        and "-" in lines[i + 1]
    )


def parse(text: str) -> list[Block]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ").split("\n")
    blocks: list[Block] = []
    paragraph: list[str] = []
    i = 0

    def flush() -> None:
        if paragraph:
            blocks.append(Paragraph(runs_of(paragraph)))
            paragraph.clear()

    while i < len(lines):
        line = lines[i]
        if not line.strip():
            flush()
            i += 1
            continue
        fence = FENCE.match(line)
        if fence:
            flush()
            mark, body = fence.group(1), []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(mark):
                body.append(lines[i])
                i += 1
            blocks.append(Code("\n".join(body), fence.group(2)))
            i += 1
            continue
        setext = SETEXT.match(line)
        if paragraph and setext:
            level = 1 if setext.group(1).startswith("=") else 2
            blocks.append(Heading(level, runs_of(paragraph)))
            paragraph.clear()
            i += 1
            continue
        heading = HEADING.match(line)
        if heading:
            flush()
            blocks.append(Heading(len(heading.group(1)), runs_of([heading.group(2) or ""])))
            i += 1
            continue
        if RULE.match(line):
            flush()
            blocks.append(Rule())
            i += 1
            continue
        if table_starts(lines, i):
            flush()
            header = cells(lines[i])
            align = []
            for spec in cells(lines[i + 1]):
                left, right = spec.startswith(":"), spec.endswith(":")
                align.append("center" if left and right else "right" if right else None)
            rows = []
            i += 2
            while i < len(lines) and lines[i].strip() and "|" in lines[i]:
                row = cells(lines[i])
                rows.append((row + [""] * len(header))[: len(header)])
                i += 1
            blocks.append(
                Table(
                    [runs_of([c]) for c in header],
                    [[runs_of([c]) for c in row] for row in rows],
                    (align + [None] * len(header))[: len(header)],
                )
            )
            continue
        quote = QUOTE.match(line)
        if quote:
            flush()
            quoted: list[str] = []
            while i < len(lines):
                inner = QUOTE.match(lines[i])
                if inner is None:
                    break
                quoted.append(inner.group(1))
                i += 1
            alert = ALERT.match(quoted[0]) if quoted else None
            if alert:
                kind = alert.group(1).lower()
                kind = ALERT_KINDS.get(kind, kind)
                title = alert.group(2).strip().strip("*_ ") or ALERT_TITLES[kind]
                blocks.append(
                    Callout(kind, " ".join(title.split())[:120], parse("\n".join(quoted[1:])))
                )
                continue
            for block in parse("\n".join(quoted)):
                if isinstance(block, Paragraph):
                    block.quote = True
                blocks.append(block)
            continue
        item = ITEM.match(line)
        # As in CommonMark, a list interrupts a paragraph only if its item has text and,
        # when numbered, starts at 1 ("in\n2023. we" stays a sentence).
        if item and (not paragraph or (item.group(4) and item.group(3) in (None, "1"))):
            flush()
            i = list_block(lines, i, blocks)
            continue
        paragraph.append(line)
        i += 1
    flush()
    return blocks


def list_block(lines: list[str], i: int, blocks: list[Block]) -> int:
    """Read consecutive list items (and their continuation lines) into one ListBlock."""
    block = ListBlock()
    indents: list[int] = []
    current: list[str] = []
    blank = False

    def close() -> None:
        if block.items and current:
            block.items[-1].runs = runs_of(current)
        current.clear()

    while i < len(lines):
        line = lines[i]
        if not line.strip():
            blank = True
            i += 1
            continue
        item = ITEM.match(line)
        if item and not RULE.match(line):
            indent = len(item.group(1))
            ordered = item.group(3) is not None
            top = [it for it in block.items if it.level == 0]
            if top and indent <= indents[0] and top[0].ordered != ordered:
                break  # Bullets after numbers (or the reverse) start a new list.
            close()
            blank = False
            while indents and indent < indents[-1]:
                indents.pop()
            if not indents or indent > indents[-1]:
                indents.append(indent)
            body = item.group(4) or ""
            task = TASK.match(body)
            checked = None
            if task and not item.group(3):
                checked = task.group(1) != " "
                body = task.group(2)
            block.items.append(
                Item(
                    min(len(indents) - 1, 8),
                    ordered,
                    [],
                    int(item.group(3) or 1),
                    checked,
                )
            )
            current.append(body)
            i += 1
            continue
        indent = len(line) - len(line.lstrip(" "))
        starts_block = bool(
            FENCE.match(line)
            or HEADING.match(line)
            or QUOTE.match(line)
            or RULE.match(line)
            or table_starts(lines, i)
        )
        if indent < 2 and (blank or starts_block):
            break
        if blank and current:
            current[-1] += "  "  # The item's next paragraph starts on a new line.
        current.append(line.strip())
        blank = False
        i += 1
    close()
    blocks.append(block)
    return i


def first_heading(blocks: list[Block]) -> str:
    """The document's title: its first top-level heading, else its first heading."""
    headings = [b for b in blocks if isinstance(b, Heading)]
    top = [h for h in headings if h.level == 1] or headings
    return " ".join(plain(top[0].runs).split()) if top else ""
