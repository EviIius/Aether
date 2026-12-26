"""Styles and lists a document doesn't have until they're used, and letters with a look of their
own."""

# ruff: noqa: E501 - a document's XML reads best a paragraph to a line.
from __future__ import annotations

import io
import re
import zipfile
from typing import Any

import pytest

from app.errors import AppError
from app.files.word import Word

from .papers import cell, p, paper, r, table
from .test_word_shapes import STYLES, document, item

Block = dict[str, Any]


def saved(data: bytes, *ops: dict[str, Any]) -> tuple[list[Block], dict[str, str]]:
    """The paragraphs after some edits, opened anew, and the parts of the file."""
    out = Word(data).apply(list(ops))
    archive = zipfile.ZipFile(io.BytesIO(out))
    parts = {name: archive.read(name).decode() for name in archive.namelist()}
    blocks = Word(out).model()["blocks"]
    return blocks, parts


def look(ident: str, **said: Any) -> dict[str, Any]:
    return {"op": "look", "id": ident, "look": said}


def styles_of(data: bytes) -> dict[str, dict[str, Any]]:
    return {one["id"]: one for one in Word(data).model()["styles"]}


# Styles


def test_word_s_own_styles_are_there_to_choose_from() -> None:
    known = styles_of(paper(p("Rake")))
    assert [one["name"] for one in known.values()] == [
        "Normal", "Title", "Subtitle", "heading 1", "heading 2", "heading 3", "Quote", "List Paragraph",
    ]  # fmt: skip
    assert (
        known["Title"]["look"]["look"]["size"] == 28 and known["Heading1"]["look"]["heading"] == 1
    )
    assert known["ListParagraph"]["listed"] and "listed" not in known["Quote"]
    # What's called so and isn't in the document looks like the rest, as it does in Word.
    (block,) = Word(paper(p("Rake", '<w:pStyle w:val="Heading1"/>'))).model()["blocks"]
    assert block["heading"] == 0


def test_a_document_is_given_a_style_when_it_s_used() -> None:
    data = paper(p("Rake") + p("Hoe"))
    blocks, parts = saved(data, look("p0", style="Heading2"), look("p1", align="center"))
    assert [block["heading"] for block in blocks] == [2, 0] and blocks[0]["look"]["size"] == 13
    # With what says that there's a part with styles now, and nothing in it that isn't used.
    assert re.findall(r'w:styleId="(\w+)"', parts["word/styles.xml"]) == ["Normal", "Heading2"]
    assert 'PartName="/word/styles.xml"' in parts["[Content_Types].xml"]
    assert 'Target="styles.xml"' in parts["word/_rels/document.xml.rels"]
    # A document that's as it was has none.
    _, parts = saved(data, look("p1", align="center"))
    assert "word/styles.xml" not in parts


def test_a_document_without_styles_looks_the_same_once_it_has_one() -> None:
    data = paper(p("Rake") + p("Hoe"))
    before = Word(data).model()["blocks"][0]
    blocks, parts = saved(data, look("p1", style="Quote"))
    assert blocks[0] == before and before["look"] == {"font": "Calibri", "size": 11}
    assert "docDefaults" in parts["word/styles.xml"]


def test_a_heading_that_isn_t_there_is_like_the_one_above_it() -> None:
    styles = (
        '<w:docDefaults><w:rPrDefault><w:rPr><w:sz w:val="22"/></w:rPr></w:rPrDefault></w:docDefaults>'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Text"><w:name w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Kop"><w:name w:val="heading 1"/><w:basedOn w:val="Text"/>'
        '<w:pPr><w:keepNext/><w:pageBreakBefore/><w:numPr><w:numId w:val="1"/></w:numPr></w:pPr>'
        '<w:rPr><w:rFonts w:ascii="Georgia"/><w:color w:val="1F4E3D"/><w:sz w:val="40"/></w:rPr></w:style>'
    )
    lists = '<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1"/></w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
    data = paper(p("Beds", '<w:pStyle w:val="Kop"/>') + p("Depth"), styles=styles, numbering=lists)
    known = styles_of(data)
    second, third = known["Heading2"]["look"], known["Heading3"]["look"]
    assert (second["look"]["font"], second["look"]["color"]) == ("Georgia", "#1F4E3D")
    assert [second["look"]["size"], third["look"]["size"]] == [17, 15]
    assert (second["heading"], second["keep"]) == (2, True)
    assert "fresh" not in second and "list" not in second
    blocks, parts = saved(data, look("p1", style="Heading2"))
    assert (blocks[1]["heading"], blocks[1]["marker"]) == (2, "")
    assert '<w:basedOn w:val="Kop"' in parts["word/styles.xml"]


# Lists


