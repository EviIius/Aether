"""A pivot table as a file has it: the list it's made of, kept beside it (its cache), and what
stands where. The same words Excel writes, so that it opens as a pivot table there, with its
fields to pull about. It's told to work it out again when it opens the file."""

from __future__ import annotations

from collections.abc import Callable
from xml.sax.saxutils import escape, quoteattr

from .calc import Fault, Value
from .number_format import serial_date
from .ooxml import fit
from .pivots import UNITS, Axis, Items, Line, Source, Worked, span
from .sheet_cells import S
from .sheet_grid import Box, named

R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
X14 = "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main"
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
SPACES = f'xmlns="{S}" xmlns:r="{R}"'
GROUPS = {"months": "Months", "quarters": "Quarters", "years": "Years"}
LONG = 255


def said(text: str) -> str:
    """Words as an attribute, with the line breaks Excel keeps in them."""
    return quoteattr(fit(text).replace("\n", "_x000a_"))


def day(value: float, epoch1904: bool) -> str:
    return serial_date(value, epoch1904).replace(microsecond=0).isoformat()


class Fields:
    """The fields of a cache: a list's columns, and behind them the coarser groupings of its
    dates. The finest is the column's own."""

    def __init__(self, worked: Worked) -> None:
        heads = worked.source.heads
        self.extra: list[Axis] = []
        self.own: dict[int, Axis] = {}  # How a column's dates are grouped.
        self.parent: dict[int, int] = {}
        self.at: dict[Axis, int] = {Axis(n): n for n in range(len(heads))}
        units: dict[int, set[str]] = {}
        for axis in worked.items:
            if axis.by:
                units.setdefault(axis.column, set()).add(axis.by)
        for column, those in sorted(units.items()):
            before = column
            for n, unit in enumerate(sorted(those, key=UNITS.index)):
                axis = Axis(column, unit)
                if n == 0:
                    self.own[column] = axis
                    self.at[axis] = column
                    continue
                self.at[axis] = self.parent[before] = before = len(heads) + len(self.extra)
                self.extra.append(axis)
        self.axes = [self.own.get(n, Axis(n)) for n in range(len(heads))] + self.extra

    def name(self, source: Source, n: int) -> str:
        if n < len(source.heads):
            return source.heads[n]
        base = GROUPS[self.axes[n].by]
        taken = {head.casefold() for head in source.heads}
        mine = [GROUPS[one.by] for one in self.extra[: n - len(source.heads)]]
        name, count = base, 1 + mine.count(base)
        while count > 1 or name.casefold() in taken:
            count = max(2, count)
            name = f"{base}{count}"
            if name.casefold() not in taken:
                break
            count += 1
        return name


def item(value: Value, dated: bool, epoch1904: bool) -> str:
    if value is None or value == "":
        return "<m/>"
    if isinstance(value, bool):
        return f'<b v="{int(value)}"/>'
    if isinstance(value, Fault):
        return f"<e v={said(value.code)}/>"
    if isinstance(value, str):
        return f"<s v={said(value)}/>"
    return f'<d v="{day(value, epoch1904)}"/>' if dated else f'<n v="{value:.17g}"/>'


def kinds(source: Source, column: int) -> str:
    """What sort of things a column has, as a cache says it."""
    values = source.column(column)
    there = [v for v in values if v not in (None, "")]
    numbers = [v for v in there if isinstance(v, float) and not isinstance(v, bool)]
    words, empty = len(there) > len(numbers), len(there) < len(values)
    dated, out = source.dated[column] and bool(numbers), []
    if not words and not empty:
        out.append('containsSemiMixedTypes="0"')
    if not words and (dated or not numbers):
        out.append('containsNonDate="0"')
    if dated:
        out.append('containsDate="1"')
    if not words:
        out.append('containsString="0"')
    if empty:
        out.append('containsBlank="1"')
    if words and numbers:
        out.append('containsMixedTypes="1"')
    if dated:
        low, high = int(min(numbers)), int(max(numbers)) + 1
        out.append(f'minDate="{day(low, source.epoch1904)}"')
        out.append(f'maxDate="{day(high, source.epoch1904)}"')
    elif numbers:
        out.append('containsNumber="1"')
        if all(v.is_integer() for v in numbers):
            out.append('containsInteger="1"')
        out.append(f'minValue="{min(numbers):.17g}" maxValue="{max(numbers):.17g}"')
    if any(isinstance(v, str) and len(v) > LONG for v in there):
        out.append('longText="1"')
    return "".join(f" {one}" for one in out)


