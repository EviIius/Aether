"""How Aether reads a Word document for its page: the looks its styles, tables and lists give its
words, the pages they stand on, notes, comments and tracked changes; and what an edit keeps of all
that. The documents are made here, each of only the parts it's about."""

# ruff: noqa: E501 - a document's XML reads best a paragraph to a line.
from __future__ import annotations

import io
import re
import warnings
import zipfile
from typing import Any
from xml.etree import ElementTree as ET

import pytest

from app.files.word import Word
from app.files.word_runs import seen
from tests.papers import (
    END,
    START,
    R,
    W,
    cell,
    comment,
    p,
    paper,
    r,
    table,
    thread,
)

STRICT = "http://purl.oclc.org/ooxml/wordprocessingml/main"
Block = dict[str, Any]


def read(body: str, **parts: str) -> dict[str, Any]:
    return Word(paper(body, **parts)).model()


def words(block: Block) -> str:
    return "".join(run.get("text", "") for run in block["runs"])


def edited(data: bytes, ops: list[dict[str, Any]]) -> tuple[Word, str]:
    """The document after an edit, opened anew, and what it's written as."""
    saved = Word(data).apply(ops)
    xml = zipfile.ZipFile(io.BytesIO(saved)).read("word/document.xml").decode()
    return Word(saved), xml


# Looks


LOOKS = (
    '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Georgia"/><w:sz w:val="22"/></w:rPr></w:rPrDefault>'
    '<w:pPrDefault><w:pPr><w:spacing w:after="160" w:line="259" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
    '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>'
    '<w:pPr><w:keepNext/><w:spacing w:before="240" w:after="0"/><w:outlineLvl w:val="0"/></w:pPr>'
    '<w:rPr><w:b/><w:color w:val="2F5496"/><w:sz w:val="32"/></w:rPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="Quiet"><w:name w:val="Quiet"/><w:basedOn w:val="Heading1"/>'
    '<w:pPr><w:contextualSpacing/><w:spacing w:before="100" w:after="100"/></w:pPr><w:rPr><w:b w:val="0"/><w:i/></w:rPr></w:style>'
    '<w:style w:type="character" w:styleId="Strong"><w:name w:val="Strong"/><w:rPr><w:b/></w:rPr></w:style>'
)


def test_a_paragraph_looks_as_its_styles_say() -> None:
    model = read(
        p("Beds", '<w:pStyle w:val="Heading1"/>')
        + p("Water", '<w:pStyle w:val="Quiet"/>')
        + p("Rota", '<w:pStyle w:val="Quiet"/>')
        + p("plain ", runs=r("strong", '<w:rStyle w:val="Strong"/>') + r("small", '<w:sz w:val="16"/>')),
        styles=LOOKS,
    )  # fmt: skip
    heading, water, rota, text = model["blocks"]
    assert model["base"] == {"font": "Georgia", "size": 11.0}
    assert (heading["heading"], heading["before"], heading["after"]) == (1, 12.0, 0.0)
    assert heading["keep"] and heading["line"] == pytest.approx(1.079, abs=0.001)
    assert heading["look"] == {"b": True, "font": "Georgia", "size": 16.0, "color": "#2F5496"}
    # What a style is based on goes on in it, unless it says otherwise.
    assert water["look"] == {"i": True, "font": "Georgia", "size": 16.0, "color": "#2F5496"}
    # There's no room between two of a kind, when that's what the style wants: the page sees to it.
    assert all(
        (one["before"], one["after"], one["contextual"]) == (5.0, 5.0, True)
        for one in (water, rota)
    )
    assert [one.get("style") for one in model["blocks"]] == ["Heading1", "Quiet", "Quiet", None]
    # Runs only say what's unlike their paragraph.
    assert text["runs"] == [{"text": "plain "}, {"text": "strong", "b": True}, {"text": "small", "size": 8.0}]  # fmt: skip


def test_lines_and_grounds_go_around_paragraphs() -> None:
    box = '<w:pBdr><w:top w:val="single" w:sz="8" w:color="FF0000"/><w:bottom w:val="single" w:sz="8" w:color="FF0000"/></w:pBdr>'
    model = read(
        p("One", box) + p("Two", box) + p("Dark", '<w:shd w:val="clear" w:fill="1F2937"/>')
    )
    one, two, last = model["blocks"]
    assert one["lines"] == two["lines"] and set(one["lines"]) == {"top", "bottom"}
    assert one["lines"]["top"]["w"] == 1.0 and one["lines"]["top"]["color"] == "#FF0000"
    # Words that say no colour are light on a dark ground.
    assert last["fill"] == "#1F2937" and last["look"]["color"] == "#FFFFFF"