def test_a_new_list_has_a_pattern_of_its_own() -> None:
    data = paper(p("Dig") + p("Sow") + p("Rest") + p("Weed"))
    ops = [look("p0", list=["+number.1", 0]), look("p1", list=["+number.1", 1])]
    ops += [look("p2", list=["+bullet.1", 0]), look("p3", list=["+number.2", 0])]
    blocks, parts = saved(data, *ops)
    assert [block["marker"] for block in blocks] == ["1.", "a.", "•", "1."]
    assert [block["left"] for block in blocks] == [36, 72, 36, 36]
    assert 'PartName="/word/numbering.xml"' in parts["[Content_Types].xml"]
    # Patterns come before what's made of them.
    tags = re.findall(r"<w:(abstractNum|num) ", parts["word/numbering.xml"])
    assert tags == ["abstractNum"] * 3 + ["num"] * 3


def test_a_new_list_like_another_counts_by_itself() -> None:
    # One comes before the list it's like, and one between its items.
    data = document(p("Zero") + item("One") + p("Between") + item("Two") + p("Six", ""))
    ops = [look("p0", list=["+1.1", 0]), look("p2", list=["+1.2", 0]), look("p4", list=["+1.2", 0])]
    blocks, parts = saved(data, *ops)
    assert [block["marker"] for block in blocks] == ["1.", "1.", "1.", "2.", "2."]
    assert blocks[0]["sign"] == blocks[1]["sign"]
    assert len(re.findall(r"<w:num ", parts["word/numbering.xml"])) == 6  # There were four.
    # One like a list that begins at five begins at one.
    blocks, _ = saved(document(item("Five", num=3) + p("One")), look("p1", list=["+3.1", 0]))
    assert [block["marker"] for block in blocks] == ["5.", "1."]
    # And one that's put into the list goes on in it.
    blocks, _ = saved(data, look("p4", list=["1", 0]))
    assert blocks[4]["marker"] == "3."
    with pytest.raises(AppError):
        saved(data, look("p4", list=["+77.1", 0]))


def test_the_page_can_begin_a_list_by_itself() -> None:
    model = Word(paper(p("Rake"))).model()
    fresh = {kind: model["levels"][model["fresh"][kind]] for kind in ("bullet", "number")}
    assert [one["text"] for one in fresh["bullet"][:3]] == ["•", "o", "▪"]
    assert [(one["kind"], one["text"]) for one in fresh["number"][:3]] == [
        ("decimal", "%1."), ("lowerLetter", "%2."), ("lowerRoman", "%3."),
    ]  # fmt: skip


# Letters


def words(block: Block) -> list[dict[str, Any]]:
    return [{key: value for key, value in run.items() if key != "b"} for run in block["runs"]]


def test_letters_can_have_a_look_of_their_own() -> None:
    data = paper(p("Rake and hoe"))
    runs = [
        {"text": "Rake", "as": "p0:0", "set": {"size": 14.5, "color": "#C00000"}},
        {"text": " and ", "as": "p0:4"},
        {"text": "hoe", "as": "p0:9", "set": {"hl": "#FFFF00", "font": "Georgia"}},
    ]
    (block,), parts = saved(data, {"op": "set", "id": "p0", "runs": runs})
    assert words(block) == [
        {"text": "Rake", "color": "#C00000", "size": 14.5},
        {"text": " and "},
        {"text": "hoe", "font": "Georgia", "hl": "#FFFF00"},
    ]
    assert '<w:highlight w:val="yellow"' in parts["word/document.xml"]


def test_a_look_can_be_taken_back_from_letters() -> None:
    dyed = '<w:rFonts w:ascii="Georgia"/><w:b/><w:color w:val="C00000" w:themeColor="accent2"/><w:sz w:val="40"/><w:shd w:val="clear" w:fill="FFF2CC"/>'
    data = paper(p(runs=r("Rake", dyed) + r(" and hoe")))
    gone = {"size": None, "color": None, "hl": None, "font": None}
    runs = [
        {"text": "Rake", "b": True, "as": "p0:0", "set": gone},
        {"text": " and hoe", "as": "p0:4"},
    ]
    (block,), parts = saved(data, {"op": "set", "id": "p0", "runs": runs})
    assert words(block) == [{"text": "Rake"}, {"text": " and hoe"}] and block["runs"][0]["b"]
    assert "themeColor" not in parts["word/document.xml"]


