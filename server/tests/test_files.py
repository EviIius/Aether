"""Aether's file reader: Word, Excel, CSV, PowerPoint, PDF, text and pictures opened, edited
and downloaded, with the original never changed. Files are made here (Aether's own Word
and Excel writers, a small hand-made deck, pypdf, Pillow); nothing private."""

# ruff: noqa: E501 - the hand-made deck's XML reads best a part to a line.
from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from PIL import Image
from pypdf import PdfReader, PdfWriter

from app.documents.extract import extract
from app.files.sheet import Workbook, formatted, parse_input
from app.files.slides import Deck
from app.files.word import Word
from app.office import docx, xlsx
from tests.test_chat import chat_app  # noqa: F401 - the app, as a fixture.

NOTES = """# Garden plot plan

Intro with **bold words**, *italics* and a [link](https://example.org/plots).

## Steps

- First bullet
- Second bullet
  - Nested one

1. One
2. Two

| Plot | Size | Cost |
| --- | --- | --- |
| A1 | 10 | $25.00 |
| B2 | 20 | $40.50 |
"""
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
RELS = "http://schemas.openxmlformats.org/package/2006/relationships"


def deck() -> bytes:
    """A two-slide deck: a title from the layout's placeholder, a body with two points."""

    def rels(*items: tuple[str, str, str]) -> str:
        body = "".join(
            f'<Relationship Id="{i}" Type="{R}/{t}" Target="{target}"/>' for i, t, target in items
        )
        return f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{RELS}">{body}</Relationships>'

    def sp(ph: str, xfrm: str, paragraphs: str) -> str:
        return (
            f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="s"/><p:cNvSpPr/><p:nvPr>{ph}</p:nvPr></p:nvSpPr>'
            f"<p:spPr>{xfrm}</p:spPr><p:txBody><a:bodyPr/><a:lstStyle/>{paragraphs}</p:txBody></p:sp>"
        )

    ns = f'xmlns:p="{P}" xmlns:a="{A}" xmlns:r="{R}"'
    title_box = '<a:xfrm><a:off x="838200" y="365125"/><a:ext cx="10515600" cy="1325563"/></a:xfrm>'
    body_box = '<a:xfrm><a:off x="838200" y="1825625"/><a:ext cx="10515600" cy="4351338"/></a:xfrm>'
    layout = (
        f'<p:sldLayout {ns}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
        + sp('<p:ph type="title"/>', title_box, "<a:p/>")
        + "</p:spTree></p:cSld></p:sldLayout>"
    )
    master = (
        f'<p:sldMaster {ns}><p:cSld><p:bg><p:bgPr><a:solidFill><a:schemeClr val="bg1"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
        '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId2"/></p:sldLayoutIdLst></p:sldMaster>'
    )
    theme = (
        f'<a:theme xmlns:a="{A}" name="T"><a:themeElements><a:clrScheme name="C">'
        '<a:dk1><a:srgbClr val="1F2937"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>'
        '<a:accent1><a:srgbClr val="2F5BEA"/></a:accent1></a:clrScheme></a:themeElements></a:theme>'
    )
    slide1 = (
        f'<p:sld {ns}><p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
        + sp(
            '<p:ph type="title"/>',
            "",
            '<a:p><a:r><a:rPr lang="en-US" b="1"/><a:t>Garden co-op</a:t></a:r></a:p>',
        )
        + sp(
            "",
            body_box,
            '<a:p><a:r><a:rPr lang="en-US" sz="2400"><a:solidFill><a:schemeClr val="accent1"/></a:solidFill></a:rPr><a:t>Plots open in May</a:t></a:r></a:p>'
            '<a:p><a:r><a:rPr lang="en-US" sz="2400"/><a:t>Water rota</a:t></a:r><a:endParaRPr lang="en-US" sz="2400"/></a:p>'
            '<a:p><a:fld id="{1}" type="slidenum"><a:rPr lang="en-US"/><a:t>1</a:t></a:fld></a:p>',
        )
        + "</p:spTree></p:cSld></p:sld>"
    )
    slide2 = slide1.replace("Garden co-op", "Budget").replace("Plots open in May", "Seeds")
    presentation = (
        f'<p:presentation {ns}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        '<p:sldIdLst><p:sldId id="256" r:id="rId2"/><p:sldId id="257" r:id="rId4"/></p:sldIdLst>'
        '<p:sldSz cx="12192000" cy="6858000"/></p:presentation>'
    )
    types = (
        '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
        "</Types>"
    )
    parts = {
        "[Content_Types].xml": types,
        "_rels/.rels": rels(("rId1", "officeDocument", "ppt/presentation.xml")),
        "ppt/presentation.xml": presentation,
        "ppt/_rels/presentation.xml.rels": rels(
            ("rId1", "slideMaster", "slideMasters/slideMaster1.xml"),
            ("rId2", "slide", "slides/slide1.xml"),
            ("rId4", "slide", "slides/slide2.xml"),
        ),
        "ppt/slides/slide1.xml": slide1,
        "ppt/slides/slide2.xml": slide2,
        "ppt/slides/_rels/slide1.xml.rels": rels(
            ("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml")
        ),
        "ppt/slides/_rels/slide2.xml.rels": rels(
            ("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml")
        ),
        "ppt/slideLayouts/slideLayout1.xml": layout,
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": rels(
            ("rId1", "slideMaster", "../slideMasters/slideMaster1.xml")
        ),
        "ppt/slideMasters/slideMaster1.xml": master,
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": rels(
            ("rId1", "theme", "../theme/theme1.xml"),
            ("rId2", "slideLayout", "../slideLayouts/slideLayout1.xml"),
        ),
        "ppt/theme/theme1.xml": theme,
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, text in parts.items():
            archive.writestr(name, text)
    return out.getvalue()


