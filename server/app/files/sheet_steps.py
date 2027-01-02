"""What can be done to a sheet beyond typing into its cells and moving them: one operation at a
time, on the workbook as the ones before left it. Areas are named as people do: "A1:D9", "B:B",
"A1:A9,D1:D9"."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..errors import AppError
from . import (
    pivot_upkeep,
    sheet_charting,
    sheet_filling,
    sheet_pivoting,
    sheet_sorting,
    sheet_tabling,
    sheet_tabs,
    sheet_tidy,
    sheet_ways,
)
from .chart_writing import size_for
from .formula import Shift
from .sheet_cells import position
from .sheet_dress import Wardrobe, dress
from .sheet_grid import Box, Cells, named, used, widen
from .sheet_ruling import rule, unruled
from .sheet_tables import corners

if TYPE_CHECKING:
    from .sheet import Workbook

COLUMNS = re.compile(r"\$?([A-Z]{1,3}):\$?([A-Z]{1,3})$", re.I)
ROWS = re.compile(r"\$?(\d{1,7}):\$?(\d{1,7})$")


def bad(text: str) -> AppError:
    return AppError("bad_input", text, 422)


def boxes(book: Workbook, index: int, said: str) -> list[Box]:
    """The areas that are named. Whole columns and rows go as far as the sheet does."""
    area = used(book.sheet_root(index)) or (0, 0, 0, 0)
    found: list[Box] = []
    for one in re.split(r"[,;\s]+", said.replace("$", "").strip()):
        part = one.rpartition("!")[2]
        if match := COLUMNS.match(part):
            left, right = sorted(position(f"{one.upper()}1")[1] for one in match.groups())
            found.append((area[0], left, area[2], right))
        elif match := ROWS.match(part):
            top, bottom = sorted((int(match[1]) - 1, int(match[2]) - 1))
            found.append((top, area[1], bottom, area[3]))
        elif box := corners(part.upper()):
            top, left, bottom, right = box
            found.append((min(top, bottom), min(left, right), max(top, bottom), max(left, right)))
        else:
            raise bad(f'"{one}" isn\'t an area like A1:D9.')
    return found


def around(book: Workbook, index: int, areas: list[Box]) -> Box:
    """The whole table that some cells are part of."""
    tables = sheet_tidy.regions(Cells(book.sheet_root(index)))
    near = [one for one in tables if any(sheet_ways.overlap(one, area) for area in areas)] + areas
    return (
        min(one[0] for one in near), min(one[1] for one in near),
        max(one[2] for one in near), max(one[3] for one in near),
    )  # fmt: skip


@dataclass
class Came:
    """Where an operation is to be seen once all are done, and what it made."""

    change: int  # Whose it was: what the edit said of itself.
    op: str
    sheet: int
    box: Box | None
    part: str = ""  # A chart's, or a pivot table's.


class Steps:
    """The operations, by their names."""

    def __init__(self, book: Workbook) -> None:
        self.book = book
        self.charts: list[str] = []  # Charts made here, by their parts,
        self.pivots: set[str] = set()  # and pivot tables.
        self.places: sheet_sorting.Places | None = None  # How the last one sorted rows.
        self.typed: set[tuple[int, int, int]] = set()  # Cells that say something else now.
        self.came: list[Came] = []
        self._wardrobe: Wardrobe | None = None
        self.known: dict[str, Callable[[int, dict[str, Any]], None]] = {
            "look": self.look,
            "widths": self.widths,
            "heights": self.heights,
            "merge": self.merge,
            "unmerge": self.unmerge,
            "freeze": self.freeze,
            "filter": self.filter,
            "sort": self.sort,
            "clear": self.clear,
            "fill": self.fill,
            "grow": self.grow,
            "totals": self.totals,
            "table": self.table,
            "rule": self.rule,
            "unrule": self.unrule,
            "choices": self.choices,
            "tidy": self.tidy,
            "chart": self.chart,
            "unchart": self.unchart,
            "pivot": self.pivot,
            "unpivot": self.unpivot,
            "add_sheet": self.add_sheet,
            "rename_sheet": lambda at, edit: sheet_tabs.rename(book, at, edit["name"]),
            "delete_sheet": lambda at, edit: sheet_tabs.leave(book, at),
            "tab": lambda at, edit: sheet_tabs.tinted(book.sheet_root(at), edit["color"]),
            "grid": lambda at, edit: sheet_ways.gridded(book.sheet_root(at), bool(edit["on"])),
        }

    # Those that go by what the cells hold: formulas are worked out before them.
    VALUES = frozenset({"sort", "chart", "tidy", "widths", "table", "pivot"})
    # Those that leave the sheet they're about as it is, and say themselves which one changes.
    BESIDE = frozenset({"chart", "unchart", "pivot", "unpivot"})
    # Those after which no cell says anything else than before.
    QUIET = frozenset(
        {"look", "widths", "heights", "freeze", "filter", "rule", "unrule", "choices", "tidy",
         "chart", "unchart", "pivot", "add_sheet", "tab", "grid"}
    )  # fmt: skip

    @property
    def wardrobe(self) -> Wardrobe:
        if self._wardrobe is None:
            self._wardrobe = Wardrobe(self.book)
        return self._wardrobe

    def __contains__(self, op: object) -> bool:
        return op in self.known

    def do(self, index: int, edit: dict[str, Any]) -> None:
        self.places = None
        op = str(edit["op"])
        mine = Came(int(edit.get("change") or 0), op, index, None)
        if edit.get("at") and op not in ("chart", "pivot"):
            areas = self.areas(index, edit)
            mine.box = (
                min(one[0] for one in areas), min(one[1] for one in areas),
                max(one[2] for one in areas), max(one[3] for one in areas),
            )  # fmt: skip
        elif op == "tidy":
            mine.box = used(self.book.sheet_root(index))
        self.came.append(mine)
        self.known[op](index, edit)
        if op not in self.BESIDE:
            self.book.dirty.add(index)

    def areas(self, index: int, edit: dict[str, Any]) -> list[Box]:
        return boxes(self.book, index, str(edit.get("at") or ""))

    def look(self, index: int, edit: dict[str, Any]) -> None:
        cells = Cells(self.book.sheet_root(index))
        kind, line = edit.get("edges") or ("", [])
        edges = (str(kind), list(line)) if kind else None
        for box in self.areas(index, edit):
            first = cells.at(*box[:2])
            if edit.get("plain") and first is not None and self.book.format_of(first) != "General":
                continue  # It has a number format already.
            dress(self.wardrobe, cells, box, edit.get("look") or {}, edges)

    def widths(self, index: int, edit: dict[str, Any]) -> None:
        root = self.book.sheet_root(index)
        if edit.get("at"):
            columns = {c for b in self.areas(index, edit) for c in range(b[1], b[3] + 1)}
        else:
            area = used(root)
            columns = set(range(area[1], area[3] + 1)) if area else set()
        if width := float(edit.get("width") or 0):
            widen(root, {c: min(255.0, max(1.0, width)) for c in columns})
        else:
            grow = bool(edit.get("grow"))  # Only those that are too narrow.
            sheet_tidy.fit(self.book, index, columns, sheet_tidy.NARROW if grow else 4, grow)

    def heights(self, index: int, edit: dict[str, Any]) -> None:
        cells, points = Cells(self.book.sheet_root(index)), float(edit.get("height") or 0)
        for box in self.areas(index, edit):
            for r in range(box[0], box[2] + 1):
                row = cells.row(r)
                for name in ("ht", "customHeight"):
                    row.attrib.pop(name, None)
                if points:
                    row.set("ht", f"{min(409.0, points):g}")
                    row.set("customHeight", "1")

    def merge(self, index: int, edit: dict[str, Any]) -> None:
        root = self.book.sheet_root(index)
        cells = Cells(root)
        for box in self.areas(index, edit):
            if box[:2] == box[2:]:
                raise bad("One cell alone can't be merged.")
            for r, c, cell in cells.over(box, False):
                if (r, c) != box[:2]:
                    self.typed.add((index, r, c))
                    sheet_pivoting.emptied(cell)
            sheet_ways.merge(root, box)

    def unmerge(self, index: int, edit: dict[str, Any]) -> None:
        for box in self.areas(index, edit):
            sheet_ways.unmerge(self.book.sheet_root(index), box)

    def freeze(self, index: int, edit: dict[str, Any]) -> None:
        rows, cols = int(edit.get("rows") or 0), int(edit.get("cols") or 0)
        sheet_ways.freeze(self.book.sheet_root(index), rows, cols)

    def filter(self, index: int, edit: dict[str, Any]) -> None:
        areas = self.areas(index, edit) if edit.get("at") else []
        sheet_ways.filtered(self.book, index, areas[0] if areas else None)

    def sort(self, index: int, edit: dict[str, Any]) -> None:
        keys = [(int(column), bool(down)) for column, down in edit["by"]]
        last = [int(r) for r in edit.get("last") or ()]
        self.places = sheet_sorting.sort(self.book, index, self.areas(index, edit)[0], keys, last)

    def clear(self, index: int, edit: dict[str, Any]) -> None:
        """Cells that say nothing any more. What they look like stays."""
        cells = Cells(self.book.sheet_root(index))
        for box in self.areas(index, edit):
            for r, c, cell in cells.over(box, False):
                self.typed.add((index, r, c))
                sheet_pivoting.emptied(cell)

    def fill(self, index: int, edit: dict[str, Any]) -> None:
        box, beside = self.areas(index, edit)[0], edit.get("beside")
        self.typed |= sheet_filling.fill(
            self.book, self.wardrobe, index, box, str(edit["input"]),
            None if beside is None else int(beside),
        )  # fmt: skip

    def grow(self, index: int, edit: dict[str, Any]) -> None:
        sheet_filling.grow(self.book, index, self.areas(index, edit)[0])

    def totals(self, index: int, edit: dict[str, Any]) -> None:
        does = {int(c): str(what) for c, what in edit["does"].items()}
        self.typed |= sheet_filling.add_totals(self.book, index, self.areas(index, edit)[0], does)

    def table(self, index: int, edit: dict[str, Any]) -> None:
        totals = {int(c): str(does) for c, does in (edit.get("totals") or {}).items()}
        sheet_tabling.make(
            self.book,
            index,
            self.areas(index, edit)[0],
            str(edit.get("name") or ""),
            str(edit.get("style") or "TableStyleMedium2"),
            totals or None,
        )

    def rule(self, index: int, edit: dict[str, Any]) -> None:
        said = edit["rule"]
        if said.get("look"):
            said = {**said, "look": self.wardrobe.said(said["look"])}
        for box in self.areas(index, edit):
            rule(self.book, self.wardrobe, index, box, said)

    def unrule(self, index: int, edit: dict[str, Any]) -> None:
        root = self.book.sheet_root(index)
        for box in self.areas(index, edit) if edit.get("at") else [None]:
            unruled(root, box)

    def choices(self, index: int, edit: dict[str, Any]) -> None:
        root = self.book.sheet_root(index)
        words = [str(one) for one in edit.get("words") or []]
        for box in self.areas(index, edit):
            if not words and not edit.get("source"):
                sheet_ways.unlisted(root, box)
            else:
                sheet_ways.choices(root, box, words, str(edit.get("source") or ""))

    def tidy(self, index: int, edit: dict[str, Any]) -> None:
        areas = self.areas(index, edit) if edit.get("at") else [None]
        for box in areas:
            sheet_tidy.tidy(self.book, self.wardrobe, index, box)

    def chart(self, source: int, edit: dict[str, Any]) -> None:
        """A chart of some cells, or `of` the pivot table made just before it: on their sheet, `on`
        another one, or on a `new` one."""
        book = self.book
        if edit.get("of") == "pivot":
            source, area = self.summed()
            areas = [area]
        else:
            areas = boxes(book, source, str(edit["at"]))
        index = source
        chart = sheet_charting.about(
            book, source, areas, str(edit["kind"]), edit.get("by_rows"),
            tuple(edit.get("lines") or ()),
        )  # fmt: skip
        if edit.get("new"):
            index = sheet_tabs.add(book, str(edit["new"]))
            sheet_ways.gridded(book.sheet_root(index), False)
        elif edit.get("on"):
            index = book.numbered(str(edit["on"]))
        chart.title = str(edit.get("title") or "")
        chart.stacked = str(edit.get("stacked") or "")
        chart.numbers = bool(edit.get("numbers"))
        chart.across, chart.up = str(edit.get("across") or ""), str(edit.get("up") or "")
        size = size_for(chart)
        old = self.found(index, str(edit["instead"])) if edit.get("instead") else None
        if edit.get("where"):
            where = boxes(book, index, str(edit["where"]))[0]
            row, col = where[:2]
            if where[:2] != where[2:]:  # An area: as large as that.
                sizes = sheet_charting.sizes_of(book, index)
                wide = sum(sizes.across(c) for c in range(where[1], where[3] + 1))
                tall = sum(sizes.down(r) for r in range(where[0], where[2] + 1))
                size = max(200, int(wide)), max(140, int(tall))
        elif old:
            row, col = old.row, old.col
        else:
            near = around(book, index, areas) if source == index else (1, 0, 0, -1)
            row, col = sheet_charting.room(book, index, near, *size)
        self.charts.append(sheet_charting.hang(book, index, chart, row, col, size, old))
        self.came[-1].sheet, self.came[-1].part = index, self.charts[-1]
        if old:
            sheet_charting.take_down(book, index, old)

    def summed(self) -> tuple[int, Box]:
        """The last pivot table without what all of it comes to: its sheet, and its cells."""
        last = next((one for one in reversed(self.came) if one.op == "pivot" and one.part), None)
        place = pivot_upkeep.body(self.book, last.part) if last else None
        if last is None or place is None:
            raise bad("There's no pivot table to draw.")
        return last.sheet, place

    def unchart(self, index: int, edit: dict[str, Any]) -> None:
        sheet_charting.take_down(self.book, index, self.found(index, str(edit["chart"])))

    def pivot(self, index: int, edit: dict[str, Any]) -> None:
        box = self.areas(index, edit)[0]
        there, part = sheet_pivoting.make(self.book, self.wardrobe, index, box, edit)
        self.pivots.add(part)
        self.came[-1].sheet, self.came[-1].part = there, part
        sheet_tidy.fit(self.book, there, pivot_upkeep.columns(self.book, part), 9)

    def unpivot(self, index: int, edit: dict[str, Any]) -> None:
        there, part, cache, _, _ = pivot_upkeep.by_name(self.book, str(edit["pivot"]))
        pivot_upkeep.take_down(self.book, there, part, cache)

    def found(self, index: int, said: str) -> sheet_charting.Hung:
        """A chart by its title, or by its number on the sheet."""
        there = sheet_charting.hung(self.book, index)
        word = said.strip().casefold()
        for one in there:
            if one.title and one.title.casefold() == word:
                return one
        digits = re.search(r"\d+", word)
        if digits and 0 < int(digits[0]) <= len(there):
            return there[int(digits[0]) - 1]
        if len(there) == 1 and word in ("", "chart", "the chart"):
            return there[0]
        names = ", ".join(f'{n + 1}. "{one.title}"' for n, one in enumerate(there)) or "none"
        raise bad(f'There\'s no chart "{said}" on this sheet. It has: {names}.')

    def add_sheet(self, index: int, edit: dict[str, Any]) -> None:
        self.came[-1].sheet = sheet_tabs.add(self.book, str(edit["name"]))

    def moved(self, index: int, shift: Shift) -> None:
        """Rows or columns came or went after all that was done so far."""
        for one in self.came:
            if one.sheet == index and one.box:
                one.box = corners(shift.reference(named(one.box)))

    def settled(self) -> list[Came]:
        """Where everything is in the end. Sheets that went aren't counted any more."""
        gone = sorted(self.book.gone)
        for one in self.came:
            if one.op == "chart":
                there = sheet_charting.hung(self.book, one.sheet)
                one.box = next((h.box for h in there if h.part == one.part), None)
            elif one.op == "pivot" and self.book.package.has(one.part):
                one.box = pivot_upkeep.whole(self.book, one.part)
            one.sheet -= sum(n < one.sheet for n in gone)
        return self.came

    def finish(self) -> None:
        """When all is done: the numbers beside new charts, and sheets that go."""
        for part in self.charts:
            sheet_charting.refreshed(self.book, part)
        if self.book.gone:
            sheet_tabs.swept(self.book)