def test_pages_begin_and_lines_stay_where_the_document_says() -> None:
    model = read(
        p("a", "<w:pageBreakBefore/><w:keepLines/><w:widowControl w:val=\"0\"/>")
        + p("b", '<w:spacing w:line="280" w:lineRule="exact"/><w:tabs><w:tab w:val="right" w:pos="9000" w:leader="dot"/></w:tabs>')
        + p("c", '<w:ind w:left="720" w:hanging="360" w:right="720"/><w:jc w:val="both"/>')
    )  # fmt: skip
    a, b, c = model["blocks"]
    assert a["fresh"] and a["whole"] and a["alone"]
    assert b["exact"] and b["leading"] == 14.0 and b["tabs"] == [[450.0, "right", "dot"]]
    assert (c["left"], c["first"], c["right"], c["align"]) == (36.0, -18.0, 36.0, "justify")


# Lists


def levels(*said: tuple[str, str]) -> str:
    return "".join(
        f'<w:lvl w:ilvl="{at}"><w:start w:val="1"/><w:numFmt w:val="{kind}"/><w:lvlText w:val="{text}"/>'
        f'<w:pPr><w:ind w:left="{720 * (at + 1)}" w:hanging="360"/></w:pPr></w:lvl>'
        for at, (kind, text) in enumerate(said)
    )


def item(text: str, level: int = 0, num: int = 1) -> str:
    return p(text, f'<w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="{num}"/></w:numPr>')


def test_lists_count_as_word_does() -> None:
    numbering = (
        f'<w:abstractNum w:abstractNumId="0">{levels(("decimal", "%1."), ("lowerLetter", "%1.%2)"), ("lowerRoman", "%3"))}</w:abstractNum>'
        '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
        '<w:num w:numId="2"><w:abstractNumId w:val="0"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="5"/></w:lvlOverride></w:num>'
    )
    body = "".join(
        [item("a"), item("b", 1), item("c", 1), item("d", 2), item("e"), item("f", 1)]
        + [p("between"), item("g", 0, 2), item("h")]
    )
    model = read(body, numbering=numbering)
    assert [block["marker"] for block in model["blocks"]] == [
        "1.", "1.a)", "1.b)", "i", "2.", "2.a)", "", "5.", "6.",
    ]  # fmt: skip
    first, second, *_ = model["blocks"]
    assert (first["left"], first["first"], second["left"], second["level"]) == (
        36.0,
        -18.0,
        72.0,
        1,
    )


# Tables


BANDED = (
    '<w:style w:type="table" w:styleId="Banded"><w:name w:val="Banded"/>'
    '<w:tblPr><w:tblStyleRowBandSize w:val="1"/><w:tblBorders><w:insideH w:val="single" w:sz="4" w:color="999999"/></w:tblBorders></w:tblPr>'
    '<w:tblStylePr w:type="firstRow"><w:rPr><w:b/><w:color w:val="FFFFFF"/></w:rPr><w:tcPr><w:shd w:val="clear" w:fill="2F5496"/></w:tcPr></w:tblStylePr>'
    '<w:tblStylePr w:type="band1Horz"><w:tcPr><w:shd w:val="clear" w:fill="D9E2F3"/></w:tcPr></w:tblStylePr></w:style>'
)


def test_a_tables_style_dresses_its_rows() -> None:
    rows = [cell("Plot") + cell("Cost"), cell("A1") + cell("25"), cell("B2") + cell("40")]
    look = '<w:tblStyle w:val="Banded"/><w:tblLook w:firstRow="1" w:lastRow="0" w:firstColumn="0" w:lastColumn="0" w:noHBand="0" w:noVBand="1"/>'
    (block,) = read(table(rows, look), styles=LOOKS + BANDED)["blocks"]
    head, one, two = block["rows"]
    assert block["widths"] == [100.0, 150.0]
    assert [row["cells"][0]["fill"] for row in block["rows"]] == ["#2F5496", "#D9E2F3", ""]
    assert head["cells"][0]["blocks"][0]["look"]["b"] is True
    assert head["cells"][0]["blocks"][0]["look"]["color"] == "#FFFFFF"
    assert "b" not in one["cells"][0]["blocks"][0]["look"]
    # The line between two rows is said once for both of them.
    assert head["cells"][0]["lines"]["bottom"]["color"] == "#999999"
    assert "bottom" not in two["cells"][0].get("lines", {})