def text_pdf() -> bytes:
    return (Path(__file__).parent / "fixtures/documents/two-pages.pdf").read_bytes()


def png(colour: str = "#2f5bea") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (8, 4), colour).save(out, "PNG")
    return out.getvalue()


async def attach(client: httpx.AsyncClient, name: str, data: bytes) -> str:
    response = await client.post("/api/attachments", files={"file": (name, data)})
    assert response.status_code in (200, 201), response.text
    return f"attachment:{response.json()['id']}"


Client = tuple[FastAPI, httpx.AsyncClient, FastAPI]


def paragraphs(model: dict[str, Any]) -> list[dict[str, Any]]:
    return [block for block in model["blocks"] if block["type"] == "p"]


def test_word_reads_as_a_page_and_edits_by_paragraph() -> None:
    document = Word(docx.build(NOTES, "Garden plot plan"))
    model = document.model()
    assert model["page"]["width"] == 612.0
    blocks = paragraphs(model)
    assert [b["heading"] for b in blocks[:3]] == [1, 0, 1]
    assert [b["marker"] for b in blocks[3:8]] == ["•", "•", "◦", "1.", "2."]
    intro = blocks[1]
    assert [r["text"] for r in intro["runs"]][:2] == ["Intro with ", "bold words"]
    assert intro["runs"][1]["b"] is True
    link = next(r for r in intro["runs"] if r.get("link"))
    assert link["link"] == "https://example.org/plots" and link["rid"]
    table = next(b for b in model["blocks"] if b["type"] == "table")
    assert table["rows"][1]["cells"][2]["blocks"][0]["runs"][0]["text"] == "$25.00"

    edited = document.apply(
        [
            {
                "op": "set",
                "id": intro["id"],
                "runs": [
                    {"text": "Changed, "},
                    {"text": "still bold", "b": True},
                    {"text": " and the "},
                    {"text": "link", "rid": link["rid"]},
                ],
            },
            {"op": "insert", "after": blocks[3]["id"], "id": "n1", "runs": [{"text": "Inserted"}]},
            {"op": "set", "id": "n1", "runs": [{"text": "Inserted, then changed"}]},
            {"op": "delete", "id": blocks[4]["id"]},
        ]
    )
    again = paragraphs(Word(edited).model())
    assert [r["text"] for r in again[1]["runs"]] == ["Changed, ", "still bold", " and the ", "link"]
    assert again[1]["runs"][3]["link"] == "https://example.org/plots"
    assert [(b["marker"], b["runs"][0]["text"]) for b in again[3:6]] == [
        ("•", "First bullet"),
        ("•", "Inserted, then changed"),
        ("◦", "Nested one"),
    ]
    # Every namespace the original declared is still declared on the root.
    original = zipfile.ZipFile(io.BytesIO(docx.build(NOTES))).read("word/document.xml")
    rewritten = zipfile.ZipFile(io.BytesIO(edited)).read("word/document.xml")
    root = re.compile(rb"<w:document[^>]*>")
    assert root.search(rewritten).group(0) == root.search(original).group(0)  # type: ignore[union-attr]


