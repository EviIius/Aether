"""Links in Word documents: made of words, gone to somewhere else, taken away, and those that stay in
the document."""

# ruff: noqa: E501 - a document's XML reads best a paragraph to a line.
from __future__ import annotations

import io
import zipfile
from typing import Any

import pytest

from app.errors import AppError
from app.files.word import Word

from .papers import STYLES, p, paper, r

Block = dict[str, Any]
SHED = "https://larch.example/shed?key=1&day=2"


def saved(data: bytes, *ops: Block) -> tuple[list[Block], str, zipfile.ZipFile]:
    out = Word(data).apply(list(ops))
    package = zipfile.ZipFile(io.BytesIO(out))
    return Word(out).model()["blocks"], package.read("word/document.xml").decode(), package


def told(block: Block) -> list[tuple[str, str]]:
    return [(run["text"], run.get("link", "")) for run in block["runs"]]


def test_a_link_is_made_of_words_that_were_there() -> None:
    data = paper(p(runs=r("Ask at the ") + r("shed", "<w:b/>") + r(".")), styles=STYLES)
    assert Word(data).model()["fresh"]["link"] == {"color": "#0563C1", "u": True}
    runs = [
        {"text": "Ask at the ", "as": "p0:0"},
        {"text": "shed", "as": "p0:11", "b": True, "u": True, "rid": f"+{SHED}"},
        {"text": ".", "as": "p0:15"},
    ]
    (block,), xml, package = saved(data, {"op": "set", "id": "p0", "runs": runs})
    assert told(block) == [("Ask at the ", ""), ("shed", SHED), (".", "")]
    link = block["runs"][1]
    assert (link["b"], link["u"], link["color"]) == (True, True, "#0563C1")
    # It's underlined and blue by its style, which the document has now.
    assert "<w:u " not in xml and xml.count('<w:rStyle w:val="Hyperlink"') == 1
    assert 'w:styleId="Hyperlink"' in package.read("word/styles.xml").decode()
    rels = package.read("word/_rels/document.xml.rels").decode()
    assert 'Target="https://larch.example/shed?key=1&amp;day=2"' in rels
    assert rels.count('TargetMode="External"') == 1


def linked() -> bytes:
    runs = [
        {"text": "Ask at the ", "as": "p0:0"},
        {"text": "shed", "as": "p0:11", "u": True, "rid": f"+{SHED}"},
        {"text": ".", "as": "p0:15"},
    ]
    data = paper(p("Ask at the shed.") + p("Or here."), styles=STYLES)
    return Word(data).apply([{"op": "set", "id": "p0", "runs": runs}])


def test_a_link_goes_somewhere_else_or_is_words_again() -> None:
    data = linked()
    (block, _) = Word(data).model()["blocks"]
    rid = block["runs"][1]["rid"]
    ask, shed, end = (
        {"text": text, "as": f"p0:{at}"}
        for text, at in (("Ask at the ", 0), ("shed", 11), (".", 15))
    )
    there = {**shed, "u": True, "rid": "+mailto:avery@larch.example"}
    (block, _), xml, _ = saved(data, {"op": "set", "id": "p0", "runs": [ask, there, end]})
    assert told(block)[1] == ("shed", "mailto:avery@larch.example")
    assert xml.count("<w:hyperlink") == 1 and xml.count("<w:rStyle") == 1
    assert f'"{rid}"' not in xml
    # Without it, they look like those beside them.
    again = [ask, {"text": "shed", "as": "p0:0"}, end]
    (block, _), xml, _ = saved(data, {"op": "set", "id": "p0", "runs": again})
    assert told(block) == [("Ask at the shed.", "")]
    assert "w:hyperlink" not in xml and "rStyle" not in xml