def test_merged_cells_and_what_cells_say_themselves() -> None:
    rows = [
        cell("Wide", '<w:gridSpan w:val="2"/>'),
        cell("Down", '<w:vMerge w:val="restart"/><w:vAlign w:val="center"/>') + cell("1"),
        cell("", "<w:vMerge/>") + cell("2", '<w:tcMar><w:left w:w="200" w:type="dxa"/></w:tcMar>'),
    ]
    (block,) = read(table(rows))["blocks"]
    wide, down, rest = (row["cells"] for row in block["rows"])
    assert wide[0]["span"] == 2 and down[0]["down"] == 2 and down[0]["anchor"] == "center"
    assert rest[0]["merged"] and rest[1]["insets"] == [10.0, 0.0, 5.4, 0.0]


# Sections


def test_sections_have_their_own_pages_and_what_stands_around_them() -> None:
    first = (
        '<w:sectPr><w:headerReference w:type="default" r:id="header1"/><w:footerReference w:type="first" r:id="footer1"/>'
        '<w:type w:val="nextPage"/><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1440" w:right="1080" w:bottom="1440" w:left="1080" w:header="720" w:footer="720" w:gutter="0"/><w:titlePg/></w:sectPr>'
    )
    last = (
        '<w:sectPr><w:type w:val="continuous"/><w:pgSz w:w="15840" w:h="12240" w:orient="landscape"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/><w:cols w:num="2" w:space="720" w:sep="1"/><w:pgNumType w:start="5" w:fmt="lowerRoman"/></w:sectPr>'
    )
    model = read(
        p("One", first) + p("Two") + p("Three") + last,
        header1=p("Garden co-op"),
        footer1=p(
            "Page ", runs='<w:fldSimple w:instr=" PAGE "><w:r><w:t>1</w:t></w:r></w:fldSimple>'
        ),
    )
    one, two = model["sections"]
    assert (one["to"], two["to"]) == (1, 3)
    assert (
        one["page"]["left"] == 54.0
        and one["first"]
        and one["foot"] == {"first": "word/footer1.xml"}
    )
    assert (two["page"]["width"], two["start"], two["ruled"]) == (792.0, "continuous", True)
    assert two["columns"] == [[306.0, 36.0], [306.0, 36.0]]
    assert two["count"] == {"from": 5, "kind": "lowerRoman"}
    # What a section doesn't say of its headers it has from the one before.
    assert two["head"] == {"default": "word/header1.xml"}
    assert words(model["parts"]["word/header1.xml"][0]) == "Garden co-op"
    assert any(run.get("field") == "page" for run in model["parts"]["word/footer1.xml"][0]["runs"])


# Notes, comments and changes


def test_notes_are_numbered_as_their_signs_come() -> None:
    note = '<w:footnote w:id="{0}"><w:p><w:r><w:footnoteRef/></w:r><w:r><w:t xml:space="preserve"> {1}</w:t></w:r></w:p></w:footnote>'
    ref = '<w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:footnoteReference w:id="{0}"/></w:r>'
    model = read(
        p("Peat", runs=ref.format(7)) + p("Loam", runs=ref.format(2)),
        footnotes='<w:footnote w:type="separator" w:id="-1"><w:p/></w:footnote>'
        + note.format(2, "Second.")
        + note.format(7, "First."),
    )
    assert [note["mark"] for note in model["notes"]] == ["1", "2"]
    assert [words(note["blocks"][0]) for note in model["notes"]] == ["1 First.", "2 Second."]
    peat = model["blocks"][0]
    (sign,) = peat["runs"][-1]["held"]
    assert not peat["locked"] and sign["note"] == 0 and sign["text"] == "1"
    # The page counts them again when one goes: it's told how, and which of its words is the sign.
    assert model["counting"] == {"foot": "decimal", "end": "lowerRoman"}
    assert [run.get("noted") for run in model["notes"][0]["blocks"][0]["runs"]] == [True, None]


COMMENTS = {
    "comments": comment(0, "Avery", "How deep?") + comment(1, "Blake", "Two feet."),
    "commentsExtended": thread(0, done=True) + thread(1, 0),
}