def test_a_picture_among_words_stays_as_it_is() -> None:
    flow = "# Plan\n\n```flow\nsteps: Plan\n- Dig\n- Plant\n```\n\nAfter the figure.\n"
    document = Word(docx.build(flow, "Plan"))
    model = document.model()
    held = [(b, one) for b in paragraphs(model) for run in b["runs"] for one in run.get("held", ())]
    holder, picture = next((b, one) for b, one in held if one.get("image"))
    assert picture["image"].startswith("word/media/") and picture["width"] > 100
    assert document.image(picture["image"]).startswith(b"\x89PNG")
    with pytest.raises(Exception):  # noqa: B017 - an AppError, 404.
        document.image("word/document.xml")
    # Words can be typed beside it, and its file stays the same.
    runs = [{"text": "Beds: "}, {"text": "", "kept": holder["runs"][0]["kept"]}]
    after = Word(document.apply([{"op": "set", "id": holder["id"], "runs": runs}]))
    beside = next(b for b in paragraphs(after.model()) if b["id"] == holder["id"])
    assert beside["runs"][0]["text"] == "Beds: "
    assert beside["runs"][1]["held"][0]["image"] == picture["image"]


def test_workbook_cells_formats_and_edits() -> None:
    book = Workbook(xlsx.build(NOTES, "Garden"))
    sheet = book.model()["sheets"][0]
    cells = {(r, c): (shown, typed, kind) for r, c, shown, typed, _, kind in sheet["cells"]}
    assert cells[(0, 0)] == ("Plot", "Plot", "s")
    assert cells[(1, 2)] == ("$25.00", "25", "n")
    edited = book.apply(
        [
            {"sheet": 0, "cell": "C3", "input": "30"},
            {"sheet": 0, "cell": "D2", "input": "=B2*C2"},
            {"sheet": 0, "cell": "A5", "input": "New plot"},
            {"sheet": 0, "cell": "B2", "input": ""},
        ]
    )
    again = {
        (r, c): (shown, typed, kind)
        for r, c, shown, typed, _, kind in Workbook(edited).model()["sheets"][0]["cells"]
    }
    assert again[(2, 2)] == ("$30.00", "30", "n")
    # Worked out, and shown as the price it is.
    assert again[(1, 3)] == ("$0.00", "=B2*C2", "f")
    assert again[(4, 0)] == ("New plot", "New plot", "s")
    assert (1, 1) not in again or again[(1, 1)][0] == ""
    workbook_xml = zipfile.ZipFile(io.BytesIO(edited)).read("xl/workbook.xml").decode()
    assert 'fullCalcOnLoad="1"' in workbook_xml
    sheet_xml = zipfile.ZipFile(io.BytesIO(edited)).read("xl/worksheets/sheet1.xml").decode()
    assert sheet_xml.split(">", 1)[1].lstrip().startswith("<worksheet xmlns=")
    assert "aethermain" not in sheet_xml


@pytest.mark.parametrize(
    ("value", "code", "shown"),
    [
        (1234.5, "#,##0.00", "1,234.50"),
        (0.256, "0.0%", "25.6%"),
        (45291, "m/d/yyyy", "12/31/2023"),
        (-12, "#,##0;(#,##0)", "(12)"),
        (3.5, '"$"#,##0.00', "$3.50"),
        (0.5, "h:mm AM/PM", "12:00 PM"),
        (1 / 3, "General", "0.333333333"),
    ],
)
def test_numbers_show_as_excel_shows_them(value: float, code: str, shown: str) -> None:
    assert formatted(value, code, False) == shown


