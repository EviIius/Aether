"""Workbooks as Excel shows them: colours, fonts and lines, table and pivot styles, conditional
formatting, charts and pictures on a sheet, notes, links and drop-down lists. The workbooks are
invented, and written here part by part."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

import app.files.sheet_model as sheet_model
from app.documents.extract import workbook
from app.edits.cells import sheets as told_sheets
from app.files.sheet import Delimited, Workbook, position
from app.files.sheet_looks import tinted
from app.files.sheet_model import CHARTS
from app.library.worker import tables
from tests.test_chat import chat_app  # noqa: F401 - the app, as a fixture.
from tests.test_files import png

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
KIT = "http://schemas.openxmlformats.org/package/2006/relationships"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
THEME = (
    f'<a:theme xmlns:a="{A}"><a:themeElements><a:clrScheme name="x">'
    '<a:dk1><a:srgbClr val="000000"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>'
    '<a:dk2><a:srgbClr val="44546A"/></a:dk2><a:lt2><a:srgbClr val="E7E6E6"/></a:lt2>'
    + "".join(
        f'<a:accent{n}><a:srgbClr val="{rgb}"/></a:accent{n}>'
        for n, rgb in enumerate(["4472C4", "ED7D31", "A5A5A5", "FFC000", "5B9BD5", "70AD47"], 1)
    )
    + '<a:hlink><a:srgbClr val="0563C1"/></a:hlink><a:folHlink><a:srgbClr val="954F72"/>'
    "</a:folHlink></a:clrScheme></a:themeElements></a:theme>"
)


def related(*links: tuple[str, str, str]) -> str:
    """Relationships: kind, target, and "External" for an address."""
    listed = "".join(
        f'<Relationship Id="rId{n}" Type="{kind if "/" in kind else f"{RELS}/{kind}"}" '
        f'Target="{target}"{f' TargetMode="{mode}"' if mode else ""}/>'
        for n, (kind, target, mode) in enumerate(links, 1)
    )
    return f'<Relationships xmlns="{KIT}">{listed}</Relationships>'


def book(
    *sheets: str,
    styles: str = "",
    names: str = "",
    kinds: dict[int, str] | None = None,
    parts: Mapping[str, str | bytes] | None = None,
) -> bytes:
    """A workbook of these sheets ("Sheet1", "Sheet2"…), each as what's inside its element."""
    kinds = kinds or {}
    listed = "".join(
        f'<sheet name="Sheet{n}" sheetId="{n}" r:id="rId{n}"/>' for n in range(1, len(sheets) + 1)
    )
    files: dict[str, str | bytes] = {
        "_rels/.rels": related(("officeDocument", "xl/workbook.xml", "")),
        "xl/workbook.xml": f'<workbook xmlns="{MAIN}" xmlns:r="{RELS}"><sheets>{listed}</sheets>'
        f"<definedNames>{names}</definedNames></workbook>",
        "xl/_rels/workbook.xml.rels": related(
            *(
                (kinds.get(n, "worksheet"), f"sheets/{n}.xml", "")
                for n in range(1, len(sheets) + 1)
            ),
            ("styles", "styles.xml", ""),
            ("theme", "theme.xml", ""),
        ),
        "xl/styles.xml": f'<styleSheet xmlns="{MAIN}">{styles}</styleSheet>',
        "xl/theme.xml": THEME,
        **{
            f"xl/sheets/{n}.xml": f'<{kinds.get(n, "worksheet")} xmlns="{MAIN}" xmlns:r="{RELS}">'
            f"{inner}</{kinds.get(n, 'worksheet')}>"
            for n, inner in enumerate(sheets, 1)
        },
        **(parts or {}),
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as made:
        for name, data in files.items():
            made.writestr(name, data)
    return out.getvalue()


def rows(*lines: Sequence[Any], start: int = 1) -> str:
    """Rows of cells: words, numbers, "=formula" with its result, or ready XML."""
    out = []
    for r, line in enumerate(lines, start):
        cells = []
        for c, value in enumerate(line):
            at = f"{chr(65 + c)}{r}"
            if isinstance(value, str) and value.startswith("<"):
                cells.append(value)
            elif isinstance(value, str):
                cells.append(f'<c r="{at}" t="inlineStr"><is><t>{value}</t></is></c>')
            elif value is not None:
                cells.append(f'<c r="{at}"><v>{value}</v></c>')
        out.append(f'<row r="{r}">{"".join(cells)}</row>')
    return f"<sheetData>{''.join(out)}</sheetData>"


class View:
    """One sheet of a workbook as the reader gets it."""

    def __init__(self, data: bytes, sheet: int = 0) -> None:
        self.model = Workbook(data).model()
        self.sheet = self.model["sheets"][sheet]
        self.cells = {(cell[0], cell[1]): cell for cell in self.sheet["cells"]}

    def look(self, at: str) -> dict[str, Any]:
        found: dict[str, Any] = self.model["styles"][self.cells[position(at)][4]]
        return found

    def more(self, at: str) -> dict[str, Any]:
        cell = self.cells[position(at)]
        return cell[6] if len(cell) > 6 else {}

    def fills(self, *places: str) -> list[str | None]:
        return [self.look(at).get("fill") for at in places]


def test_shades_are_the_ones_excel_gives() -> None:
    # Accent 1 of Office's theme, as Excel's colour menu has it: lighter 80, 60 and 40 %, darker
    # 25 and 50 %.
    shades = [0.79998, 0.59999, 0.39997, -0.24997, -0.49998]
    assert [tinted("4472C4", one) for one in shades] == [
        "#D9E1F2", "#B4C6E7", "#8EA9DB", "#305496", "#203764",
    ]  # fmt: skip


STYLES = """
<numFmts count="1"><numFmt numFmtId="164" formatCode="&quot;$&quot;#,##0.00"/></numFmts>
<fonts><font><sz val="11"/><color theme="1"/><name val="Calibri"/></font>
<font><b/><i/><sz val="14"/><color rgb="FFC0392B"/><name val="Georgia"/></font></fonts>
<fills><fill/><fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor theme="4" tint="0.79998"/></patternFill></fill>
</fills>
<borders><border/><border><left style="thin"><color auto="1"/></left>
<bottom style="double"><color rgb="FF1F4E79"/></bottom></border></borders>
<cellXfs><xf/><xf numFmtId="164" fontId="1" fillId="2" borderId="1" applyFont="1">
<alignment horizontal="center" vertical="top" wrapText="1" textRotation="135"/></xf>
<xf numFmtId="14"/><xf numFmtId="9"/></cellXfs>
"""


def test_fonts_grounds_lines_and_places() -> None:
    data = rows(['<c r="A1" s="1"><v>1234.5</v></c>', '<c r="B1" s="2"><v>46380</v></c>'])
    view = View(book(data, styles=STYLES))
    look = view.look("A1")
    assert {key: look[key] for key in ("b", "i", "size", "color", "font", "fill")} == {
        "b": True, "i": True, "size": 14, "color": "#C0392B", "font": "Georgia", "fill": "#D9E1F2",
    }  # fmt: skip
    assert look["border"] == {"l": ["thin", "#000000"], "b": ["double", "#1F4E79"]}
    assert (look["align"], look["valign"], look["wrap"], look["turn"]) == (
        "center",
        "top",
        True,
        -45,
    )
    assert view.cells[0, 0][2:4] == ["$1,234.50", "1234.5"]
    assert view.cells[0, 1][2:4] == ["12/24/2026", "12/24/2026"]
    assert view.model["plain"] == {"font": "Calibri", "size": 11}


def test_a_percentage_is_typed_as_one() -> None:
    data = book(rows(['<c r="A1" s="3"><v>0.2</v></c>']), styles=STYLES)
    after = Workbook(data).apply([{"sheet": 0, "cell": "A1", "input": "15"}])
    assert View(after).cells[0, 0][2:4] == ["15%", "15%"]


TABLE = (
    f'<table xmlns="{MAIN}" id="1" name="Plan" displayName="Plan" ref="A1:B6" {{more}}>'
    '<tableColumns count="2"><tableColumn id="1" name="What"/><tableColumn id="2" name="Hours"/>'
    '</tableColumns><tableStyleInfo name="TableStyleMedium2" showRowStripes="1"/></table>'
)
LINES: list[list[Any]] = [
    ["What", "Hours"],
    ["Seeds", 2],
    ["Beds", 5],
    ["Fence", 3],
    ["Paths", 4],
    ["All", 14],
]


def test_a_tables_style() -> None:
    parts = {
        "xl/sheets/_rels/1.xml.rels": related(("table", "../tables/1.xml", "")),
        "xl/tables/1.xml": TABLE.format(more='totalsRowCount="1"'),
    }
    view = View(book(rows(*LINES), parts=parts))
    assert view.look("A1")["fill"] == "#4472C4"
    assert (view.look("A1")["color"], view.look("A1")["b"]) == ("#FFFFFF", True)
    # Every other row, from the first one under the heading.
    assert view.fills("A2", "A3", "A4", "A5") == ["#D9E1F2", None, "#D9E1F2", None]
    assert view.look("B6")["b"] and view.look("B6")["border"]["t"][0] == "double"
    # A row that's hidden doesn't count.
    hidden = rows(*LINES).replace('<row r="3">', '<row r="3" hidden="1">')
    assert View(book(hidden, parts=parts)).fills("A2", "A4", "A5") == ["#D9E1F2", None, "#D9E1F2"]


def test_a_pivot_tables_style() -> None:
    pivot = (
        f'<pivotTableDefinition xmlns="{MAIN}" name="P"><location ref="A1:B6" firstHeaderRow="1" '
        'firstDataRow="1" firstDataCol="1"/><rowItems><i/><i/><i/><i/><i t="grand"/></rowItems>'
        '<pivotTableStyleInfo name="PivotStyleLight16" '
        'showRowHeaders="1" showColHeaders="1"/></pivotTableDefinition>'
    )
    parts = {
        "xl/sheets/_rels/1.xml.rels": related(("pivotTable", "../pivotTables/1.xml", "")),
        "xl/pivotTables/1.xml": pivot,
    }
    view = View(book(rows(*LINES), parts=parts))
    assert view.fills("A1", "B3", "A6") == ["#D9E1F2", None, "#D9E1F2"]
    assert view.look("A1")["b"] and view.look("B6")["b"]


DXFS = (
    "<dxfs><dxf><font><color rgb='FF9C0006'/></font><fill><patternFill><bgColor rgb='FFFFC7CE'/>"
    "</patternFill></fill></dxf><dxf><font><b/></font></dxf></dxfs>"
)


def ruled(ref: str, *rules: str) -> str:
    return f'<conditionalFormatting sqref="{ref}">{"".join(rules)}</conditionalFormatting>'


def test_rules_colour_cells() -> None:
    sheet = rows([5, "late", 1], [15, "paid", 2], [25, "late", 2], [None, "paid", 4]) + "".join(
        [
            ruled("A1:A4", '<cfRule type="cellIs" operator="greaterThan" priority="1" dxfId="0">'
                  "<formula>10</formula></cfRule>"),
            # The formula is about the first cell; the others ask about their own row.
            ruled("B1:B4", '<cfRule type="expression" priority="2" dxfId="1">'
                  '<formula>AND($B1="late",$C1&gt;1)</formula></cfRule>'),
            ruled("C1:C4", '<cfRule type="duplicateValues" priority="3" dxfId="0"/>'),
        ]
    )  # fmt: skip
    view = View(book(sheet, styles=DXFS))
    assert view.fills("A1", "A2", "A3") == [None, "#FFC7CE", "#FFC7CE"]
    assert view.look("A2")["color"] == "#9C0006"
    assert [view.look(at).get("b") for at in ("B1", "B2", "B3")] == [None, None, True]
    assert view.fills("C1", "C2", "C3", "C4") == [None, "#FFC7CE", "#FFC7CE", None]


def test_the_first_rule_wins_and_may_stop_the_others() -> None:
    first = '<cfRule type="cellIs" operator="lessThan" priority="1" stopIfTrue="1">'
    icons = '<cfRule type="iconSet" priority="2"><iconSet iconSet="3Arrows">' + "".join(
        f'<cfvo type="percent" val="{n}"/>' for n in (0, 33, 67)
    )
    sheet = rows([1], [50], [100]) + ruled(
        "A1:A3", first + "<formula>10</formula></cfRule>", icons + "</iconSet></cfRule>"
    )
    view = View(book(sheet))
    assert [view.more(at).get("icon") for at in ("A1", "A2", "A3")] == [
        None, "3Arrows:1", "3Arrows:2",
    ]  # fmt: skip


def test_scales_and_bars() -> None:
    scale = (
        '<cfRule type="colorScale" priority="1"><colorScale><cfvo type="min"/><cfvo type="max"/>'
        '<color rgb="FFFFFFFF"/><color rgb="FF000000"/></colorScale></cfRule>'
    )
    bar = (
        '<cfRule type="dataBar" priority="2"><dataBar><cfvo type="num" val="0"/><cfvo type="max"/>'
        '<color rgb="FF638EC6"/></dataBar></cfRule>'
    )
    sheet = rows([0, 0], [5, 5], [10, 10]) + ruled("A1:A3", scale) + ruled("B1:B3", bar)
    view = View(book(sheet))
    assert [view.more(at)["fill"] for at in ("A1", "A2", "A3")] == ["#FFFFFF", "#808080", "#000000"]
    assert view.more("B3")["bar"]["color"] == "#638EC6"
    half, whole = (view.more(at)["bar"]["to"] for at in ("B2", "B3"))
    assert 40 < half < 55 and whole > 85


ANCHOR = (
    "<xdr:from><xdr:col>1</xdr:col><xdr:colOff>95250</xdr:colOff><xdr:row>2</xdr:row>"
    "<xdr:rowOff>0</xdr:rowOff></xdr:from>"
)
CHART = (
    f'<xdr:graphicFrame xmlns:xdr="{XDR}" xmlns:a="{A}" macro=""><xdr:nvGraphicFramePr>'
    '<xdr:cNvPr id="2" name="Chart"/><xdr:cNvGraphicFramePr/></xdr:nvGraphicFramePr><xdr:xfrm/>'
    f'<a:graphic><a:graphicData uri="{C}"><c:chart xmlns:c="{C}" xmlns:r="{RELS}" r:id="rId1"/>'
    "</a:graphicData></a:graphic></xdr:graphicFrame>"
)
PICTURE = (
    f'<xdr:pic xmlns:r="{RELS}"><xdr:nvPicPr><xdr:cNvPr id="3" name="Plan" descr="The beds"/>'
    '<xdr:cNvPicPr/></xdr:nvPicPr><xdr:blipFill><a:blip r:embed="rId2"/><a:stretch><a:fillRect/>'
    '</a:stretch></xdr:blipFill><xdr:spPr><a:prstGeom prst="rect"/></xdr:spPr></xdr:pic>'
)
BARS = (
    f'<c:chartSpace xmlns:c="{C}" xmlns:a="{A}"><c:chart><c:plotArea><c:barChart>'
    '<c:barDir val="col"/><c:ser><c:idx val="0"/><c:order val="0"/>'
    "<c:cat><c:strRef><c:f>Sheet1!$A$2:$A$5</c:f></c:strRef></c:cat>"
    "<c:val><c:numRef><c:f>Sheet1!$B$2:$B$5</c:f><c:numCache><c:ptCount val='1'/><c:pt idx='0'>"
    "<c:v>99</c:v></c:pt></c:numCache></c:numRef></c:val></c:ser></c:barChart><c:catAx/>"
    "<c:valAx/></c:plotArea><c:plotVisOnly val='1'/></c:chart></c:chartSpace>"
)


def drawing(*anchors: str) -> dict[str, str | bytes]:
    return {
        "xl/sheets/_rels/1.xml.rels": related(("drawing", "../drawings/1.xml", "")),
        "xl/drawings/1.xml": f'<xdr:wsDr xmlns:xdr="{XDR}" xmlns:a="{A}">'
        f"{''.join(anchors)}</xdr:wsDr>",
        "xl/drawings/_rels/1.xml.rels": related(
            ("chart", "../charts/1.xml", ""), ("image", "../media/beds.png", "")
        ),
        "xl/charts/1.xml": BARS,
        "xl/media/beds.png": png(),
    }


ONE = f'<xdr:oneCellAnchor>{ANCHOR}<xdr:ext cx="2857500" cy="1905000"/>{{}}<xdr:clientData/></xdr:oneCellAnchor>'  # noqa: E501


def test_charts_show_what_the_cells_say_now() -> None:
    sheet = rows(*LINES).replace('<row r="4">', '<row r="4" hidden="1">') + '<drawing r:id="rId1"/>'
    view = View(book(sheet, parts=drawing(ONE.format(CHART), ONE.format(PICTURE))))
    chart, picture = view.sheet["drawings"]
    # It hangs ten pixels into the second column, at the third row, in points.
    assert (chart["at"], chart["w"], chart["h"]) == ([2, 0, 1, 10], 225, 150)
    shape = chart["shapes"][0]
    series = shape["chart"]["plots"][0]["series"][0] if "plots" in shape["chart"] else None
    said = str(shape["chart"])
    assert "Seeds" in said and "Paths" in said and "99" not in said  # What was kept is older.
    assert "Fence" not in said, series  # Its row is hidden.
    assert picture["shapes"][0]["image"] == "xl/media/beds.png"


def test_a_sheet_that_is_one_chart() -> None:
    whole = (
        '<xdr:absoluteAnchor><xdr:pos x="0" y="0"/><xdr:ext cx="8582025" cy="5838825"/>'
        f"{CHART}<xdr:clientData/></xdr:absoluteAnchor>"
    )
    parts = {name.replace("sheets/_rels/1", "sheets/_rels/2"): data
             for name, data in drawing(whole).items()}  # fmt: skip
    data = book(rows(*LINES), '<drawing r:id="rId1"/>', rows(["last"]),
                kinds={2: "chartsheet"}, parts=parts)  # fmt: skip
    model = Workbook(data).model()
    assert [one["name"] for one in model["sheets"]] == ["Sheet1", "Sheet2", "Sheet3"]
    chart = model["sheets"][1]
    assert chart["chart"] and not chart["cells"] and round(chart["drawings"][0]["w"]) == 676
    # Cells are typed into the sheets that have them, whatever stands between those.
    assert model["sheets"][2]["index"] == 1
    after = Workbook(data).apply([{"sheet": 1, "cell": "A1", "input": "first"}])
    assert View(after, 2).cells[0, 0][2] == "first"
    assert [one.name for one in told_sheets(model)] == ["Sheet1", "Sheet3"]


def test_a_workbook_of_charts_alone() -> None:
    whole = (
        '<xdr:absoluteAnchor><xdr:pos x="0" y="0"/><xdr:ext cx="8582025" cy="5838825"/>'
        f"{CHART}<xdr:clientData/></xdr:absoluteAnchor>"
    )
    data = book('<drawing r:id="rId1"/>', kinds={1: "chartsheet"}, parts=drawing(whole))
    model = Workbook(data).model()
    (only,) = model["sheets"]
    assert only["chart"] and only["index"] == model["active"] == CHARTS
    # Nobody named what its bars stand for: Office calls them so.
    assert only["drawings"][0]["shapes"][0]["chart"]["plots"][0]["series"][0]["name"] == "Series1"
    assert told_sheets(model) == []


def test_notes_and_links() -> None:
    comments = (
        f'<comments xmlns="{MAIN}"><authors><author>Blake</author></authors><commentList>'
        '<comment ref="B2" authorId="0"><text><r><t>Ask Avery first.</t></r></text></comment>'
        "</commentList></comments>"
    )
    links = "".join(
        f'<hyperlink ref="{ref}" {where}/>'
        for ref, where in [("A2", 'r:id="rId2"'), ("A3", 'r:id="rId3"'), ("A4", 'r:id="rId4"'),
                           ("A5:B5", "location=\"'Sheet2'!C3\"")]
    )  # fmt: skip
    parts = {
        "xl/sheets/_rels/1.xml.rels": related(
            ("comments", "../comments1.xml", ""),
            ("hyperlink", "https://larch.example/plots", "External"),
            ("hyperlink", "javascript:alert(1)", "External"),
            ("hyperlink", "#Sheet2!A1", "External"),
        ),
        "xl/comments1.xml": comments,
    }
    data = book(rows(*LINES) + f"<hyperlinks>{links}</hyperlinks>", rows([1]), parts=parts)
    sheet = View(data).sheet
    assert sheet["notes"] == [[1, 1, [["Ask Avery first.", "Blake"]]]]
    assert sheet["links"] == [
        [1, 0, 1, 0, "https://larch.example/plots"],
        [3, 0, 3, 0, "#Sheet2!A1"],
        [4, 0, 4, 1, "#'Sheet2'!C3"],
    ]


def test_lists_to_choose_from() -> None:
    def one(ref: str, says: str, more: str = "") -> str:
        return (
            f'<dataValidation type="list" sqref="{ref}" {more}><formula1>{says}</formula1>'
            "</dataValidation>"
        )

    newer = (
        '<extLst><ext xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main" '
        'xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main"><x14:dataValidations>'
        '<x14:dataValidation type="list"><x14:formula1><xm:f>Sheet2!$A$1:$A$4</xm:f></x14:formula1>'
        "<xm:sqref>F1 F3</xm:sqref></x14:dataValidation></x14:dataValidations></ext></extLst>"
    )
    listed = "".join(
        [
            one("B2:B9", '"Open, Done,Done"'),
            one("C2", "$A$2:$A$3"),
            one("D2", "People"),
            one("E2", '"No,arrow"', 'showDropDown="1"'),
            '<dataValidation type="whole" sqref="E3"><formula1>1</formula1></dataValidation>',
            one("E4", "MYSTERY(A1)"),
        ]
    )
    sheet = rows(*LINES) + f"<dataValidations>{listed}</dataValidations>{newer}"
    names = "<definedName name='People'>Sheet2!$A$1:$A$4</definedName>"
    people = rows(["Avery"], ["Blake"], [None], ["Casey"])
    found = View(book(sheet, people, names=names)).sheet["choices"]
    assert found == [
        [[(1, 1, 8, 1)], ["Open", "Done"]],
        [[(1, 2, 1, 2)], ["Seeds", "Beds"]],
        [[(1, 3, 1, 3)], ["Avery", "Blake", "Casey"]],
        [[(0, 5, 0, 5), (2, 5, 2, 5)], ["Avery", "Blake", "Casey"]],
    ]


def test_formulas_nobody_has_worked_out_yet() -> None:
    """A script writes them without their results. One Aether doesn't know shows itself."""
    sheet = rows(
        [2, 3, '<c r="C1"><f>A1*B1</f></c>', '<c r="D1"><f>C1+1</f><v></v></c>'],
        ['<c r="A2"><f>MYSTERY(A1)</f></c>', '<c r="B2" t="str"><f>IF(A1=2,"","x")</f><v></v></c>'],
    )
    data = book(sheet)
    view = View(data)
    assert [view.cells[0, c][2] for c in (2, 3)] == ["6", "7"]
    assert view.more("A2")["open"] and "open" not in view.more("C1")
    assert view.cells[1, 1][2] == "" and "open" not in view.more("B2")  # Nothing is its result.
    assert Workbook(data).apply([]) == Workbook(data).apply([])  # Only looked at, nothing changed.


def test_zeros_a_sheet_leaves_out() -> None:
    sheet = '<sheetViews><sheetView showZeros="0" showGridLines="0"/></sheetViews>' + rows(
        [0, 5, '<c r="C1" t="b"><v>0</v></c>', '<c r="D1"><f>A1</f><v>0</v></c>']
    )
    view = View(book(sheet))
    assert [view.cells[0, c][2:4] for c in range(4)] == [
        ["", "0"], ["5", "5"], ["FALSE", "FALSE"], ["", "=A1"],
    ]  # fmt: skip
    assert view.sheet["grid"] is False


def test_very_large_sheets_say_how_much_there_is(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sheet_model, "MAX_ROWS", 3)
    monkeypatch.setattr(sheet_model, "MAX_COLS", 2)
    sheet = View(book(rows(*([n, n, n] for n in range(9))))).sheet
    assert (sheet["rows"], sheet["truncated"], sheet["more"]) == (3, True, {"rows": 9, "cols": 3})
    # Rows that only look like something aren't more of it.
    empty = "".join(f'<row r="{r}"><c r="A{r}" s="1"/></row>' for r in range(3, 9))
    bare = rows([1], [2]).replace("</sheetData>", f"{empty}</sheetData>")
    sheet = View(book(bare, styles=STYLES)).sheet
    assert not sheet["truncated"] and "more" not in sheet
    monkeypatch.setattr("app.files.sheet.MAX_ROWS", 3)
    listed = Delimited(b"a,b\n1,2\n3,4\n5,6\n7,8\n", ".csv").model()["sheets"][0]
    assert (listed["rows"], listed["more"]) == (3, {"rows": 5})


def test_what_a_model_reads_has_the_words_alone(tmp_path: Path) -> None:
    path = tmp_path / "plan.xlsx"
    path.write_bytes((Path(__file__).parent / "fixtures/files/plan.xlsx").read_bytes())
    lines = workbook(path).text.splitlines()
    assert lines[:3] == [
        "## Sheet: Plan",
        "Week\tTask\tWho\tStart\tHours\tCost\tStatus",
        "1\tSort the seeds\tAvery\tJan 4, 2027\t1\t$18.50\tOpen",
    ]
    assert "(Note on B3: Blake: Ask Avery which trays are clean.)" in lines
    # In the Library a note stands beside the sheet's table, not in it.
    kept = tables(workbook(path).text)
    assert "\n\n(Note on B3: Blake: Ask Avery which trays are clean.)" in kept


async def test_pictures_come_from_the_workbook(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    client = chat_app[1]
    sheet = rows(*LINES) + '<drawing r:id="rId1"/>'
    data = book(sheet, parts=drawing(ONE.format(PICTURE)))
    kept = (await client.post("/api/docs/upload", files={"file": ("Beds.xlsx", data)})).json()
    model = (await client.get("/api/files/model", params={"ref": kept["ref"]})).json()
    part = model["sheets"][0]["drawings"][0]["shapes"][0]["image"]
    found = await client.get("/api/files/picture", params={"ref": kept["ref"], "name": part})
    assert found.status_code == 200 and found.headers["content-type"] == "image/png"
    other = {"ref": kept["ref"], "name": "xl/workbook.xml"}
    assert (await client.get("/api/files/picture", params=other)).status_code == 404


async def test_large_answers_are_packed_on_their_way(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
) -> None:
    client = chat_app[1]
    data = book(rows(*([n, "some words", n * 7] for n in range(500))))
    kept = (await client.post("/api/docs/upload", files={"file": ("Long.xlsx", data)})).json()
    params = {"ref": kept["ref"]}
    async with client.stream("GET", "/api/files/model", params=params) as answer:
        raw = b"".join([chunk async for chunk in answer.aiter_raw()])
    whole = await client.get("/api/files/model", params=params, headers={"Accept-Encoding": "br"})
    assert answer.headers["content-encoding"] == "gzip" and len(raw) * 3 < len(whole.content)
    assert "content-encoding" not in whole.headers and whole.json()["kind"] == "sheet"
    # A workbook is packed as it is.
    file = await client.get("/api/files/download", params=params)
    assert "content-encoding" not in file.headers and file.content == data