def test_comments_come_with_their_answers_and_the_words_they_are_about() -> None:
    body = p(runs=r("Dig ") + START.format(0) + START.format(1) + r("the bed") + END.format(0) + END.format(1) + r(" now"))  # fmt: skip
    model = read(body, **COMMENTS)
    (thread,) = model["remarks"]
    assert model["people"] == ["Avery", "Blake"]
    assert (thread["by"], thread["text"], thread["done"]) == (0, "How deep?", True)
    assert [(one["by"], one["text"]) for one in thread["answers"]] == [(1, "Two feet.")]
    assert [(run["text"], run.get("remark")) for run in model["blocks"][0]["runs"]] == [
        ("Dig ", None), ("the bed", 0), (" now", None),
    ]  # fmt: skip


def test_tracked_changes_show_who_changed_what() -> None:
    by = 'w:id="1" w:author="Casey" w:date="2026-11-04T10:00:00Z"'
    new, old = f"<w:ins {by}>{r('new')}</w:ins>", f"<w:del {by}><w:r><w:delText>old</w:delText></w:r></w:del>"  # fmt: skip
    model = read(
        p("Keep ", runs=new + old)
        + p(props=f"<w:rPr><w:del {by}/></w:rPr>", runs=old)
        + p("Stays", f"<w:rPr><w:del {by}/></w:rPr>")
    )
    change, away, stays = model["blocks"]
    assert [[one.get("new"), one.get("gone")] for one in seen(change["runs"])] == [
        [None, None], [True, None], [None, True],
    ]  # fmt: skip
    assert not change["locked"] and model["people"] == ["Casey"]
    # One whose end was taken out with all its words isn't there without the changes.
    assert away["gone"] and "gone" not in stays


# What isn't plain words


def test_equations_come_as_mathml_and_as_words() -> None:
    math = (
        "<m:oMathPara><m:oMath><m:r><m:t>x=</m:t></m:r><m:f><m:num><m:r><m:t>1</m:t></m:r></m:num>"
        "<m:den><m:rad><m:radPr><m:degHide m:val=\"1\"/></m:radPr><m:deg/><m:e><m:sSup><m:e><m:r><m:t>y</m:t></m:r></m:e>"
        "<m:sup><m:r><m:t>2</m:t></m:r></m:sup></m:sSup></m:e></m:rad></m:den></m:f></m:oMath></m:oMathPara>"
    )  # fmt: skip
    (block,) = read(p(runs=math))["blocks"]
    (run,) = seen(block["runs"])
    head, _, *held = run["math"]
    assert head == "math" and [one[0] for one in held] == ["mi", "mo", "mfrac"]
    top, under = held[2][2:]
    assert top == ["mn", {}, "1"]
    assert under[0] == "msqrt" and under[2][0] == "msup"
    assert run["text"] == "x=1y2" and not block["locked"]


def test_what_floats_says_where_it_lies_and_holds_its_own_words() -> None:
    box = (
        '<w:r><w:drawing><wp:anchor distT="0" distB="0" distL="114300" distR="114300" relativeHeight="7" behindDoc="0">'
        '<wp:positionH relativeFrom="margin"><wp:align>right</wp:align></wp:positionH>'
        '<wp:positionV relativeFrom="paragraph"><wp:posOffset>127000</wp:posOffset></wp:positionV>'
        '<wp:extent cx="1828800" cy="914400"/><wp:wrapSquare wrapText="bothSides"/><wp:docPr id="1" name="Box"/>'
        '<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp><wps:spPr>'
        '<a:prstGeom prst="rect"/><a:solidFill><a:srgbClr val="FFF2CC"/></a:solidFill></wps:spPr>'
        f"<wps:txbx><w:txbxContent>{p('Bring gloves')}</w:txbxContent></wps:txbx><wps:bodyPr/></wps:wsp></a:graphicData></a:graphic>"
        "</wp:anchor></w:drawing></w:r>"
    )
    (block,) = read(p("Digging day", runs=box))["blocks"]
    (thing,) = block["things"]
    assert (thing["w"], thing["h"]) == (144.0, 72.0)
    at = thing["at"]
    assert (at["from_x"], at["side_x"], at["from_y"], at["y"]) == ("margin", "right", "paragraph", 10.0)  # fmt: skip
    assert at["wrap"] == "square" and at["pad"] == [9.0, 0.0, 9.0, 0.0]
    assert words(thing["shapes"][0]["blocks"][0]) == "Bring gloves"
    # The words beside it can still be changed.
    assert not block["locked"] and words(block) == "Digging day"