def test_what_is_typed_is_taken_as_excel_takes_it() -> None:
    assert parse_input("12%") == ("number", "0.12")
    assert parse_input("$1,200.50") == ("number", "1200.5")
    assert parse_input("=SUM(A1:A3)") == ("formula", "SUM(A1:A3)")
    assert parse_input("true") == ("bool", "1")
    assert parse_input("Plot 7") == ("text", "Plot 7")
    assert parse_input("  ") == ("empty", "")


def test_slides_place_text_from_the_layout_and_edit_it() -> None:
    model = Deck(deck()).model()
    assert model["size"] == {"width": 960.0, "height": 540.0}
    first = model["slides"][0]
    assert first["background"] == "#FFFFFF"
    title, body = first["shapes"]
    assert (title["x"], title["y"], title["placeholder"]) == (66.0, 28.8, "title")
    assert title["paragraphs"][0]["runs"] == [{"text": "Garden co-op", "b": True}]
    assert body["paragraphs"][0]["runs"][0]["color"] == "#2F5BEA"
    assert body["paragraphs"][2]["locked"] is True  # The slide number.
    edited = Deck(deck()).apply(
        [
            {
                "op": "set",
                "id": "s0p1",
                "runs": [{"text": "Plots open in "}, {"text": "June", "b": True}],
            },
            {"op": "insert", "after": "s0p2", "id": "n1", "runs": [{"text": "Tool shed"}]},
            {"op": "delete", "id": "s1p2"},
        ]
    )
    again = Deck(edited).model()
    texts = [[r["text"] for r in p["runs"]] for p in again["slides"][0]["shapes"][1]["paragraphs"]]
    assert texts == [["Plots open in ", "June"], ["Water rota"], ["Tool shed"], ["1"]]
    assert again["slides"][0]["shapes"][1]["paragraphs"][0]["runs"][0]["size"] == 24
    assert [len(s["paragraphs"]) for s in again["slides"][1]["shapes"]] == [1, 2]
    with pytest.raises(Exception, match="can't be edited"):
        Deck(deck()).apply([{"op": "set", "id": "s0p3", "runs": [{"text": "9"}]}])


def test_the_model_reads_workbooks_and_decks(tmp_path: Path) -> None:
    book = tmp_path / "plots.xlsx"
    book.write_bytes(xlsx.build(NOTES, "Garden"))
    text = extract(book, ".xlsx").text
    assert "## Sheet: " in text and "A1\t10\t$25.00" in text
    slides = tmp_path / "co-op.pptx"
    slides.write_bytes(deck())
    text = extract(slides, ".pptx").text
    assert text.startswith("--- Slide 1 ---\nGarden co-op\nPlots open in May")


async def test_open_edit_download_and_go_back(chat_app: Client) -> None:  # noqa: F811
    app, client, _ = chat_app
    ref = await attach(client, "Garden plan.docx", docx.build(NOTES, "Garden plot plan"))
    info = (await client.get("/api/files/info", params={"ref": ref})).json()
    assert info | {"version": "", "bytes": 0} == {
        "ref": ref,
        "name": "Garden plan.docx",
        "kind": "word",
        "mime": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "bytes": 0,
        "version": "",
        "edited": False,
        "updated_at": None,
        "editable": True,
        "download": "Garden plan.docx",
        "owned": False,
    }
    model = (await client.get("/api/files/model", params={"ref": ref})).json()
    intro = paragraphs(model)[1]
    saved = await client.post(
        "/api/files/edit",
        json={
            "ref": ref,
            "version": model["version"],
            "ops": [{"op": "set", "id": intro["id"], "runs": [{"text": "Edited in Aether"}]}],
        },
    )
    assert saved.status_code == 200, saved.text
    assert (
        saved.json()["edited"] is True and saved.json()["download"] == "Garden plan (edited).docx"
    )
    # The same version again: the file changed underneath, nothing is written.
    stale = await client.post(
        "/api/files/edit", json={"ref": ref, "version": model["version"], "ops": []}
    )
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "file_changed"
    download = await client.get("/api/files/download", params={"ref": ref})
    assert "Garden%20plan%20%28edited%29.docx" in download.headers["content-disposition"]
    assert "Edited in Aether" in json.dumps(paragraphs(Word(download.content).model())[1])
    # The original is untouched; going back drops the edited copy.
    kept = list((app.state.config.data_dir / "files").rglob("*.docx"))
    assert len(kept) == 1
    back = (await client.delete("/api/files/edits", params={"ref": ref})).json()
    assert back["edited"] is False and back["download"] == "Garden plan.docx"
    assert not any((app.state.config.data_dir / "files").rglob("*.docx"))
    original = (await client.get("/api/files/download", params={"ref": ref})).content
    assert paragraphs(Word(original).model())[1]["runs"][0]["text"] == "Intro with "


