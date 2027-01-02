"""Write an Excel workbook (.xlsx) from the tables in Markdown, with no dependencies.

Each table becomes a sheet, named by the heading above it, with a bold, shaded, frozen
header row, a filter, and columns sized to their contents. Cells are typed the way a person
would expect: "$1,200.00" is a currency number, "12%" a percentage, "2026-12-06" a date,
"02134" stays text. A cell starting with "=" is a formula only if it uses the plain
spreadsheet functions below; anything else (links, DDE, other workbooks) stays as text, so
a formula from a web page can't run when the file is opened.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime

from .markdown import Code, Heading, ListBlock, Paragraph, Table, first_heading, parse, plain
from .package import (
    APP,
    DECLARATION,
    OFFICE,
    OPEN_XML,
    content_types,
    core,
    package,
    relationship,
    relationships,
    root_relationships,
)
from .package import text as xml

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
SHEET = f"{OPEN_XML}.spreadsheetml"
MIME = f"{SHEET}.sheet"

FUNCTIONS = {
    "ABS",
    "AND",
    "AVERAGE",
    "AVERAGEIF",
    "AVERAGEIFS",
    "CEILING",
    "CONCAT",
    "CONCATENATE",
    "COUNT",
    "COUNTA",
    "COUNTBLANK",
    "COUNTIF",
    "COUNTIFS",
    "DATE",
    "DATEDIF",
    "DAY",
    "DAYS",
    "EDATE",
    "EOMONTH",
    "EXP",
    "FLOOR",
    "FV",
    "IF",
    "IFERROR",
    "IFS",
    "INDEX",
    "INT",
    "IPMT",
    "IRR",
    "ISBLANK",
    "ISNUMBER",
    "LARGE",
    "LEFT",
    "LEN",
    "LN",
    "LOG",
    "LOG10",
    "LOWER",
    "MATCH",
    "MAX",
    "MAXIFS",
    "MEDIAN",
    "MID",
    "MIN",
    "MINIFS",
    "MOD",
    "MONTH",
    "NETWORKDAYS",
    "NOT",
    "NOW",
    "NPER",
    "NPV",
    "OR",
    "PERCENTILE",
    "PMT",
    "POWER",
    "PPMT",
    "PRODUCT",
    "PV",
    "RANK",
    "RATE",
    "RIGHT",
    "ROUND",
    "ROUNDDOWN",
    "ROUNDUP",
    "SIGN",
    "SMALL",
    "SQRT",
    "STDEV",
    "SUBTOTAL",
    "SUM",
    "SUMIF",
    "SUMIFS",
    "SUMPRODUCT",
    "TEXT",
    "TODAY",
    "TRIM",
    "UPPER",
    "VALUE",
    "VAR",
    "VLOOKUP",
    "HLOOKUP",
    "XLOOKUP",
    "WEEKDAY",
    "YEAR",
    "YEARFRAC",
    "STDEV.S",
    "STDEV.P",
    "VAR.S",
    "VAR.P",
    "RANK.EQ",
    "PERCENTILE.INC",
}
CALL = re.compile(r"([A-Za-z_][A-Za-z0-9_.]*)\s*\(")
FORMULA_TEXT = re.compile(r"^[A-Za-z0-9_.$:,;+\-*/^&=<>%()\s\"'!]*$")
SHEET_REF = re.compile(r"(?:'([^']+)'|([A-Za-z0-9_]+))!")
NUMBER = re.compile(
    r"^(?P<open>\()?(?P<sign>[-−+])?\s*(?P<money>[$€£])?\s*"
    r"(?P<whole>\d{1,3}(?:,\d{3})+|\d+)(?P<fraction>\.\d+)?\s*(?P<percent>%)?(?P<close>\))?$"
)
ISO_DATE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(?:Z|[+-]00:?00)?)?$"
)
EPOCH = date(1899, 12, 30)
# Functions whose result is an amount of the same kind as what they add up.
AMOUNTS = {"SUM", "AVERAGE", "MIN", "MAX", "MEDIAN", "ROUND"}

# Cell formats (index into cellXfs below).
(
    TEXT, HEADER, INTEGER, DECIMAL, DOLLARS, EUROS, POUNDS, PERCENT, PERCENT_2, DAY, WRAP, MOMENT,
) = range(12)  # fmt: skip
MONEY = {"$": DOLLARS, "€": EUROS, "£": POUNDS}


def column(index: int) -> str:
    name = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        name = chr(65 + rest) + name
    return name


def safe_formula(body: str, sheets: set[str]) -> bool:
    if not body or len(body) > 2000 or not FORMULA_TEXT.match(body):
        return False
    if any(name.upper() not in FUNCTIONS for name in CALL.findall(body)):
        return False
    for match in SHEET_REF.finditer(body):
        if (match.group(1) or match.group(2)) not in sheets:
            return False  # Only this workbook's own sheets.
    return True


def typed(value: str, sheets: set[str]) -> tuple[str, str | float | None, int]:
    """(kind, value, format) for one cell: kind is "n" number, "f" formula, "s" text."""
    clean = value.strip()
    if not clean:
        return "s", None, TEXT
    if clean.startswith("=") and safe_formula(clean[1:].strip(), sheets):
        return "f", clean[1:].strip(), TEXT  # Its column's number format is applied later.
    found = NUMBER.match(clean.replace(" ", "") if len(clean) < 40 else "")
    if found and bool(found.group("open")) == bool(found.group("close")):
        whole = found.group("whole")
        digits = whole.replace(",", "") + (found.group("fraction") or "")[1:]
        if (len(whole) > 1 and whole.startswith("0") and "," not in whole) or len(digits) > 15:
            return "s", clean, TEXT  # ZIP codes, IDs and account-like numbers stay text.
        number = float(whole.replace(",", "") + (found.group("fraction") or ""))
        if found.group("open") or found.group("sign") in ("-", "−"):
            number = -number
        decimals = len(found.group("fraction") or "") - 1
        if found.group("percent"):
            return "n", number / 100, PERCENT if decimals <= 0 else PERCENT_2
        if found.group("money"):
            return "n", number, MONEY[found.group("money")]
        if "," in whole:
            return "n", number, INTEGER if decimals <= 0 else DECIMAL
        return "n", number, TEXT  # Plain numbers ("2026", "3.5") keep the General format.
    day = ISO_DATE.match(clean)
    if day:
        try:
            moment = date(int(day.group(1)), int(day.group(2)), int(day.group(3)))
        except ValueError:
            return "s", clean, TEXT
        days = float((moment - EPOCH).days)
        if day.group(4) is None:
            return "n", days, DAY
        seconds = sum(
            int(one or 0) * n for one, n in zip(day.groups()[3:], (3600, 60, 1), strict=True)
        )
        return ("n", days + seconds / 86_400, MOMENT) if seconds < 86_400 else ("s", clean, TEXT)
    return "s", clean, WRAP if len(clean) > 60 or "\n" in clean else TEXT


def sheet_name(title: str, usual: str = "Sheet1") -> str:
    """A name a sheet can have."""
    return re.sub(r"[\[\]:*?/\\]", " ", title).strip().strip("'")[:31].strip() or usual


def sheet_names(tables: list[tuple[str, Table]]) -> list[str]:
    names: list[str] = []
    for index, (title, _) in enumerate(tables, 1):
        name = sheet_name(title, f"Table {index}")
        base, n = name, 2
        while name.casefold() in (x.casefold() for x in names) or name.casefold() == "history":
            suffix = f" ({n})"
            name = base[: 31 - len(suffix)] + suffix
            n += 1
        names.append(name)
    return names


def worksheet(rows: list[list[str]], sheets: set[str], first: bool) -> str:
    height = len(rows)
    width = max((len(r) for r in rows), default=1)
    widths = [8.0] * width
    cells_by_row = [
        [("s", v.strip() or None, HEADER) if r == 0 else typed(v, sheets) for v in row]
        for r, row in enumerate(rows)
    ]
    # A formula shows its result the way the numbers in its column are shown.
    formats: list[int] = []
    for c in range(width):
        seen = [
            cell[2]
            for row in cells_by_row[1:]
            if c < len(row)
            for cell in [row[c]]
            if cell[0] == "n"
        ]
        formats.append(max(set(seen), key=seen.count) if seen else TEXT)

    def look(r: int, c: int, deep: int = 0) -> int:
        """A formula's number format. In a column of formulas alone it's that of the first cell
        it adds up, as in Excel: the total of three prices is a price."""
        body = str(cells_by_row[r][c][1])
        if formats[c] != TEXT or deep > 8 or re.search(r"[/&<>=^]", body):
            return formats[c]
        name = re.match(r"\s*([A-Z]+)\(", body)
        first = re.search(r"(?<![A-Z$!'])\$?([A-Z]{1,3})\$?(\d{1,7})(?!\()", body)
        if first is None or (name and name[1] not in AMOUNTS):
            return TEXT
        row, col = int(first[2]) - 1, sum(
            (ord(letter) - 64) * 26**n for n, letter in enumerate(reversed(first[1]))
        ) - 1  # fmt: skip
        if row >= height or col >= len(cells_by_row[row]) or (row, col) == (r, c):
            return TEXT
        kind, _, form = cells_by_row[row][col]
        return form if kind == "n" else look(row, col, deep + 1) if kind == "f" else TEXT

    body = []
    for r, row in enumerate(cells_by_row, 1):
        cells = []
        for c, (kind, content, form) in enumerate(row):
            ref = f"{column(c)}{r}"
            if content is None:
                if r == 1:
                    cells.append(f'<c r="{ref}" s="{HEADER}"/>')
                continue
            shown = rows[r - 1][c].strip()
            longest = max(len(line) for line in shown.split("\n"))
            widths[c] = max(widths[c], min(60.0, longest * 1.1 + 2))
            if kind == "f":
                cells.append(f'<c r="{ref}" s="{look(r - 1, c)}"><f>{xml(str(content))}</f></c>')
            elif kind == "n":
                cells.append(f'<c r="{ref}" s="{form}"><v>{float(content):.15g}</v></c>')
            else:
                cells.append(
                    f'<c r="{ref}" s="{form}" t="inlineStr"><is><t xml:space="preserve">'
                    f"{xml(str(content))}</t></is></c>"
                )
        body.append(f'<row r="{r}">{"".join(cells)}</row>')
    last = f"{column(width - 1)}{max(height, 1)}"
    frozen = (
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '<selection pane="bottomLeft" activeCell="A2" sqref="A2"/>'
        if height > 1
        else ""
    )
    cols = "".join(
        f'<col min="{i}" max="{i}" width="{w:.1f}" customWidth="1"/>'
        for i, w in enumerate(widths, 1)
    )
    filtered = f'<autoFilter ref="A1:{last}"/>' if height > 1 else ""
    selected = ' tabSelected="1"' if first else ""
    return (
        f'{DECLARATION}<worksheet xmlns="{MAIN}" xmlns:r="{R}"><dimension ref="A1:{last}"/>'
        f'<sheetViews><sheetView{selected} workbookViewId="0">{frozen}</sheetView></sheetViews>'
        '<sheetFormatPr defaultRowHeight="15"/>'
        f"<cols>{cols}</cols><sheetData>{''.join(body)}</sheetData>{filtered}"
        '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>'
        "</worksheet>"
    )


def xf(number: int, extra: str = "", font: int = 0, fill: int = 0, border: int = 0) -> str:
    applied = ' applyNumberFormat="1"' if number else ""
    return (
        f'<xf numFmtId="{number}" fontId="{font}" fillId="{fill}" borderId="{border}" '
        f'xfId="0"{applied}{extra}'
    )


FORMATS = [
    xf(0) + "/>",
    xf(0, ' applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">', 1, 2, 1)
    + '<alignment vertical="center"/></xf>',
    xf(3) + "/>",
    xf(4) + "/>",
    xf(164) + "/>",
    xf(165) + "/>",
    xf(166) + "/>",
    xf(9) + "/>",
    xf(10) + "/>",
    xf(167) + "/>",
    xf(0, ' applyAlignment="1">') + '<alignment vertical="top" wrapText="1"/></xf>',
    xf(22) + "/>",
]
FONTS = "".join(
    f'<font>{"<b/>" if bold else ""}<sz val="11"/><color rgb="FF{color}"/>'
    '<name val="Aptos Narrow"/><family val="2"/></font>'
    for bold, color in ((False, "1F2328"), (True, "0F172A"))
)
STYLES = (
    f'{DECLARATION}<styleSheet xmlns="{MAIN}"><numFmts count="4">'
    '<numFmt numFmtId="164" formatCode="&quot;$&quot;#,##0.00"/>'
    '<numFmt numFmtId="165" formatCode="&quot;€&quot;#,##0.00"/>'
    '<numFmt numFmtId="166" formatCode="&quot;£&quot;#,##0.00"/>'
    '<numFmt numFmtId="167" formatCode="yyyy\\-mm\\-dd"/></numFmts>'
    f'<fonts count="2">{FONTS}</fonts>'
    '<fills count="3"><fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFF1F4F8"/><bgColor indexed="64"/>'
    "</patternFill></fill></fills>"
    '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border>'
    '<border><left/><right/><top/><bottom style="thin"><color rgb="FFC9D1DC"/></bottom>'
    "<diagonal/></border></borders>"
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    f'<cellXfs count="{len(FORMATS)}">{"".join(FORMATS)}</cellXfs>'
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    "</styleSheet>"
)


def tables_of(markdown: str) -> list[tuple[str, list[list[str]]]]:
    """Every table with the heading above it; without tables, the text as one column."""
    blocks = parse(markdown)
    found: list[tuple[str, Table]] = []
    heading = ""
    for block in blocks:
        if isinstance(block, Heading):
            heading = plain(block.runs)
        elif isinstance(block, Table):
            found.append((heading, block))
    if found:
        names = sheet_names(found)
        return [
            (
                name,
                [
                    [plain(c) for c in table.header],
                    *[[plain(c) for c in row] for row in table.rows],
                ],
            )
            for name, (_, table) in zip(names, found, strict=True)
        ]
    lines: list[list[str]] = []
    for block in blocks:
        if isinstance(block, Heading | Paragraph):
            lines.append([plain(block.runs)])
        elif isinstance(block, ListBlock):
            lines += [[plain(item.runs)] for item in block.items]
        elif isinstance(block, Code):
            lines += [[line] for line in block.text.split("\n")]
    return [(first_heading(blocks)[:31].strip() or "Notes", [["Notes"], *lines])]


def build(markdown: str, title: str = "", moment: datetime | None = None) -> bytes:
    return written(tables_of(markdown), title, moment or datetime.now(UTC))


def written(sheets: list[tuple[str, list[list[str]]]], title: str, moment: datetime) -> bytes:
    """A workbook of some tables, each on a sheet of its own. Their first rows are headings."""
    names = {name for name, _ in sheets}
    parts: dict[str, str] = {}
    types = {
        "xl/workbook.xml": f"{SHEET}.sheet.main+xml",
        "xl/styles.xml": f"{SHEET}.styles+xml",
    }
    links, entries, filters = [], [], []
    for index, (name, rows) in enumerate(sheets, 1):
        part = f"worksheets/sheet{index}.xml"
        parts[f"xl/{part}"] = worksheet(rows, names, index == 1)
        types[f"xl/{part}"] = f"{SHEET}.worksheet+xml"
        links.append(relationship(f"rId{index}", f"{OFFICE}/worksheet", part))
        entries.append(f'<sheet name="{xml(name)}" sheetId="{index}" r:id="rId{index}"/>')
        if len(rows) > 1:
            width = max(len(r) for r in rows)
            quoted = name.replace("'", "''")
            area = f"'{quoted}'!$A$1:${column(width - 1)}${len(rows)}"
            filters.append(
                f'<definedName name="_xlnm._FilterDatabase" localSheetId="{index - 1}" '
                f'hidden="1">{xml(area)}</definedName>'
            )
    links.append(relationship(f"rId{len(sheets) + 1}", f"{OFFICE}/styles", "styles.xml"))
    defined = f"<definedNames>{''.join(filters)}</definedNames>" if filters else ""
    parts.update(
        {
            "[Content_Types].xml": content_types(types),
            "_rels/.rels": root_relationships("xl/workbook.xml"),
            "xl/workbook.xml": (
                f'{DECLARATION}<workbook xmlns="{MAIN}" xmlns:r="{R}">'
                f"<bookViews><workbookView/></bookViews><sheets>{''.join(entries)}</sheets>"
                f'{defined}<calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>'
            ),
            "xl/_rels/workbook.xml.rels": relationships(*links),
            "xl/styles.xml": STYLES,
            "docProps/core.xml": core(title or sheets[0][0], moment),
            "docProps/app.xml": APP,
        }
    )
    return package(parts, moment)


def has_table(markdown: str) -> bool:
    return any(isinstance(b, Table) for b in parse(markdown))