def test_paragraphs_in_a_frame_know_their_place() -> None:
    model = read(
        p("O", '<w:framePr w:dropCap="drop" w:lines="3" w:wrap="around"/>')
        + p("Address", '<w:framePr w:w="4000" w:hSpace="180" w:wrap="around" w:hAnchor="margin" w:xAlign="right" w:yAlign="bottom"/>')
    )  # fmt: skip
    drop, address = (block["frame"] for block in model["blocks"])
    assert drop == {"drop": 3, "margin": False}
    assert (address["w"], address["side_x"], address["from_x"]) == (200.0, "right", "margin")
    # A paragraph has no foot to stand at: it's the page's.
    assert (address["side_y"], address["from_y"]) == ("bottom", "margin")


def test_documents_of_the_strict_kind_read_the_same() -> None:
    body = p("Beds", '<w:pStyle w:val="Heading1"/>') + table([cell("a") + cell("b")])
    data = paper(body, styles=LOOKS)
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as was, zipfile.ZipFile(out, "w") as now:
        for one in was.namelist():
            now.writestr(one, was.read(one).replace(W.encode(), STRICT.encode()).replace(
                R.encode(), b"http://purl.oclc.org/ooxml/officeDocument/relationships"))  # fmt: skip
    assert Word(out.getvalue()).model() == Word(data).model()


def test_reading_warns_of_nothing() -> None:
    settings = '<w:compat><w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat>'
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        for held in (settings, "<w:compat/>", ""):
            read(p("a") + table([cell("b") + cell("c")]), settings=held, styles=LOOKS + BANDED)


# Editing


def test_an_edit_leaves_marks_at_their_own_words() -> None:
    mark = '<w:bookmarkStart w:id="5" w:name="depth"/>'
    body = p(runs=r("Dig ") + START.format(0) + r("the bed") + END.format(0) + mark + r(" deep") + '<w:bookmarkEnd w:id="5"/>')  # fmt: skip
    data = paper(body, **COMMENTS)
    was = Word(data).model()["blocks"][0]["runs"]
    runs = [{**was[0], "text": "Please dig "}, *was[1:]]
    after, xml = edited(data, [{"op": "set", "id": "p0", "runs": runs}])
    now = after.model()["blocks"][0]["runs"]
    assert [(run["text"], run.get("remark")) for run in now] == [
        ("Please dig ", None), ("the bed", 0), (" deep", None),
    ]  # fmt: skip
    order = [xml.index(one) for one in ("commentRangeStart", "the bed", "commentRangeEnd", "bookmarkStart", " deep", "bookmarkEnd")]  # fmt: skip
    assert order == sorted(order)


def test_letters_that_show_nothing_by_themselves_stay() -> None:
    said = "\u3000\u3000One 12\u00a0000\u2002\u20ac, co\u00adop, \U0001f469\u200d\U0001f33e \ue004"
    data = paper(p("Before") + p("Then"))
    after, _ = edited(
        data,
        [
            {"op": "set", "id": "p0", "runs": [{"text": said + "\x00\x1b\ufffe\ud800"}]},
            {"op": "insert", "id": "n1", "after": "p1", "runs": [{"text": said}]},
        ],
    )
    assert [words(block) for block in after.model()["blocks"]] == [said, "Then", said]


def test_words_page_ends_are_forgotten_from_a_change_on() -> None:
    turn = "<w:r><w:lastRenderedPageBreak/><w:t>{0}</w:t></w:r>"
    data = paper("".join(p(runs=turn.format(one)) for one in "abc"))
    assert [block["runs"][0].get("turn") for block in Word(data).model()["blocks"]] == [True] * 3
    after, xml = edited(data, [{"op": "set", "id": "p1", "runs": [{"text": "B"}]}])
    assert [words(block) for block in after.model()["blocks"]] == ["a", "B", "c"]
    assert xml.count("lastRenderedPageBreak") == 1
    # What's put after a paragraph changes nothing of that one.
    _, xml = edited(data, [{"op": "insert", "id": "n1", "after": "p1", "runs": []}])
    assert xml.count("lastRenderedPageBreak") == 2


