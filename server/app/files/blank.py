"""New blank files for Aether's Files: a Word document, an Excel workbook and a PowerPoint
deck, written by hand (zip and XML, no packages) so they open in Word, Excel, PowerPoint,
Pages, Numbers, Keynote, Google Docs, Sheets and Slides, and LibreOffice.

The Word document is Aether's own (the notes template's look, one empty paragraph). The
workbook has one empty sheet. The deck (blank_deck.py) has one title slide with empty title and
subtitle placeholders, and the layouts that PowerPoint starts with.
"""

# ruff: noqa: E501 - XML parts read better whole.
from __future__ import annotations

from ..office import docx
from .blank_deck import deck as deck
from .blank_parts import (
    DOC,
    PACKAGE_RELS,
    PROPERTY_TYPES,
    XML_TYPES,
    R,
    properties,
    rels,
    types,
    zipped,
)


def word(title: str = "") -> bytes:
    return docx.build("", "")


def sheet(title: str = "") -> bytes:
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ml = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    workbook = (
        f'<workbook xmlns="{main}" xmlns:r="{R}"><bookViews><workbookView/></bookViews>'
        '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets>'
        '<calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>'
    )
    worksheet = (
        f'<worksheet xmlns="{main}" xmlns:r="{R}"><dimension ref="A1"/>'
        '<sheetViews><sheetView tabSelected="1" workbookViewId="0"/></sheetViews>'
        '<sheetFormatPr defaultRowHeight="15"/><sheetData/>'
        '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>'
        "</worksheet>"
    )
    styles = (
        f'<styleSheet xmlns="{main}">'
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/><family val="2"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/><family val="2"/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        "</styleSheet>"
    )
    return zipped(
        {
            "[Content_Types].xml": types(
                XML_TYPES,
                {
                    "/xl/workbook.xml": f"{ml}.sheet.main+xml",
                    "/xl/worksheets/sheet1.xml": f"{ml}.worksheet+xml",
                    "/xl/styles.xml": f"{ml}.styles+xml",
                    **PROPERTY_TYPES,
                },
            ),
            "_rels/.rels": rels(
                ("rId1", f"{DOC}/relationships/officeDocument", "xl/workbook.xml"),
                *PACKAGE_RELS,
            ),
            "xl/workbook.xml": workbook,
            "xl/_rels/workbook.xml.rels": rels(
                ("rId1", f"{R}/worksheet", "worksheets/sheet1.xml"),
                ("rId2", f"{R}/styles", "styles.xml"),
            ),
            "xl/worksheets/sheet1.xml": worksheet,
            "xl/styles.xml": styles,
            **properties(title, "Microsoft Excel"),
        }
    )


BUILDERS = {"word": (word, ".docx"), "sheet": (sheet, ".xlsx"), "slides": (deck, ".pptx")}
