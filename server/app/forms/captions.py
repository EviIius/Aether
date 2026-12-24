"""What belongs in each blank of a printed form, from the words around it (SPEC §F10).

A person reads "Name" under a line, "City:" before one, a label in the corner of a box, the
heads of a table's row and column, the words after a square to tick. This does the same for
the blanks that blanks.py found, so the model gets "Spouse: Date of birth" and not "box 14".
A blank nothing says anything about is left out, and so are places to sign and those for the
office.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .blanks import Blank, Layout, Word, rows_of
from .picture import Rect, inside

LABEL = 140  # Letters of a label at most.
REACH = 300.0  # Points a label may stand before its line, with nothing between.
SIGN = re.compile(
    r"\b(signature|sign here|signed by|initials|initial here|unterschrift)\b"
    r"|^\s*(sign|signed|initial)\s*:?\s*$",
    re.IGNORECASE,
)
OFFICE = re.compile(
    r"\b(do not|don.?t) (write|use|complete|fill|mark)|\buse only\b|leave (this )?blank"
    r"|\b(office|official|court|bank|agency|internal|staff|administrative|department|clerk) use\b",
    re.IGNORECASE,
)
COUNTED = re.compile(r", row (\d+)$")
HEAD = re.compile(r"^(part|section|step|schedule|teil|abschnitt)\b", re.IGNORECASE)
SMALL = {"a", "an", "and", "at", "by", "day", "for", "from", "in", "is", "of", "on", "or", "the"}
SMALL |= {"this", "to", "was", "with", "i", "we", "that", "are", "as", "be", "were", "am", "my"}
ARROWS = ".…·•▶►▸→⇒>:|"
LEADER = re.compile(r"(?:\s*[.…_]){3,}|\s*[▶►▸→⇒>]+\s*$|^\s*[▶►▸→⇒>]+\s*")
ASKS = (":", "?")


@dataclass
class Named:
    blank: Blank
    label: str
    page: int = 1


@dataclass
class Choice:
    blank: Blank
    words: list[Word]
    asked: str  # "Marital status", for "[ ] Single [ ] Married".


def said(words: list[Word], level: bool = False) -> str:
    """Words as a label: in reading order (or all as one line), without leaders, bullets and
    a closing colon."""
    rows = [sorted(words, key=lambda w: w.x0)] if level else rows_of(words)
    text = " ".join(w.text for row in rows for w in row)
    text = LEADER.sub(" ", " ".join(text.split()))
    text = re.sub(r"^[\s•·▪■□☐○\-–—*|]+|[\s|]+$", "", text)
    return " ".join(text.split()).strip(" :;,_")


def content(text: str) -> bool:
    """Whether a label says anything by itself."""
    words = re.findall(r"[^\W\d_]{2,}", text.lower())
    return any(word not in SMALL for word in words)


def cut(text: str, at_end: bool = False) -> str:
    if len(text) <= LABEL:
        return text
    if at_end:
        return "…" + text[-LABEL:].split(" ", 1)[-1]
    return text[:LABEL].rsplit(" ", 1)[0] + "…"


def asking(question: str, answer: str) -> str:
    """ "Marital status: Single", "Do you smoke? No"."""
    if not question or question in answer:
        return answer
    return f"{question} {answer}" if question.endswith("?") else f"{question}: {answer}"


def middle(box: Rect) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def widest(words: list[Word]) -> int:
    """Where words fall apart: the place of the widest gap between them."""
    return max(range(1, len(words)), key=lambda k: words[k].x0 - words[k - 1].x1)


class Captions:
    def __init__(self, layout: Layout) -> None:
        self.blanks = layout.blanks
        self.cells = list(layout.cells)
        self.tables = layout.cells
        self.ticks = [b for b in self.blanks if b.kind == "checkbox"]
        # A mark read as a letter, "O" or "D", isn't part of the words beside it.
        self.words = [
            w
            for w in layout.words
            if w.text.strip("_")
            and (
                len(w.text) > 2
                or not any(inside(t.box, w.center, w.middle, 1.5) for t in self.ticks)
            )
        ]
        heights = sorted(w.y1 - w.y0 for w in self.words)
        self.normal = heights[len(heights) // 2] if heights else 10.0
        self.held = {
            cell: [w for w in self.words if inside(cell, w.center, w.middle)] for cell in self.cells
        }
        self.homes = {id(b): self.home(*self.spot(b)) for b in self.blanks}

    # -------------------------------------------------------------- finding words

    @staticmethod
    def spot(blank: Blank) -> tuple[float, float]:
        """A place inside a blank: on its line, where it has one."""
        x, y = middle(blank.box)
        return x, y if blank.kind == "checkbox" else blank.box[3] - 3

    def home(self, x: float, y: float) -> Rect | None:
        """The smallest box around a place."""
        around = [c for c in self.cells if inside(c, x, y)]
        return min(around, key=lambda c: (c[2] - c[0]) * (c[3] - c[1])) if around else None

    def row(self, blank: Blank) -> list[Word]:
        """The words on the line someone writes on in this blank, within the same box."""
        x0, y0, x1, y1 = blank.box
        if blank.kind == "checkbox":
            low, high = y0 - 3, y1 + 3
        elif blank.cell:
            low, high = y0, y1
        else:
            line = y0 + (y1 - y0) / blank.lines if blank.lines > 1 else y1
            low, high = line - 11, line + 1.5
        here = self.homes[id(blank)]
        return sorted(
            (
                w
                for w in self.words
                if low <= w.middle <= high and self.home(w.center, w.middle) == here
            ),
            key=lambda w: w.x0,
        )

    def beside(self, blank: Blank) -> list[Blank]:
        """The other blanks on its line, within the same box."""
        _, y0, _, y1 = blank.box
        return [
            b
            for b in self.blanks
            if b is not blank
            and self.homes[id(b)] == self.homes[id(blank)]
            and min(b.box[3], y1) - max(b.box[1], y0) > 0.4 * min(b.box[3] - b.box[1], y1 - y0)
        ]

    def left(
        self, blank: Blank, reach: float = REACH, gap: float = 30, over: bool = False
    ) -> tuple[list[Word], float]:
        """The words before a blank, back to the last one (or `over` it), and how far away the
        nearest is."""
        x0 = blank.box[0]
        stop = max([b.box[2] for b in self.beside(blank) if b.box[2] <= x0 + 2], default=-1e9)
        found: list[Word] = []
        edge = x0
        for word in reversed([w for w in self.row(blank) if w.center < x0 and w.x1 <= x0 + 4]):
            if not word.text.strip(ARROWS):
                continue  # An arrow or dots that lead here.
            if not over and (word.x0 < stop - 2 or edge - word.x1 > (gap if found else reach)):
                break
            found.append(word)
            edge = word.x0
        return found[::-1], x0 - found[0].x1 if found else 1e9

    def right(self, blank: Blank, reach: float = 14, gap: float = 24) -> list[Word]:
        x0, x1 = blank.box[0], blank.box[2]
        stop = min([b.box[0] for b in self.beside(blank) if b.box[0] >= x1 - 2], default=1e9)
        # Text recognition gives a short word the square before it as well.
        start = x0 if blank.kind == "checkbox" else x1
        found: list[Word] = []
        edge = x1
        for word in [w for w in self.row(blank) if w.center > x1 and w.x0 >= start - 4]:
            if word.x1 > stop + 4 or word.x0 - edge > (gap if found else reach):
                break
            found.append(word)
            edge = word.x1
        return found

    def names_another(self, blank: Blank, end: Word) -> bool:
        """Whether words that end here stand right before another blank."""
        return any(
            b is not blank
            and b.box[1] - 2 <= end.middle <= b.box[3] + 2
            and -4 <= b.box[0] - end.x1 <= 40
            for b in self.blanks
        )

    @staticmethod
    def phrases(row: list[Word], gap: float) -> list[list[Word]]:
        found = [[row[0]]]
        for word in row[1:]:
            if word.x0 - found[-1][-1].x1 > gap:
                found.append([])
            found[-1].append(word)
        return found

    def under(self, blank: Blank) -> list[Word]:
        """A caption right under a line, unless it's the label of the next one."""
        x0, _, x1, y1 = blank.box
        near = [
            w
            for w in self.words
            if y1 - 1 < w.middle < y1 + 22 and w.x1 > x0 - 12 and w.x0 < x1 + 2 and w.y0 > y1 - 4
        ]
        if not near:
            return []
        phrase = min(
            self.phrases(rows_of(near)[0], 20),
            key=lambda p: min(abs(p[0].x0 - x0), abs(p[0].center - x0), abs(p[-1].x1 - x1)),
        )
        level = [w for w in self.words if abs(w.middle - phrase[0].middle) < 2.5]
        goes_on = any(w.x0 < x0 - 14 and w.x1 > phrase[0].x0 - 14 for w in level)
        if goes_on or len(said(phrase)) > 80 or self.names_another(blank, phrase[-1]):
            return []  # A line of a text, or what the next blank asks for.
        return phrase

    def over(self, box: Rect, reach: float = 26) -> list[Word]:
        """The line of words just above a place."""
        x0, y0, x1, _ = box
        near = [
            w
            for w in self.words
            if y0 - reach < w.middle < y0 + 1 and w.x1 > x0 - 30 and w.x0 < x1 + 2
        ]
        if not near:
            return []
        level = rows_of(near)[-1][0].middle
        row = sorted((w for w in self.words if abs(w.middle - level) < 2.5), key=lambda w: w.x0)
        found = [p for p in self.phrases(row, 24) if p[-1].x1 > x0 - 30 and p[0].x0 < x1]
        if not found:
            return []
        phrase = max(found, key=lambda p: min(p[-1].x1, x1) - max(p[0].x0, x0))
        here = next((b for b in self.blanks if b.box == box), None)
        return [] if here and self.names_another(here, phrase[-1]) else phrase

    def stacked(self, words: list[Word]) -> list[Word]:
        """A label with the rest of it in the lines above: "Standard / Deduction"."""
        found = list(words)
        for _ in range(3):
            if not found:
                break
            top = min(found, key=lambda w: w.y0)
            left, right = min(w.x0 for w in found), max(w.x1 for w in found)
            tall = top.y1 - top.y0
            row = [
                w
                for w in self.words
                if 0.7 * tall < top.middle - w.middle < 1.5 * tall
                and left - 3 <= w.x0 <= right + 20
            ]
            if (
                not row
                or abs(min(w.x0 for w in row) - left) > 3
                or abs((row[0].y1 - row[0].y0) - tall) > 0.12 * tall
                or row[-1].text.endswith((".", *ASKS))
                or any(b.box[1] - 2 < row[0].middle < b.box[3] + 2 for b in self.blanks)
                or len(said([*row, *found])) > 70
            ):
                break
            found = [*row, *found]
        return found

    # -------------------------------------------------------------- tables

    def near_cell(self, cell: Rect, side: str) -> Rect | None:
        """The cell just before one in its row, or just above or below it."""
        x0, y0, x1, y1 = cell
        if side == "left":
            found = [
                c
                for c in self.cells
                if abs(c[2] - x0) <= 4 and min(c[3], y1) - max(c[1], y0) > 0.6 * (y1 - y0)
            ]
        else:
            found = [
                c
                for c in self.cells
                if abs((c[3] - y0) if side == "up" else (c[1] - y1)) <= 4
                and min(c[2], x1) - max(c[0], x0) > 0.6 * (x1 - x0)
            ]
        return min(found, key=lambda c: (c[2] - c[0]) * (c[3] - c[1])) if found else None

    def asks_itself(self, cell: Rect) -> bool:
        return any(b.cell == cell or inside(cell, *middle(b.box)) for b in self.blanks)

    def row_name(self, cell: Rect) -> str:
        """What a table's row is about: its first cells with words, or those before it."""
        _, y0, _, y1 = cell
        names: list[str] = []
        now: Rect | None = cell
        first = cell
        for _ in range(30):
            now = self.near_cell(now, "left") if now else None
            if now is None:
                break
            # A cell beside several rows names each with the words level with it.
            text = said([w for w in self.held[now] if y0 - 1 <= w.middle <= y1 + 1])
            if not self.asks_itself(now):
                if text:
                    names.insert(0, text)
                elif names:
                    break
            first = now
        if not any(content(n) for n in names):
            text = said(self.before(first, y0, y1), level=True)
            if content(text):
                names.insert(0, text)
        # "9 | Interest | 9": the number once is enough.
        kept: list[str] = []
        for name in names:
            if not any(re.search(rf"\b{re.escape(name)}\b", other) for other in kept):
                kept.append(name)
        if len(kept) > 1 and not content(kept[-1]):
            kept = [kept[-1], *kept[:-1]]  # The number beside the box, then its words.
        return " ".join(kept[-3:])

    def before(self, box: Rect, low: float, high: float) -> list[Word]:
        """The words on the lines before a box, back to the last blank or a wide gap."""
        home = self.home(box[0] - 4, (low + high) / 2)
        level = [
            w
            for w in self.words
            if low <= w.middle <= high
            and w.x1 <= box[0] + 2
            and w.text.strip(ARROWS)
            and self.home(w.center, w.middle) in (home, None)
        ]
        stop = max(
            [
                b.box[2]
                for b in self.blanks
                if b.box[2] <= box[0] + 2
                and b.box[1] < high
                and b.box[3] > low
                and (b.kind == "text" or any(b.box[2] <= w.x0 for w in level))
            ],
            default=-1e9,
        )
        found: list[Word] = []
        edge = box[0]
        for word in sorted(level, key=lambda w: -w.x1):
            if word.x0 < stop - 2 or edge - word.x1 > (30 if found else 460):
                break
            found.append(word)
            edge = min(edge, word.x0)
        return found

    def column_name(self, cell: Rect) -> tuple[str, int, bool]:
        """What stands at the head of a table's column, how many cells down this is, and
        whether it's a cell of the table that says so."""
        now: Rect | None = cell
        top, down = cell, 1
        for _ in range(80):
            now = self.near_cell(now, "up") if now else None
            if now is None or (self.held[now] and self.asks_itself(now)):
                break
            top = now
            if self.held[now]:
                heads = [now]
                more = self.near_cell(now, "up")
                while more and self.held[more] and more[3] - more[1] < 60 and len(heads) < 3:
                    heads.insert(0, more)
                    more = self.near_cell(more, "up")
                names = [self.above_column(h, cell) for h in heads]
                return " ".join(filter(None, names)), down, True
            down += 1
        return said(self.over(top, 18)), down, False

    def above_column(self, head: Rect, cell: Rect) -> str:
        """A head's words; of one over several columns, those over this one, if any are."""
        held = self.held[head]
        if head[2] - head[0] > 1.3 * (cell[2] - cell[0]):
            rows = rows_of(held)
            last = [w for w in rows[-1] if cell[0] - 3 <= w.center <= cell[2] + 3]
            if last and len(last) < len(rows[-1]):
                held = [w for row in rows[:-1] for w in row] + last
        return said(held)

    def place(self, cell: Rect) -> str:
        """The name of a cell by its row and its column."""
        row, (column, down, own) = self.row_name(cell), self.column_name(cell)
        # At the head of a column a small word says it all: "Day", "From", "To".
        tells = content(column) or (own and any(c.isalpha() for c in column))
        if content(row):
            return f"{row} · {column}" if own and tells and column != row else row
        if tells:
            # The rows of a list that nothing names: "Employer, row 2".
            below = self.near_cell(cell, "down")
            many = down > 1 or (below is not None and not self.held[below])
            return f"{column}, row {down}" if many else column
        return row or column

    # -------------------------------------------------------------- choices

    def choices(self, blank: Blank) -> list[Choice]:
        """The squares on a line from the left, each with its words and what they answer:
        "Sex: [ ] F [ ] M  Smoker: [ ] yes [ ] no"."""
        row = sorted(
            [blank, *(b for b in self.beside(blank) if b.kind == "checkbox")],
            key=lambda b: b.box[0],
        )
        before, gap = self.left(row[0], 160, 16)
        words = [self.own_words(square) for square in row]
        # A question right before the first square isn't its answer, whatever wasn't read.
        asks = bool(before) and before[-1].text.endswith("?")
        if before and not asks and not words[-1] and all(words[:-1]):
            # Words before their squares: "Smoker? Yes [ ] No [ ]".
            if (
                len(row) > 1
                and len(before) > 1
                and not any(w.text.endswith(ASKS) for w in before[:-1])
            ):
                before = [
                    *before[:-2],
                    Word(before[-2].text + ":", *self.box(before[-2])),
                    before[-1],
                ]
            words = [before, *words[:-1]]
            found, asked = [], ""
            for square, mine in zip(row, words, strict=True):
                last = max(
                    (n for n, w in enumerate(mine[:-1]) if w.text.endswith(ASKS)), default=-1
                )
                if last >= 0:
                    asked = said(mine[: last + 1])
                    asked += "?" if mine[last].text.endswith("?") and asked[-1:] != "?" else ""
                found.append(Choice(square, mine[last + 1 :], asked if content(asked) else ""))
            return found
        asked = said(self.stacked(before)) if gap <= 160 else ""
        asked = asked if len(asked) <= 60 and content(asked) else ""
        found = []
        for n, square in enumerate(row):
            mine, now = words[n], asked
            if n + 1 < len(row) and len(mine) > 1 and mine[-1].text.endswith(ASKS):
                # The end of these words asks for the next squares.
                at = widest(mine)
                mine, asked = mine[:at], said(mine[at:])
            found.append(Choice(square, mine, now))
        if len(found) == 2 and asks:
            # "Do you smoke? [ ] Yes [ ]": the word that wasn't read is the other one.
            for one, other in (found, found[::-1]):
                says = {"yes": "No", "no": "Yes"}.get(said(other.words).casefold())
                if says and not one.words:
                    one.words = [Word(says, *one.blank.box)]
        return found

    @staticmethod
    def box(word: Word) -> Rect:
        return word.x0, word.y0, word.x1, word.y1

    def own_words(self, square: Blank) -> list[Word]:
        """The words after a square, without the label of a line to write on after them:
        "[ ] No   If yes, explain: ____"."""
        words = self.right(square, 28)
        if len(words) > 1 and self.writes_on(square, words):
            at = widest(words)
            if words[at].x0 - words[at - 1].x1 > 0.45 * (words[at].y1 - words[at].y0):
                return words[:at]
        return words

    def writes_on(self, square: Blank, words: list[Word]) -> bool:
        """Whether a choice ends in a place to write: "[ ] Other: ____"."""
        end = max(w.x1 for w in words)
        return any(b.kind == "text" and -4 <= b.box[0] - end <= 24 for b in self.beside(square))

    def going_on(self, blank: Blank, own: list[Word]) -> list[Word]:
        """A choice's words with the lines they go on in, under the first."""
        x, last, edge = own[0].x0, own[-1], own[-1].x1
        if self.writes_on(blank, own):
            return own
        for _ in range(2):
            tall = last.y1 - last.y0
            more = [
                w
                for w in self.words
                if 0.6 * tall < w.middle - last.middle < 1.5 * tall
                and x - 3 <= w.x0
                and w.x1 <= edge + 60
            ]
            if min((w.x0 for w in more), default=1e9) > x + 6 or len(said(own)) > LABEL:
                break
            level = more[0].middle
            if any(
                b is not blank and b.box[1] - 3 < level < b.box[3] + 3 and b.box[0] < x + 60
                for b in self.blanks
            ):
                break
            own = [*own, *more]
            last, edge = more[-1], max(edge, *(w.x1 for w in more))
        return own

    def tick(self, blank: Blank) -> str:
        row = self.choices(blank)
        mine = next(c for c in row if c.blank is blank)
        own = mine.words
        if own and own[0].x0 > blank.box[0]:
            own = self.going_on(blank, own)
        text = said(own)
        if text:
            return cut(asking(mine.asked or self.question(row[0].blank), text))
        cell = self.homes[id(blank)]
        if cell is None:
            return said(self.over(blank.box, 20))
        inner = said(self.held[cell])
        return cut(inner, True) if content(inner) else cut(self.place(cell))

    def question(self, blank: Blank) -> str:
        """What a list of choices is about, from the first of its rows up."""
        first = blank
        for _ in range(40):
            above = [
                t
                for t in self.ticks
                if abs(t.box[0] - first.box[0]) <= 4 and 3 < first.box[1] - t.box[1] <= 34
            ]
            if not above:
                break
            first = min(above, key=lambda t: t.box[1])
        if first is not blank:
            found = next(c for c in self.choices(first) if c.blank is first).asked
            if found:
                return found
        cell = self.homes[id(blank)]
        if cell and not content(said([w for w in self.held[cell] if w.y1 < first.box[1] + 2])):
            # The box before this one: "Type of leave | [ ] Vacation [ ] Sick".
            row, (column, _, own) = self.row_name(cell), self.column_name(cell)
            if content(row):
                return row if len(row) <= 80 else ""
            if own and content(column):
                return column if len(column) <= 80 else ""
        line = self.over(first.box, 30)
        text = said(line)
        if line and len(text) <= 80 and content(text):
            if line[-1].text.endswith(ASKS):
                return text
            if text.endswith(")"):
                return text
        # A box with a title: "Emergency contact".
        rows = rows_of(self.held.get(cell, [])) if cell else []
        if len(rows) > 2 and rows[0][0].y1 < blank.box[1]:
            title = said(rows[0])
            if len(title) <= 50 and content(title):
                return title
        return ""

    # -------------------------------------------------------------- lines and boxes

    def line(self, blank: Blank) -> str:
        """The name of a line to write on."""
        before, gap = self.left(blank)
        squares = [b for b in self.beside(blank) if b.kind == "checkbox"]
        choice = next((b for b in squares if before and 0 <= before[0].x0 - b.box[2] <= 28), None)
        if choice:
            # After a choice's words come its own: "[ ] No   If yes, explain: ____".
            at = widest(before) if len(before) > 1 else 0
            if at and before[at].x0 - before[at - 1].x1 > 0.45 * (before[at].y1 - before[at].y0):
                before = before[at:]
            else:
                own = self.tick(choice)
                return own if own.endswith(")") else f"{own} (which)"
        if before and before[-1].text.endswith((":", "▶")):
            before = self.stacked(before)
        after, caption = self.right(blank, 10, 14), self.under(blank)
        left, right, below = said(before), said(after), said(caption)
        above = said(self.over(blank.box))
        if below and not (left and gap <= 14):
            if content(above) and self.upwards(blank):
                return cut(above, True)
            return f"{left}: {below}" if content(left) and gap <= 80 else below
        note = re.match(r"^\([^)]{2,60}\)", right)
        if content(left) or (left and before[-1].text.endswith(ASKS)):
            extra = note.group() if note else below if below[:1] == "(" else ""
            extra = extra or (f"({below})" if below else "")
            return f"{cut(left, True)} {extra}".strip()
        # "____ County": where a row starts with its blank, the words after it name it.
        if not left and content(right):
            return cut(right)
        whole, _ = self.left(blank, over=True)
        if left and len(whole) > len(before):
            # In a sentence with more blanks: "Period from … to".
            return self.elided(whole, blank)
        if left or right:
            tail = " ".join(right.split()[:6])
            sentence = f"{left} ____ {tail}".strip()
            if content(sentence):
                return sentence
        # The end of a paragraph names nothing; a question does.
        if content(above) and (len(above) <= 90 or self.over(blank.box)[-1].text.endswith(ASKS)):
            return cut(above, True)
        return below or left or right

    def upwards(self, blank: Blank) -> bool:
        """Whether this form names its lines (or its boxes for letters) from above. One with
        words on one side only tells how the others are meant."""
        votes = 0
        for other in self.blanks:
            if other.kind != "text" or other.cell or bool(other.letters) != bool(blank.letters):
                continue
            over, under = bool(self.over(other.box)), bool(self.under(other))
            votes += (over and not under) - (under and not over)
        return votes > 0 if votes else bool(blank.letters)

    def elided(self, words: list[Word], blank: Blank) -> str:
        """The words before a blank, with a sign where other blanks stand between them."""
        others = [b.box for b in self.beside(blank) if b.box[2] <= blank.box[0] + 2]
        text, last = "", None
        for word in words:
            if last and any(last.x1 - 3 <= o[0] and o[2] <= word.x0 + 3 for o in others):
                text += " …"
            text += f" {word.text}"
            last = word
        parts = text.split()
        # A capital after a blank starts a new label.
        begins = [n for n, x in enumerate(parts) if n and parts[n - 1] == "…" and x[:1].isupper()]
        start = max(0, len(parts) - 8, *begins[-1:])
        return cut(said([Word(" ".join(parts[start:]), 0, 0, 1, 1)]), True)

    def text(self, blank: Blank) -> str:
        cell = blank.cell
        if cell is None:
            return self.line(blank)
        own = said(self.held.get(cell, []))
        if content(own):
            return cut(own)
        if any(self.near_cell(cell, side) for side in ("left", "up", "down")):
            name = self.place(cell)
            if name:
                return cut(name)
        # A box that stands alone: what's before it, over it, under it or after it.
        before, gap = self.left(blank)
        over = self.over(cell, 20)
        if before and gap <= 60:
            return cut(said(self.stacked(before)))
        return cut(said(over) or said(before) or said(self.under(blank)) or said(self.right(blank)))

    def part(self, blank: Blank) -> str:
        """The word right over or under some boxes for letters: "Month"."""
        x0, y0, x1, y1 = blank.box
        middle_ = (x0 + x1) / 2
        for low, high in ((y0 - 16, y0), (y1, y1 + 16)):
            near = [w for w in self.words if low < w.middle < high and x0 - 6 <= w.center <= x1 + 6]
            if near and min(abs(w.center - middle_) for w in near) < 0.4 * (x1 - x0) + 4:
                text = said(near)
                if text and len(text) <= 14:
                    return text
        return ""

    # -------------------------------------------------------------- sections

    def section(self, blank: Blank, heads: list[tuple[float, float, float, str]]) -> str:
        """The heading a blank stands under. One in a table is only that table's."""
        table = self.tables.get(blank.cell) if blank.cell else None
        above = []
        for head in heads:
            top, x0, x1, text = head
            if top < blank.box[1] and x0 < blank.box[2]:
                home = self.home((x0 + x1) / 2, top + 4)
                if home is None or self.tables[home] == table:
                    above.append((top, x0, text))
        return max(above)[2] if above else ""

    def heads(self) -> list[tuple[float, float, float, str]]:
        """The headings that part a form: (top, from, to, words)."""
        found = []
        for row in rows_of(self.words):
            text = said(row)
            if not 3 <= len(text) <= 70 or not content(text):
                continue
            y = row[0].middle
            if any(b.box[1] - 2 < y < b.box[3] + 2 for b in self.blanks):
                continue
            tall = min(w.y1 - w.y0 for w in row) >= 1.14 * self.normal
            letters = [c for c in text if c.isalpha()]
            loud = len(letters) >= 6 and all(c.isupper() for c in letters)
            strong = all(w.bold for w in row) and not row[-1].text.endswith(ASKS)
            if tall or loud or strong or HEAD.match(text):
                found.append((row[0].y0, row[0].x0, row[-1].x1, text.rstrip(".")))
        return found