def cache(
    worked: Worked, fields: Fields, where: str, number: Callable[[str], int], records: str
) -> bytes:
    """What the list has, field by field. `where` says where it stands; `records` is what its
    rows are called, if they're kept too."""
    source, out = worked.source, []
    for n, axis in enumerate(fields.axes):
        mine = n < len(source.heads)
        code = number(source.codes[n]) if mine else 0
        text = f'<cacheField name={said(fields.name(source, n))} numFmtId="{code}"'
        text += ">" if mine else ' databaseField="0">'
        if mine:
            used = axis in worked.items
            shared = plain(worked, n).values if used else []
            text += f"<sharedItems{kinds(source, n)}"
            if used:
                text += f' count="{len(shared)}">'
                text += "".join(item(v, source.dated[n], source.epoch1904) for v in shared)
                text += "</sharedItems>"
            else:
                text += "/>"
        if axis.by:
            text += grouping(worked, fields, n)
        out.append(text + "</cacheField>")
    kept = f'r:id="{records}"' if records else 'saveData="0"'
    count = f' recordCount="{len(source.records)}"' if records else ""
    return (
        f'{HEAD}<pivotCacheDefinition {SPACES} {kept} refreshOnLoad="1" refreshedBy="Aether" '
        f'createdVersion="6" refreshedVersion="6" minRefreshableVersion="3"{count}>'
        f'<cacheSource type="worksheet"><worksheetSource {where}/></cacheSource>'
        f'<cacheFields count="{len(out)}">{"".join(out)}</cacheFields></pivotCacheDefinition>'
    ).encode()


def plain(worked: Worked, column: int) -> Items:
    """A column's own values, also when its dates go by months."""
    axis = Axis(column)
    return worked.items.get(axis) or Items(worked.source, axis)


def grouping(worked: Worked, fields: Fields, n: int) -> str:
    axis, source = fields.axes[n], worked.source
    start, end = span(source, axis.column)
    up = f'par="{fields.parent[n]}" ' if n in fields.parent else ""
    names = worked.items[axis].values
    return (
        f'<fieldGroup {up}base="{axis.column}"><rangePr groupBy="{axis.by}" '
        f'startDate="{start.isoformat()}" endDate="{end.isoformat()}"/>'
        f'<groupItems count="{len(names)}">'
        f"{''.join(f'<s v={said(str(one))}/>' for one in names)}</groupItems></fieldGroup>"
    )


def records(worked: Worked, fields: Fields) -> bytes:
    """The list's rows. What a field has among its items is named by its place there."""
    source, columns = worked.source, []
    for n, axis in enumerate(fields.axes[: len(source.heads)]):
        values = source.column(n)
        if axis in worked.items:
            columns.append([f'<x v="{at}"/>' for at in plain(worked, n).of])
        else:
            columns.append([item(v, source.dated[n], source.epoch1904) for v in values])
    rows = "".join(f"<r>{''.join(one)}</r>" for one in zip(*columns, strict=True))
    text = f'{HEAD}<pivotCacheRecords {SPACES} count="{len(source.records)}">{rows}'
    return (text + "</pivotCacheRecords>").encode()


def no_records() -> bytes:
    return f'{HEAD}<pivotCacheRecords {SPACES} count="0"/>'.encode()


def places(path: tuple[int, ...]) -> str:
    return "".join(f'<x v="{one}"/>' if one else "<x/>" for one in path)


def lines(those: list[Line], several: bool, across: bool) -> str:
    """The lines of one side, each said by what differs from the one before."""
    out: list[str] = []
    before: tuple[int, ...] = ()
    for line in those:
        also = f' i="{line.amount}"' if line.amount else ""
        if line.kind != "data":
            path = line.path or (0,)
            out.append(f'<i t="{line.kind}"{also}>{places(path)}</i>')
            continue
        path = (*line.path, line.amount) if across and several else line.path
        if not path:
            out.append("<i/>")
            continue
        alike = 0
        while alike < min(len(path) - 1, len(before)) and path[alike] == before[alike]:
            alike += 1
        again = f' r="{alike}"' if alike else ""
        out.append(f"<i{again}{also}>{places(path[alike:])}</i>")
        before = path
    tag = "colItems" if across else "rowItems"
    return f'<{tag} count="{len(out)}">{"".join(out)}</{tag}>'