async def test_workbooks_decks_text_pdfs_and_pictures(chat_app: Client) -> None:  # noqa: F811
    _, client, _ = chat_app

    async def edit(ref: str, **body: Any) -> dict[str, Any]:
        model = (await client.get("/api/files/model", params={"ref": ref})).json()
        response = await client.post(
            "/api/files/edit", json={"ref": ref, "version": model["version"], **body}
        )
        assert response.status_code == 200, response.text
        fresh: dict[str, Any] = (await client.get("/api/files/model", params={"ref": ref})).json()
        return fresh

    book = await attach(client, "Plots.xlsx", xlsx.build(NOTES, "Garden"))
    model = await edit(book, edits=[{"sheet": 0, "cell": "B3", "input": "25"}])
    assert [25] == [int(t) for r, c, _, t, _, _ in model["sheets"][0]["cells"] if (r, c) == (2, 1)]

    table = await attach(client, "rota.csv", b"name,day\nAvery,Mon\nBlake,Tue\n")
    model = await edit(table, edits=[{"sheet": 0, "cell": "B3", "input": "Wed, early"}])
    assert (await client.get("/api/files/download", params={"ref": table})).content == (
        b'name,day\nAvery,Mon\nBlake,"Wed, early"\n'
    )

    slides = await attach(client, "Co-op.pptx", deck())
    model = await edit(slides, ops=[{"op": "set", "id": "s1p0", "runs": [{"text": "Costs"}]}])
    assert model["slides"][1]["shapes"][0]["paragraphs"][0]["runs"][0]["text"] == "Costs"

    notes = await attach(client, "notes.md", b"# Notes\n\nPlot 7 needs water.\n")
    model = await edit(notes, text="# Notes\n\nPlot 7 is watered.\n")
    assert model["text"] == "# Notes\n\nPlot 7 is watered.\n"

    form = await attach(client, "flyer.pdf", text_pdf())
    info = (await client.get("/api/files/info", params={"ref": form})).json()
    content = await client.get("/api/files/content", params={"ref": form})
    assert content.headers["content-type"] == "application/pdf"
    assert content.headers["content-security-policy"].startswith("sandbox")
    marked = PdfWriter(clone_from=PdfReader(io.BytesIO(content.content)))
    marked.add_blank_page(width=612, height=792)
    out = io.BytesIO()
    marked.write(out)
    saved = await client.put(
        "/api/files/content",
        params={"ref": form, "version": info["version"]},
        content=out.getvalue(),
    )
    assert saved.status_code == 200 and saved.json()["edited"] is True
    not_pdf = await client.put(
        "/api/files/content",
        params={"ref": form, "version": saved.json()["version"]},
        content=b"<html>not a pdf</html>",
    )
    assert not_pdf.status_code == 422

    photo = await attach(client, "plot.png", png())
    info = (await client.get("/api/files/info", params={"ref": photo})).json()
    assert info["kind"] == "image"
    turned = io.BytesIO()
    Image.open(io.BytesIO(png())).rotate(90, expand=True).save(turned, "PNG")
    saved = await client.put(
        "/api/files/content",
        params={"ref": photo, "version": info["version"]},
        content=turned.getvalue(),
    )
    assert saved.status_code == 200
    jpeg = io.BytesIO()
    Image.new("RGB", (4, 4)).save(jpeg, "JPEG")
    wrong = await client.put(
        "/api/files/content",
        params={"ref": photo, "version": saved.json()["version"]},
        content=jpeg.getvalue(),
    )
    assert wrong.status_code == 422 and "PNG" in wrong.json()["error"]["message"]