def test_page_ends_in_a_table_are_forgotten_when_anything_in_it_changes() -> None:
    turn = "<w:r><w:lastRenderedPageBreak/><w:t>{0}</w:t></w:r>"
    rows = "".join(
        f"<w:tr><w:tc><w:tcPr/>{p(runs=turn.format(one))}</w:tc></w:tr>" for one in "bcd"
    )
    grid = '<w:tblPr/><w:tblGrid><w:gridCol w:w="2000"/></w:tblGrid>'
    data = paper(f"{p(runs=turn.format('a'))}<w:tbl>{grid}{rows}</w:tbl>{p(runs=turn.format('e'))}")
    _, xml = edited(data, [{"op": "set", "id": "p3", "runs": [{"text": "D"}]}])
    assert xml.count("lastRenderedPageBreak") == 1
    _, xml = edited(data, [{"op": "set", "id": "p4", "runs": [{"text": "E"}]}])
    assert xml.count("lastRenderedPageBreak") == 4


def test_a_section_ends_with_the_paragraph_before_when_its_last_one_goes() -> None:
    section = '<w:sectPr><w:headerReference w:type="default" r:id="header1"/><w:pgSz w:w="15840" w:h="12240"/></w:sectPr>'
    rest = '<w:sectPr><w:footerReference w:type="default" r:id="footer1"/></w:sectPr>'
    parts = {"header1": p("Rota"), "footer1": p("Page")}
    data = paper(p("Wide") + p("More") + p("Last", section) + p("Plain") + rest, **parts)
    after, _ = edited(data, [{"op": "delete", "id": ident} for ident in ("p1", "p2")])
    model = after.model()
    assert [words(block) for block in model["blocks"]] == ["Wide", "Plain"]
    assert [one["to"] for one in model["sections"]] == [1, 2]
    assert [one["page"]["width"] for one in model["sections"]] == [792.0, 612.0]
    # With nothing left in it, it's gone, and the next one goes on with its header.
    after, _ = edited(data, [{"op": "delete", "id": ident} for ident in ("p0", "p1", "p2")])
    (only,) = after.model()["sections"]
    assert only["page"]["width"] == 612.0
    assert (only["head"]["default"], only["foot"]["default"]) == (
        "word/header1.xml",
        "word/footer1.xml",
    )
    # After a table there has to be something for it to end with.
    data = paper(table([cell("a")]) + p("Last", section) + p("Plain"))
    after, _ = edited(data, [{"op": "delete", "id": "p1"}])
    assert [block["type"] for block in after.model()["blocks"]] == ["table", "p", "p"]


def test_what_is_put_in_at_a_sections_end_belongs_to_it() -> None:
    section = '<w:sectPr><w:pgSz w:w="15840" w:h="12240"/></w:sectPr>'
    data = paper(p("Wide", '<w:jc w:val="center"/>' + section) + p("Plain"))
    ops = [
        {"op": "insert", "id": "n1", "after": "p0", "runs": [{"text": "More"}]},
        {"op": "insert", "id": "n2", "after": "n1", "runs": [{"text": "Last"}]},
    ]
    after, xml = edited(data, ops)
    model = after.model()
    assert [words(block) for block in model["blocks"]] == ["Wide", "More", "Last", "Plain"]
    assert [one["to"] for one in model["sections"]] == [3, 4]
    assert [block["align"] for block in model["blocks"]] == ["center"] * 3 + [""]
    assert xml.count("<w:pgSz") == 1
    # One that's put in before it changes nothing about that.
    after, _ = edited(data, [{"op": "insert", "id": "n1", "before": "p0", "runs": []}])
    assert [one["to"] for one in after.model()["sections"]] == [2, 3]


def test_words_beside_a_table_and_in_an_empty_document() -> None:
    grid = table([cell("a") + cell("b")])
    new: Block = {"op": "insert", "runs": [{"text": "New"}]}
    around = [
        {**new, "id": "n1", "before": "p0", "outside": 1},
        {**new, "id": "n2", "after": "p1", "outside": 1},
        {**new, "id": "n3", "after": "n2"},
    ]
    after, _ = edited(paper(grid), around)
    assert [block["type"] for block in after.model()["blocks"]] == ["p", "table", "p", "p"]
    # In a table in a table, it's as far out as it says.
    nested = table([f"<w:tc><w:tcPr/>{grid}{p('c')}</w:tc>"])
    after, _ = edited(paper(nested), [{**new, "id": "n1", "after": "p1", "outside": 1}])
    (outer,) = after.model()["blocks"]
    inside = outer["rows"][0]["cells"][0]["blocks"]
    assert [block["type"] for block in inside] == ["table", "p", "p"]
    assert words(inside[1]) == "New"
    # With nothing there at all, it's the first; what's typed after that follows.
    page = '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/></w:sectPr>'
    after, xml = edited(paper(page), [{**new, "id": "n1"}, {**new, "id": "n2", "after": "n1"}])
    assert len(after.model()["blocks"]) == 2
    assert xml.index("New") < xml.index("sectPr")


