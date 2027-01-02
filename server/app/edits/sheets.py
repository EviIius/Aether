"""A model's steps on a spreadsheet beyond its cells (SPEC §F23): looks, charts, pivot tables,
sorting, highlights, sheets. Each is read against the sheet as the ones before it leave it, and
kept as operations of the spreadsheet engine (files/sheet_steps.py) with exact places, and as
words for the card. What was asked for is kept too: when the file has changed since, a step is read
again, so that "sort by Amount" takes in the rows that came."""

from __future__ import annotations

from collections.abc import Callable

from ..files import sheet_charting
from ..files.sheet_grid import Box
from .desk import Asked, Desk, SheetStep, Spot, at
from .sheet_draws import charted, hanging, pivoted
from .sheet_looks import dropped, formatted, frozen, highlighted, merged, tidy, widths
from .sheet_rows import doubles, filtered, sorted_by, struck, tabled, totaled, widened
from .text import Change, Refused

# The sheets ---------------------------------------------------------------------------------------


def added(spot: Spot) -> Asked:
    name = spot.desk.free(spot.step.name or spot.step.on or spot.step.title or "Sheet")
    return Asked([{"op": "add_sheet", "name": name}], f'Add a sheet "{name}"', "add", name)


def renamed(spot: Spot) -> Asked:
    name = spot.step.name.strip() or spot.step.title.strip()
    if not name:
        raise Refused("say in name what it's to be called")
    edit = {"op": "rename_sheet", "name": name}
    return Asked([edit], f'Call the sheet "{spot.sheet}" "{name}"')


def deleted(spot: Spot) -> Asked:
    return Asked([{"op": "delete_sheet"}], f'Delete the sheet "{spot.sheet}"', "remove")


def removed(spot: Spot) -> Asked:
    step, what = spot.step, spot.step.what
    if what in ("chart", "charts"):
        there = sheet_charting.hung(spot.desk.book, spot.index)
        said = (step.title or step.name).strip()
        if what == "charts" and not said and there:
            edits = [{"op": "unchart", "chart": str(n)} for n in range(len(there), 0, -1)]
            count = f"{len(there)} charts" if len(there) > 1 else "the chart"
            return Asked(edits, f"Remove {count}", "remove")
        if not said and len(there) > 1:
            names = ", ".join(f'"{one.title}"' for one in there)
            raise Refused(f"say in title which chart: {names}")
        home, one = hanging(spot, said)
        mine = [other.ident for other in sheet_charting.hung(spot.desk.book, home)]
        name = one.title or str(mine.index(one.ident) + 1)
        words = f'Remove the chart "{one.title}"' if one.title else "Remove the chart"
        return Asked([{"op": "unchart", "chart": name}], words, "remove", index=home)
    if what == "highlights":
        areas = spot.chosen(rows=True) if spot.area() else ([], "")
        where = f" from {areas[1]}" if areas[1] else ""
        return Asked(
            [{"op": "unrule", "at": at(areas[0])}], f"Remove the highlights{where}", "remove"
        )
    if what == "filter":
        return Asked([{"op": "filter", "at": ""}], "Remove the filter buttons", "remove")
    if what == "dropdown":
        cells, name = spot.chosen(rows=True)
        return Asked(
            [{"op": "choices", "at": at(cells)}], f"Remove the lists from {name}", "remove"
        )
    if what == "pivot":
        said = (step.name or step.title or step.on or spot.sheet).strip()
        return Asked(
            [{"op": "unpivot", "pivot": said}], f'Remove the pivot table "{said}"', "remove"
        )
    raise Refused("say in what: chart, charts, highlights, filter, dropdown or pivot")


READ: dict[str, Callable[[Spot], Asked]] = {
    "tidy": tidy, "format": formatted, "width": widths, "freeze": frozen, "merge": merged,
    "unmerge": merged, "sort": sorted_by, "filter": filtered, "table": tabled,
    "highlight": highlighted, "dropdown": dropped, "chart": charted, "pivot": pivoted,
    "add_column": widened, "add_total": totaled, "delete_rows": struck,
    "remove_duplicates": doubles, "add_sheet": added, "rename_sheet": renamed,
    "delete_sheet": deleted, "remove": removed,
}  # fmt: skip


def read(
    desk: Desk, step: SheetStep, sheet: str, near: Box | None = None, dated: str = ""
) -> Change:
    """A step as a change to the workbook as it stands."""
    try:
        index = desk.index(step.cells.rpartition("!")[0] or sheet)
    except Refused:
        if step.action != "add_sheet":  # That's the one which isn't there yet.
            raise
        index = desk.index("")
    asked = READ[step.action](Spot(desk, index, step, near, dated))
    index = index if asked.index is None else asked.index
    change: Change = {
        "do": "step",
        "sheet": desk.key(index),
        "name": desk.name(index),
        "asked": step.model_dump(exclude_defaults=True),
        "edits": asked.edits,
        "text": asked.text,
        "kind": asked.kind,
    }
    if asked.makes:
        change["makes"] = asked.makes
    if asked.old:
        change["old"] = asked.old
    return change