async def test_only_files_aether_knows(chat_app: Client) -> None:  # noqa: F811
    _, client, _ = chat_app
    for ref, status in (
        ("../../etc/passwd", 422),
        ("attachment:nope", 404),
        ("library:nope", 404),
        ("answer:nope:docx", 404),
        ("answer:nope:exe", 422),
    ):
        response = await client.get("/api/files/info", params={"ref": ref})
        assert response.status_code == status, (ref, response.text)
    word = await attach(client, "plan.docx", docx.build(NOTES))
    outside = await client.get(
        "/api/files/picture", params={"ref": word, "name": "word/document.xml"}
    )
    assert outside.status_code == 404


RED = '<w:rPr><w:color w:val="C00000"/><w:sz w:val="28"/></w:rPr>'


def styled() -> bytes:
    """A Word document whose second paragraph has a red word, with a comment's marks around
    it, and a table with a header."""
    data = docx.build(NOTES, "Garden plot plan")
    xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode()
    plain = (
        '<w:p><w:r><w:t>Pay </w:t></w:r><w:commentRangeStart w:id="4"/><w:r>'
        + RED
        + '<w:t>$400</w:t></w:r><w:commentRangeEnd w:id="4"/><w:r><w:t xml:space="preserve">'
        " by Friday, not later</w:t></w:r></w:p>"
    )
    xml = xml.replace("</w:p>", "</w:p>" + plain, 1)
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w") as target:
        for item in source.infolist():
            same = item.filename != "word/document.xml"
            target.writestr(item, source.read(item) if same else xml)
    return out.getvalue()


def test_every_word_keeps_its_look() -> None:
    model = Word(styled()).model()
    pay = paragraphs(model)[1]
    assert [r["text"] for r in pay["runs"]] == ["Pay ", "$400", " by Friday, not later"]
    edited = Word(styled()).apply(
        [
            {
                "op": "set",
                "id": pay["id"],
                "runs": [
                    {"text": "Pay Casey $450 by Monday, "},
                    {"text": "not", "b": True},
                    {"text": " later"},
                ],
            }
        ]
    )
    runs = paragraphs(Word(edited).model())[1]["runs"]
    looks = {r["text"]: (r.get("color"), r.get("size"), r.get("b")) for r in runs}
    # The new amount is red as the old one was; what stands around it isn't.
    assert looks["$450"] == ("#C00000", 14.0, None)
    assert looks["Pay Casey "][0] is None and looks[" by Monday, "][0] is None
    assert looks["not"] == (None, runs[0].get("size"), True)
    xml = zipfile.ZipFile(io.BytesIO(edited)).read("word/document.xml").decode()
    assert 'commentRangeStart w:id="4"' in xml and 'commentRangeEnd w:id="4"' in xml