def test_rows_and_tables_go_with_all_their_words() -> None:
    data = paper(p("Before") + table([cell("a") + cell("b"), cell("c") + cell("d")]) + p("After"))
    gone = [{"op": "delete", "id": ident} for ident in ("p1", "p2")]
    after, _ = edited(data, gone)
    (_, block, _) = after.model()["blocks"]
    assert [words(one["blocks"][0]) for one in block["rows"][0]["cells"]] == ["c", "d"]
    # One cell alone is only emptied: its row still has others.
    after, _ = edited(data, gone[:1])
    assert len(after.model()["blocks"][1]["rows"]) == 2
    after, _ = edited(data, gone + [{"op": "delete", "id": ident} for ident in ("p3", "p4")])
    assert [block["type"] for block in after.model()["blocks"]] == ["p", "p"]


def test_a_cell_always_ends_with_a_paragraph() -> None:
    held = "<w:sdt><w:sdtContent>{}</w:sdtContent></w:sdt>"
    inner = table([cell("in")])

    def left(inside: str, *gone: str) -> str:
        data = paper(table([f"<w:tc><w:tcPr/>{inside}</w:tc>" + cell("beside")]))
        _, xml = edited(data, [{"op": "delete", "id": ident} for ident in gone])
        first = next(one for one in ET.fromstring(xml).iter() if one.tag.endswith("}tc"))
        return " ".join(one.tag.split("}")[1] for one in first[1:])

    assert left(p("a") + p("b"), "p0") == "p"
    assert left(p("a") + p("b"), "p0", "p1") == "p"
    # Not with a table, whatever is in that.
    assert left(p("a") + inner + p(""), "p2") == "p tbl p"
    # Nor with a control: the last of several that are in one comes out of it.
    assert left(held.format(p("a") + p("b")) + p("c"), "p2") == "sdt p"
    assert left(held.format(p("a")), "p0") == "sdt"
    # A control goes with its words.
    assert left(p("a") + held.format(p("b")) + p("c"), "p1") == "p p"
    assert left(p("a") + held.format(held.format(p("b"))), "p1") == "p"


def test_a_control_goes_around_the_words_of_a_cells_last_paragraph() -> None:
    named = (
        '<w:sdt><w:sdtPr><w:alias w:val="Title"/></w:sdtPr><w:sdtContent>{}</w:sdtContent></w:sdt>'
    )
    outer = named.replace("Title", "Cover")
    ops: list[dict[str, Any]] = [
        {"op": "set", "id": "p0", "runs": [{"text": "Garden plan", "as": "p0:0"}]},
        {"op": "delete", "id": "p1"},
    ]
    for held, names in ((named, ["Title"]), (outer.format(named), ["Cover", "Title"])):
        inside = held.format(p("Garden", '<w:jc w:val="center"/>')) + p("")
        after, xml = edited(paper(table([f"<w:tc><w:tcPr/>{inside}</w:tc>"])), ops)
        (block,) = after.model()["blocks"]
        (one,) = block["rows"][0]["cells"][0]["blocks"]
        assert words(one) == "Garden plan" and one["align"] == "center" and not one["locked"]
        # What it's called is still there, within the paragraph now.
        assert re.findall(r'w:alias w:val="(\w+)"', xml) == names
        assert re.search(r"<w:p>(<w:pPr>.*?</w:pPr>)?<w:sdt>", xml)


def test_a_row_whose_cells_go_on_below_stays() -> None:
    rows = [cell("Down", '<w:vMerge w:val="restart"/>') + cell("1"), cell("", "<w:vMerge/>") + cell("2")]  # fmt: skip
    after, _ = edited(
        paper(table(rows)), [{"op": "delete", "id": "p0"}, {"op": "delete", "id": "p1"}]
    )
    (block,) = after.model()["blocks"]
    assert len(block["rows"]) == 2 and block["rows"][0]["cells"][0]["down"] == 2