def grouped(found: list[Named], captions: Captions) -> None:
    """The groups of one number: "Social Security number (characters 1 to 3 of 9)", or, where
    each has its own name, "Period from (year)"."""
    seen: set[int] = set()
    for n, one in enumerate(found):
        if not one.blank.letters or n in seen:
            continue
        group = [one]
        for m in range(n + 1, len(found)):
            other, last = found[m].blank, group[-1].blank.box
            if (
                other.letters
                and abs(other.box[1] - last[1]) < 4
                and -2 <= other.box[0] - last[2] <= 16
            ):
                group.append(found[m])
                seen.add(m)
        label, parts = one.label, [captions.part(g.blank) for g in group]
        # Words of the label itself, printed over all of them, name none in particular.
        own = all(parts) and sum(part in label for part in parts) < 2
        if own and len(set(parts)) == len(parts) > 1:
            for each, part in zip(group, parts, strict=True):
                each.label = part if label in parts else f"{label} ({part.lower()})"
        elif len(group) > 1:
            total, at = sum(g.blank.letters for g in group), 1
            for each in group:
                end = at + each.blank.letters - 1
                each.label = f"{label} (characters {at} to {end} of {total})"
                at = end + 1


def told_apart(found: list[Named], captions: Captions) -> None:
    """The same words twice need to say which: by their section, or by counting."""
    labels = [one.label for one in found]
    # Words that name a blank themselves aren't the heading of the next ones.
    heads = [
        h for h in captions.heads() if not any(x.lower().startswith(h[3].lower()) for x in labels)
    ]
    sections = [captions.section(one.blank, heads) for one in found]
    for one, section in zip(found, sections, strict=True):
        # "Name" says little further down: "Emergency contact: Name".
        short = (
            one.blank.kind == "text"
            and len(one.label.split()) <= 2
            and "," not in one.label
            and one.label != "Date signed"
            and section != sections[0]
        )
        if section and (short or labels.count(one.label) > 1):
            if section.isupper():
                section = section.capitalize()
            if section.lower() not in one.label.lower():
                one.label = f"{section}: {one.label}"
    labels = [one.label for one in found]
    count: dict[str, int] = {}
    for one, label in zip(found, labels, strict=True):
        if labels.count(label) > 1:
            count[label] = count.get(label, 0) + 1
            one.label = f"{label} ({count[label]})"