def test_new_paragraphs_and_rows_look_like_the_ones_they_join() -> None:
    document = Word(styled())
    model = document.model()
    blocks = paragraphs(model)
    heading = next(b for b in blocks if b["heading"] == 1 and b["runs"][0]["text"] == "Steps")
    table = next(b for b in model["blocks"] if b["type"] == "table")
    first, last = (table["rows"][n]["cells"][0]["blocks"][0]["id"] for n in (0, 2))
    edited = Word(styled()).apply(
        [
            {"op": "insert", "after": heading["id"], "id": "n1", "runs": [{"text": "In order:"}]},
            {
                "op": "insert",
                "after": "n1",
                "like": heading["id"],
                "id": "n2",
                "runs": [{"text": "More", "b": True}],
            },
            {
                "op": "add_row",
                "after": last,
                "id": "n3",
                "cells": [[{"text": "C3"}], [{"text": "12"}], [{"text": "$9.00"}]],
            },
            {"op": "add_row", "after": first, "id": "n4", "cells": [[{"text": "Z0"}]]},
            {"op": "delete_row", "id": last},
        ]
    )
    again = Word(edited).model()
    new = [
        b for b in paragraphs(again) if b["runs"] and b["runs"][0]["text"] in ("In order:", "More")
    ]
    assert [b["heading"] for b in new] == [0, 1]
    rows = next(b for b in again["blocks"] if b["type"] == "table")["rows"]
    text = [
        ["".join(r["text"] for r in cell["blocks"][0]["runs"]) for cell in row["cells"]]
        for row in rows
    ]
    assert text == [
        ["Plot", "Size", "Cost"],
        ["Z0", "", ""],
        ["A1", "10", "$25.00"],
        ["C3", "12", "$9.00"],
    ]
    assert [row["header"] for row in rows].count(True) <= 1
    # Under the header a row looks like the rows below it, not like the header.
    assert not rows[1]["cells"][0]["blocks"][0]["runs"][0].get("b")
    with pytest.raises(Exception, match="isn't in a table"):
        Word(styled()).apply([{"op": "add_row", "after": blocks[0]["id"], "id": "x", "cells": []}])
    with pytest.raises(Exception, match="3 columns"):
        Word(styled()).apply(
            [{"op": "add_row", "after": last, "id": "x", "cells": [[], [], [], []]}]
        )


def test_slides_keep_looks_and_come_with_text() -> None:
    model = Deck(deck()).model()
    first = next(
        s for s in model["slides"][0]["shapes"] if s.get("paragraphs") and len(s["paragraphs"]) > 1
    )
    ident = first["paragraphs"][0]["id"]
    edited = Deck(deck()).apply(
        [
            {
                "op": "set",
                "id": ident,
                "runs": [{"text": "Plots open in "}, {"text": "June", "b": True}],
            },
            {
                "op": "add_slide",
                "after": 0,
                "title": "Who does what",
                "points": ["Avery: water", "  on Mondays"],
            },
        ]
    )
    again = Deck(edited).model()
    runs = again["slides"][0]["shapes"][1]["paragraphs"][0]["runs"]
    assert [(r["text"], r.get("b"), r.get("size")) for r in runs] == [
        ("Plots open in ", None, 24.0),
        ("June", True, 24.0),
    ]
    assert runs[0]["color"] == runs[1]["color"]
    texts = [
        "".join(r["text"] for r in paragraph["runs"])
        for shape in again["slides"][1]["shapes"]
        for paragraph in shape.get("paragraphs", [])
    ]
    assert texts == ["Who does what", "Avery: water", "on Mondays"]
    assert len(again["slides"]) == 3


async def test_a_picture_comes_onto_a_slide_and_something_grows(chat_app: Client) -> None:  # noqa: F811
    _, client, _ = chat_app
    ref = await attach(client, "Co-op.pptx", deck())
    model = (await client.get("/api/files/model", params={"ref": ref})).json()
    taken = await client.post("/api/files/pictures", files={"file": ("plot.png", png())})
    name = taken.json()["name"]
    add = {"op": "add_thing", "id": "+1", "slide": 0, "picture": name, "box": [10, 20, 90, 60]}
    asked = {"ref": ref, "base": model["version"], "ops": [add]}
    [shown] = (await client.post("/api/files/things", json=asked)).json()["+1"]
    assert shown["type"] == "picture" and (shown["w"], shown["h"]) == (90, 60)
    # That was only asked. Now it's there.
    edit = {"ref": ref, "version": model["version"], "ops": [add]}
    assert (await client.post("/api/files/edit", json=edit)).status_code == 200
    fresh = (await client.get("/api/files/model", params={"ref": ref})).json()
    [*_, last] = fresh["slides"][0]["shapes"]
    seen = await client.get("/api/files/picture", params={"ref": ref, "name": last["image"]})
    assert seen.content == (await client.get(f"/api/files/pictures/{name}")).content
    notes = await attach(client, "notes.md", b"# Notes")
    wrong = await client.post("/api/files/things", json={**asked, "ref": notes})
    assert wrong.status_code == 422