def field(worked: Worked, fields: Fields, n: int, number: Callable[[str], int]) -> str:
    """One of the fields, and what it does in the table."""
    ask, axis, source = worked.ask, fields.axes[n], worked.source
    side = (
        "axisRow" if axis in ask.rows
        else "axisCol" if axis in ask.columns
        else "axisPage" if axis in ask.pages
        else ""
    )  # fmt: skip
    out = f' axis="{side}"' if side else ""
    if n < len(source.heads) and any(one.column == n for one in ask.amounts):
        out += ' dataField="1"'
    if n < len(source.heads) and (code := number(source.codes[n])):
        out += f' numFmtId="{code}"'
    only = ask.only.get(axis)
    if side == "axisPage" and only is not None and len(only) > 1:
        out += ' multipleItemSelectionAllowed="1"'
    out += ' showAll="0"'
    if not side:
        return f"<pivotField{out}/>"
    if side == "axisRow" and ask.most is not None:
        out += ' sortType="descending"'
    quiet = axis in ask.quiet
    if quiet:
        out += ' defaultSubtotal="0"'
    hide = only is not None and not (side == "axisPage" and len(only) == 1)
    items = [
        f'<item{" h=" + quoteattr("1") if hide and at not in (only or ()) else ""} x="{at}"/>'
        for at in range(len(worked.items[axis].values))
    ]
    if not quiet:
        items.append('<item t="default"/>')
    out = f'<pivotField{out}><items count="{len(items)}">{"".join(items)}</items>'
    if side == "axisRow" and ask.most is not None:
        out += (
            '<autoSortScope><pivotArea dataOnly="0" outline="0" fieldPosition="0">'
            '<references count="1"><reference field="4294967294" count="1" selected="0">'
            f'<x v="{ask.most}"/></reference></references></pivotArea></autoSortScope>'
        )
    return out + "</pivotField>"


def sides(tag: str, numbers: list[int]) -> str:
    """Which fields the lines of one side go by."""
    if not numbers:
        return ""
    each = "".join(f'<field x="{n}"/>' for n in numbers)
    return f'<{tag} count="{len(numbers)}">{each}</{tag}>'


def table(
    worked: Worked,
    fields: Fields,
    name: str,
    cache_id: int,
    box: Box,
    captions: tuple[str, str],
    style: str,
    number: Callable[[str], int],
) -> bytes:
    """What stands where."""
    ask, several = worked.ask, len(worked.ask.amounts) > 1
    across = [fields.at[axis] for axis in ask.columns] + ([-2] if several else [])
    first = 0 if several and not ask.columns else 1
    pages = f' rowPageCount="{len(ask.pages)}" colPageCount="1"' if ask.pages else ""
    amounts = ""
    for n, one in enumerate(ask.amounts):
        does = "" if one.does == "sum" else f' subtotal="{one.does}"'
        share = f' showDataAs="{one.share}"' if one.share else ""
        code = f' numFmtId="{number(one.code)}"' if one.code else ""
        amounts += (
            f'<dataField name={said(worked.name(n))} fld="{one.column}"{does}{share} '
            f'baseField="0" baseItem="0"{code}/>'
        )
    above = ""
    for axis in ask.pages:
        only = ask.only.get(axis)
        one_ = f' item="{min(only)}"' if only is not None and len(only) == 1 else ""
        above += f'<pageField fld="{fields.at[axis]}"{one_} hier="-1"/>'
    down, over = captions
    said_ = f" rowHeaderCaption={said(down)}" * bool(down)
    said_ += f" colHeaderCaption={said(over)}" * bool(over and ask.columns)
    each = "".join(field(worked, fields, n, number) for n in range(len(fields.axes)))
    return (
        f'{HEAD}<pivotTableDefinition xmlns="{S}" name={said(name)} cacheId="{cache_id}" '
        'applyNumberFormats="0" applyBorderFormats="0" applyFontFormats="0" '
        'applyPatternFormats="0" applyAlignmentFormats="0" applyWidthHeightFormats="1" '
        'dataCaption="Values" updatedVersion="6" minRefreshableVersion="3" '
        'useAutoFormatting="1" itemPrintTitles="1" createdVersion="6" indent="0" outline="1" '
        f'outlineData="1" multipleFieldFilters="0"{said_}>'
        f'<location ref="{named(box)}" firstHeaderRow="{first}" '
        f'firstDataRow="{worked.heading}" firstDataCol="1"{pages}/>'
        f'<pivotFields count="{len(fields.axes)}">{each}</pivotFields>'
        f"{sides('rowFields', [fields.at[axis] for axis in ask.rows])}"
        f"{lines(worked.down, several, False) if worked.down else ''}"
        f"{sides('colFields', across)}{lines(worked.across, several, True)}"
        f"{f'''<pageFields count="{len(ask.pages)}">{above}</pageFields>''' if above else ''}"
        f'<dataFields count="{len(ask.amounts)}">{amounts}</dataFields>'
        f'<pivotTableStyleInfo name="{escape(style)}" showRowHeaders="1" showColHeaders="1" '
        'showRowStripes="0" showColStripes="0" showLastColumn="1"/>'
        '<extLst><ext uri="{962EF5D1-5CA2-4c93-8EF4-DBF5C05439D2}" '
        f'xmlns:x14="{X14}"><x14:pivotTableDefinition hideValuesRow="1"/></ext></extLst>'
        "</pivotTableDefinition>"
    ).encode()