def name(layout: Layout, page: int = 1) -> list[Named]:
    """The blanks of a page that something says what for, each with its label."""
    captions = Captions(layout)
    found: list[Named] = []
    nameless: list[Blank] = []
    signing: list[Blank] = []
    for blank in layout.blanks:
        if blank.more:
            above = [o for o in found if o.blank.box[3] < blank.box[3] and not o.blank.cell]
            label = f"{above[-1].label}, continued" if above else ""
        else:
            label = captions.tick(blank) if blank.kind == "checkbox" else captions.text(blank)
        label = " ".join(label.split())
        if not any(c.isalnum() for c in label):
            nameless.append(blank)
            continue
        if blank.kind == "text" and SIGN.search(label):
            signing.append(blank)
            continue
        if OFFICE.search(label):
            continue
        found.append(Named(blank, label, page))
    for one in found:
        if one.label.lower() in ("date", "datum", "fecha") and any(
            abs(sign.box[3] - one.blank.box[3]) < 9 for sign in signing
        ):
            one.label = "Date signed"
    grouped(found, captions)
    told_apart(found, captions)
    # A column of a table whose head can't be read is still to be filled.
    for blank in nameless:
        table = layout.cells.get(blank.cell) if blank.cell else None
        if (
            blank.cell is None
            or sum(1 for o in found if o.blank.cell and layout.cells.get(o.blank.cell) == table) < 2
        ):
            continue
        same = [c for c, n in layout.cells.items() if n == table]
        columns, rows = steps([c[0] for c in same]), steps([c[1] for c in same])
        column = sum(x <= blank.cell[0] + 3 for x in columns)
        # Counted like the cells beside it whose heads could be read.
        beside = [
            COUNTED.search(o.label)
            for o in found
            if o.blank.cell
            and layout.cells.get(o.blank.cell) == table
            and abs(o.blank.cell[1] - blank.cell[1]) < 3
        ]
        row = next((m[1] for m in beside if m), sum(y <= blank.cell[1] + 3 for y in rows))
        found.append(Named(blank, f"Table, row {row}, column {column}", page))
    order = {id(blank): n for n, blank in enumerate(layout.blanks)}
    return sorted(found, key=lambda o: order[id(o.blank)])


def steps(places: list[float]) -> list[float]:
    """The places where rows or columns begin, each once."""
    found: list[float] = []
    for place in sorted(places):
        if not found or place - found[-1] > 3:
            found.append(place)
    return found