async def test_a_new_slide_looks_as_it_was_shown_first(chat_app: Client) -> None:  # noqa: F811
    _, client, _ = chat_app
    ref = await attach(client, "Co-op.pptx", deck())
    model = (await client.get("/api/files/model", params={"ref": ref})).json()
    [layout] = model["layouts"]
    new = {"op": "new_slide", "id": "+1", "layout": layout["id"], "after": 0}
    asked = {"ref": ref, "base": model["version"], "ops": [new]}
    shown = (await client.post("/api/files/slides", json=asked)).json()
    [title] = shown["slides"]["+1"]["shapes"]
    assert title["paragraphs"][0]["id"] == "s+1p0" and shown["levels"][title["levels"]]
    # That was only asked. Then it's written on, and put first.
    ops = [
        new,
        {"op": "set", "id": "s+1p0", "runs": [{"text": "Seeds first"}]},
        {"op": "order_slides", "all": ["+1", 0, 1]},
    ]
    edit = {"ref": ref, "version": model["version"], "ops": ops}
    assert (await client.post("/api/files/edit", json=edit)).status_code == 200
    fresh = (await client.get("/api/files/model", params={"ref": ref})).json()
    assert len(fresh["slides"]) == 3
    [first] = fresh["slides"][0]["shapes"]
    assert (first["x"], first["y"]) == (title["x"], title["y"])
    assert first["paragraphs"][0]["runs"][0]["text"] == "Seeds first"


def test_the_previews_files_are_of_todays_kind() -> None:
    """/design draws the reader from what the server made of these files. When what it makes
    changes, that has to be made again (scripts/make_reader_preview.py)."""
    script = Path(__file__).parents[2] / "scripts/make_reader_preview.py"
    done = subprocess.run([sys.executable, str(script), "--check"], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize(
    ("name", "file"),
    [("Plan.xlsm", "garden.xlsx"), ("Letter.docm", "garden.docx"), ("Talk.pptm", "garden.pptx")],
)
async def test_office_files_with_macros_keep_them(chat_app: Client, name: str, file: str) -> None:  # noqa: F811
    """They open, are read and change like the others. What's in them that runs never does here,
    and is still there afterwards."""
    _, client, _ = chat_app
    macros = bytes(range(256)) * 4
    out = io.BytesIO((Path(__file__).parent / "fixtures/documents" / file).read_bytes())
    with zipfile.ZipFile(out, "a") as package:
        package.writestr("vbaProject.bin", macros)
    ref = await attach(client, name, out.getvalue())
    told = (await client.get(f"/api/attachments/{ref.split(':')[1]}/text")).text
    assert "Garden" in told or "Plot" in told
    model = (await client.get("/api/files/model", params={"ref": ref})).json()
    change: dict[str, Any]
    if name.endswith(".xlsm"):
        change = {"edits": [{"sheet": 0, "cell": "A9", "input": "Changed"}]}
    else:
        found = (
            model["blocks"]
            if name.endswith(".docm")
            else model["slides"][0]["shapes"][0]["paragraphs"]
        )
        line = next(one for one in found if one.get("runs") and not one.get("locked"))
        change = {"ops": [{"op": "set", "id": line["id"], "runs": [{"text": "Changed"}]}]}
    body = {"ref": ref, "version": model["version"], **change}
    saved = await client.post("/api/files/edit", json=body)
    assert saved.status_code == 200, saved.text
    file_ = await client.get("/api/files/download", params={"ref": ref})
    assert "macroEnabled" in file_.headers["content-type"]
    with zipfile.ZipFile(io.BytesIO(file_.content)) as package:
        assert package.read("vbaProject.bin") == macros
        assert any(b"Changed" in package.read(part) for part in package.namelist())
    kept = await client.post("/api/docs/upload", files={"file": (name, file_.content)})
    assert kept.status_code == 201 and kept.json()["kind"] == model["kind"]