def test_a_link_looks_like_one_whatever_colour_its_words_had() -> None:
    red = '<w:color w:val="FF0000"/><w:u w:val="double"/><w:sz w:val="40"/>'
    data = paper(p(runs=r("shed", red)), styles=STYLES)
    run = {"text": "shed", "as": "p0:0", "u": True, "rid": f"+{SHED}"}
    (block,), xml, _ = saved(data, {"op": "set", "id": "p0", "runs": [run]})
    link = block["runs"][0]
    assert (link["color"], link["u"], link["size"]) == ("#0563C1", True, 20)
    assert "under" not in link and "FF0000" not in xml and "double" not in xml
    # A colour it's given then is its own, and one that only goes somewhere else keeps its look.
    given = {**run, "set": {"color": "#00FF00"}}
    (block,), _, _ = saved(data, {"op": "set", "id": "p0", "runs": [given]})
    assert block["runs"][0]["color"] == "#00FF00"
    old = f'<w:hyperlink w:anchor="beds">{r("shed", red)}</w:hyperlink>'
    data = paper(p(runs=old), styles=STYLES)
    (block,), xml, _ = saved(data, {"op": "set", "id": "p0", "runs": [run]})
    assert told(block) == [("shed", SHED)] and block["runs"][0]["color"] == "#FF0000"
    assert "rStyle" not in xml and "anchor" not in xml


def test_a_link_keeps_the_font_its_words_had_from_a_style() -> None:
    part = (
        '<w:style w:type="character" w:styleId="Part"><w:name w:val="Part"/>'
        '<w:rPr><w:rFonts w:ascii="Georgia" w:hAnsi="Georgia"/><w:sz w:val="28"/></w:rPr></w:style>'
    )
    data = paper(p(runs=r("shed", '<w:rStyle w:val="Part"/>')), styles=STYLES + part)
    run = {"text": "shed", "as": "p0:0", "u": True, "rid": f"+{SHED}"}
    (block,), xml, _ = saved(data, {"op": "set", "id": "p0", "runs": [run]})
    link = block["runs"][0]
    assert (link["font"], link["size"], link["color"]) == ("Georgia", 14, "#0563C1")
    assert xml.count("<w:rStyle") == 1


def test_a_link_goes_around_what_is_kept_among_its_words() -> None:
    field = '<w:fldSimple w:instr=" PAGE "><w:r><w:t>3</w:t></w:r></w:fldSimple>'
    data = paper(p(runs=r("Page ") + field + r(".")), styles=STYLES)
    rid = {"rid": f"+{SHED}"}
    runs = [
        {"text": "Page ", "as": "p0:0", "u": True, **rid},
        {"text": "\ufffc", "kept": "p0#0", **rid},
        {"text": ".", "as": "p0:6"},
    ]
    (block,), xml, _ = saved(data, {"op": "set", "id": "p0", "runs": runs})
    assert [run.get("link", "") for run in block["runs"]] == [SHED, SHED, ""]
    assert xml.count("<w:hyperlink") == 1 and "<w:fldSimple" in xml


def test_an_address_is_said_once_however_many_links_go_there() -> None:
    data = linked()
    more = [
        {"text": "Or ", "as": "p1:0"},
        {"text": "here", "as": "p1:3", "u": True, "rid": f"+{SHED}"},
    ]
    blocks, _, package = saved(data, {"op": "set", "id": "p1", "runs": more})
    assert told(blocks[1]) == [("Or ", ""), ("here", SHED)]
    assert package.read("word/_rels/document.xml.rels").decode().count("External") == 1


@pytest.mark.parametrize(
    "address", ["javascript:alert(1)", "file:///etc/passwd", "https://a b", ""]
)
def test_a_link_only_goes_to_pages_and_people(address: str) -> None:
    run = {"text": "x", "as": "-", "u": True, "rid": f"+{address}"}
    with pytest.raises(AppError, match="can't go there"):
        Word(paper(p("x"))).apply([{"op": "set", "id": "p0", "runs": [run]}])


def test_a_link_in_the_document_knows_where_it_goes() -> None:
    link = '<w:hyperlink w:anchor="{0}"><w:r><w:t>{0}</w:t></w:r></w:hyperlink>'
    mark = '<w:bookmarkStart w:id="{0}" w:name="{1}"/><w:bookmarkEnd w:id="{0}"/>'
    data = paper(
        p(runs="".join(link.format(name) for name in ("beds", "sheds", "_top", "gone")))
        + p(runs=mark.format(1, "beds") + r("Beds"))
        + mark.format(2, "sheds") + p("Between") + mark.format(3, "nobody") + p("After")
    )  # fmt: skip
    assert Word(data).model()["places"] == {"_top": "p0", "beds": "p1", "sheds": "p2"}
    assert "places" not in Word(paper(p("x"))).model()