def test_a_look_that_letters_have_from_their_own_style_can_be_taken_back_too() -> None:
    loud = (
        '<w:style w:type="character" w:styleId="Loud"><w:name w:val="Loud"/>'
        '<w:rPr><w:rFonts w:ascii="Cambria" w:hAnsi="Cambria"/><w:color w:val="C00000"/><w:sz w:val="40"/></w:rPr></w:style>'
    )
    data = paper(p(runs=r("Rake", '<w:rStyle w:val="Loud"/>')), styles=STYLES + loud)
    (block,) = Word(data).model()["blocks"]
    assert {**block["runs"][0]}.items() >= {"font": "Cambria", "size": 20, "color": "#C00000"}.items()  # fmt: skip
    plain = {"size": None, "font": None, "color": None}
    run = {"text": "Rake", "as": "p0:0", "set": plain}
    (block,), parts = saved(data, {"op": "set", "id": "p0", "runs": [run]})
    assert not {"font", "size", "color"} & block["runs"][0].keys()
    # What's of its own besides stays, and so does its name.
    assert 'w:val="Loud"' in parts["word/document.xml"]


def test_a_style_can_take_what_locked_letters_said() -> None:
    """A paragraph that a field goes on from isn't written anew: what goes of its letters' look is
    said with the style."""
    size = '<w:sz w:val="24"/><w:rFonts w:ascii="Arial"/>'
    link = f'<w:hyperlink w:anchor="shed">{r("shed", size)}</w:hyperlink>'
    field = (
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>REF a</w:instrText></w:r>'
    )
    field += '<w:r><w:fldChar w:fldCharType="separate"/></w:r>' + r("3", size)
    ends = '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    data = paper(
        "<w:p>" + r("Tools on page ", "<w:b/>" + size) + field + link + "</w:p>" + p(runs=ends)
    )
    assert [block["locked"] for block in Word(data).model()["blocks"]] == [True, True]
    blocks, parts = saved(data, look("p0", style="Heading1", plain=["size", "font", "b"]))
    runs = blocks[0]["runs"]
    assert [run.get("size") for run in runs] == [None, 12]  # Links keep theirs.
    assert parts["word/document.xml"].count("w:sz ") == 1
    assert [run["text"] for run in runs] == ["Tools on page 3", "shed"]
    with pytest.raises(AppError):
        saved(data, look("p0", plain=["shadow"]))


def test_a_line_without_words_keeps_the_look_it_s_given() -> None:
    runs = [{"text": "", "as": "-", "set": {"size": 20, "color": "#C00000"}}]
    data = paper(p("Rake") + p())
    blocks, _ = saved(data, {"op": "set", "id": "p1", "runs": runs})
    assert blocks[1]["look"]["size"] == 20 and blocks[1]["look"]["color"] == "#C00000"
    blocks, _ = saved(data, {"op": "set", "id": "p1", "runs": [{"text": "", "b": True, "as": "-"}]})
    assert blocks[1]["look"]["b"] and "b" not in blocks[0]["look"]


@pytest.mark.parametrize("said", [{"size": 0}, {"color": "red"}, {"hl": "#12"}, {"font": "a\nb"}])
def test_letters_can_t_look_like_anything(said: dict[str, Any]) -> None:
    with pytest.raises(AppError):
        saved(
            paper(p("Rake")),
            {"op": "set", "id": "p0", "runs": [{"text": "Rake", "as": "-", "set": said}]},
        )


def test_lines_can_be_further_apart() -> None:
    held = '<w:spacing w:before="120" w:line="300" w:lineRule="exact"/>'
    data = document(p("Rake", held) + p("Hoe"))
    blocks, parts = saved(data, look("p0", line=1.5), look("p1", line=1))
    assert (blocks[0]["line"], blocks[0]["before"]) == (1.5, 6) and "leading" not in blocks[0]
    # As the style has it anyway: nothing's said of it.
    assert blocks[1]["line"] == 1 and parts["word/document.xml"].count("w:line=") == 1
    with pytest.raises(AppError):
        saved(data, look("p0", line=50))


def test_what_a_table_says_of_its_words_can_be_unsaid() -> None:
    """Here all lines are further apart but those in the table: the same said of one of these has
    to be written."""
    styles = (
        '<w:docDefaults><w:pPrDefault><w:pPr><w:spacing w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
        '<w:style w:type="table" w:styleId="Close"><w:name w:val="Close"/><w:pPr><w:spacing w:line="240" w:lineRule="auto"/><w:jc w:val="center"/></w:pPr></w:style>'
    )
    body = p("Rake") + table([cell("Hoe")], '<w:tblStyle w:val="Close"/>')
    data = paper(body, styles=styles)
    (_, block) = Word(data).model()["blocks"]
    (one,) = block["rows"][0]["cells"][0]["blocks"]
    assert (one["line"], one["align"]) == (1, "center")
    _, parts = saved(data, look("p0", line=1.15), look("p1", line=1.15, align="left"))
    xml = parts["word/document.xml"]
    assert xml.count('w:line="276"') == 1 and '<w:jc w:val="left"' in xml
