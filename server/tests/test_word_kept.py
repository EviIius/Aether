"""What stands among the words of a Word document and can't be typed in: pictures, signs of notes,
fields, equations, tracked changes. Words can be typed beside it, and it stays as it was in the
file, wherever its paragraph is parted or joined to another."""

# ruff: noqa: E501 - a document's XML reads best a paragraph to a line.
from __future__ import annotations

import io
import re
import zipfile
from typing import Any

import pytest

from app.edits.lines import listing
from app.errors import AppError
from app.files.word import Word
from app.files.word_pieces import KEPT

from .papers import box, p, paper, r

Block = dict[str, Any]
Op = dict[str, Any]
BY = 'w:id="1" w:author="Casey" w:date="2026-11-04T10:00:00Z"'
NOTE = (
    '<w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:footnoteReference w:id="{0}"/></w:r>'
)
NOTES = "".join(
    f'<w:footnote w:id="{n}"><w:p>{r(text)}</w:p></w:footnote>'
    for n, text in ((2, "Peat"), (3, "Loam"))
)
PICTURE = (
    '<w:drawing><wp:inline><wp:extent cx="914400" cy="457200"/><wp:docPr id="4" name="Bed"/>'
    '<a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp>'
    '<wps:spPr><a:prstGeom prst="rect"/></wps:spPr><wps:bodyPr/></wps:wsp></a:graphicData></a:graphic></wp:inline></w:drawing>'
)
EQUATION = "<m:oMath><m:r><m:t>x=1</m:t></m:r></m:oMath>"


def turn(kind: str) -> str:
    return f'<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>'


FIELD = (
    turn("begin") + '<w:r><w:instrText xml:space="preserve"> REF bed </w:instrText></w:r>'
    + turn("separate") + r("Bed ", "<w:b/>") + r("4") + turn("end")
)  # fmt: skip


def runs_of(block: Block) -> list[tuple[str, str]]:
    """What a page has of a paragraph: its words, and what's seen of what's kept."""
    return [
        (KEPT if "kept" in run else run["text"], "".join(one.get("text", "[]") for one in run.get("held", ())))
        for run in block["runs"]
    ]  # fmt: skip


def tidy(xml: str) -> str:
    """Written one way, whoever wrote it."""
    return re.sub(r"<([\w:]+)([^<>]*?)\s*></\1>", r"<\1\2/>", xml).replace(" />", "/>")


def saved(data: bytes, *ops: Op) -> tuple[list[Block], str]:
    out = Word(data).apply(list(ops))
    xml = zipfile.ZipFile(io.BytesIO(out)).read("word/document.xml").decode()
    return Word(out).model()["blocks"], tidy(xml)


def write(ident: str, *runs: str | tuple[str, str], **more: Any) -> Op:
    """Words into a paragraph: plain ones, some like a letter there was, or what's kept."""
    made: list[dict[str, Any]] = []
    for run in runs:
        if isinstance(run, tuple):
            made.append({"text": run[0], "as": run[1]})
        else:
            made.append({"text": KEPT, "kept": run} if "#" in run else {"text": run, "as": "-"})
    return {"op": "set", "id": ident, "runs": made, **more}


@pytest.mark.parametrize(
    ("held", "seen"),
    [
        (NOTE.format(2), "1"),
        (FIELD, "Bed 4"),
        (f'<w:fldSimple w:instr=" PAGE ">{r("7")}</w:fldSimple>', "7"),
        (f"<w:r>{PICTURE}</w:r>", "[]"),
        (EQUATION, "x=1"),
        (f"<w:ins {BY}>{r('new')}</w:ins>", "new"),
        (f"<w:del {BY}><w:r><w:delText>old</w:delText></w:r></w:del>", "old"),
        ('<w:r><w:sym w:font="Wingdings" w:char="F0FC"/></w:r>', "✔"),
        (r("\uf0fc", '<w:rFonts w:ascii="Wingdings" w:hAnsi="Wingdings"/>'), "✔"),
        (r("secret", "<w:vanish/>"), ""),
        ('<w:sdt><w:sdtPr><w:dropDownList/></w:sdtPr><w:sdtContent><w:r><w:t>North</w:t></w:r></w:sdtContent></w:sdt>', "North"),
    ],
)  # fmt: skip
def test_words_can_be_typed_beside_what_is_kept(held: str, seen: str) -> None:
    data = paper(p("Rake ", runs=held + r(" hoe")) + p("Spade"), footnotes=NOTES)
    before = Word(data).model()["blocks"][0]
    assert not before["locked"] and runs_of(before) == [("Rake ", ""), (KEPT, seen), (" hoe", "")]
    assert before["runs"][1]["kept"] == "p0#0"
    # Typed on both sides of it, it's in the file as it was.
    typed = write("p0", ("The rake ", "p0:0"), "p0#0", (" and a hoe", "p0:6"))
    blocks, xml = saved(data, typed)
    assert runs_of(blocks[0]) == [("The rake ", ""), (KEPT, seen), (" and a hoe", "")]
    assert tidy(held) in xml
    # It goes along to another paragraph.
    parted = [write("p0", ("Rake ", "p0:0")), write("p1", "p0#0", ("Spade", "p1:0"))]
    blocks, xml = saved(data, *parted)
    assert [runs_of(block) for block in blocks] == [[("Rake ", "")], [(KEPT, seen), ("Spade", "")]]
    # And it's gone when the page has it no more.
    blocks, xml = saved(data, write("p0", ("Rake hoe", "p0:0")))
    assert runs_of(blocks[0]) == [("Rake hoe", "")] and tidy(held) not in xml


def test_a_run_with_words_and_a_picture_is_taken_apart() -> None:
    look = '<w:rPr><w:b/><w:sz w:val="40"/></w:rPr>'
    run = f"<w:r>{look}<w:t>Bed</w:t>{PICTURE}<w:tab/><w:t>four</w:t></w:r>"
    data = paper(p(runs=run))
    (block,) = Word(data).model()["blocks"]
    assert runs_of(block) == [("Bed", ""), (KEPT, "[]"), ("\tfour", "")]
    (block,), xml = saved(data, write("p0", ("Beds", "p0:0"), "p0#0", ("\tfour", "p0:4")))
    assert runs_of(block) == [("Beds", ""), (KEPT, "[]"), ("\tfour", "")]
    assert block["runs"][2]["size"] == 20 and xml.count("<w:drawing>") == 1


def test_words_beside_a_picture_alone_look_as_its_paragraph_ends() -> None:
    """As in a paragraph without anything in it: that's how high its line is."""
    end = '<w:rPr><w:b/><w:sz w:val="40"/></w:rPr>'
    small = f'<w:r><w:rPr><w:sz w:val="16"/></w:rPr>{PICTURE}</w:r>'
    for held in (small, r("secret", "<w:vanish/>")):
        data = paper(p(props=end, runs=held))
        (block,) = Word(data).model()["blocks"]
        assert block["look"]["size"] == 20 and block["look"]["b"]
        typed = {"text": "Bed ", "b": True, "as": "-"}
        op = {"op": "set", "id": "p0", "runs": [typed, {"text": KEPT, "kept": "p0#0"}]}
        (block,), _ = saved(data, op)
        assert (block["runs"][0]["b"], block["runs"][0]["size"]) == (True, 20)
    # Not beside the sign of a note: that has a look of its own.
    data = paper(p(props=end, runs=NOTE.format(2)), footnotes=NOTES)
    (block,), _ = saved(data, write("p0", "Bed ", "p0#0"))
    assert "size" not in block["runs"][0]


def test_what_floats_still_hangs_from_its_paragraph() -> None:
    data = paper(p("Peat", runs=box("Bring gloves") + NOTE.format(2)), footnotes=NOTES)
    (block,), xml = saved(data, write("p0", ("Loam", "p0:0"), "p0#0"))
    assert runs_of(block) == [("Loam", ""), (KEPT, "1")] and len(block["things"]) == 1
    # A text box with a field in it is no field of the paragraph.
    held = p(
        "Peat", runs=box("Page").replace("</w:p></w:txbxContent>", FIELD + "</w:p></w:txbxContent>")
    )
    (block,) = Word(paper(held)).model()["blocks"]
    assert not block["locked"] and len(block["things"]) == 1


def test_notes_are_counted_where_their_signs_stand() -> None:
    data = paper(p("Peat", runs=NOTE.format(2)) + p("Loam", runs=NOTE.format(3)), footnotes=NOTES)
    ops = [write("p0", ("Peat", "p0:0"), "p1#0"), write("p1", ("Loam", "p1:0"), "p0#0")]
    out = Word(Word(data).apply(ops)).model()
    texts = ["".join(run["text"] for run in note["blocks"][0]["runs"]) for note in out["notes"]]
    assert texts == ["Loam", "Peat"]


def test_a_field_that_goes_on_in_other_paragraphs_is_left_alone() -> None:
    """As a table of contents: its lines are Word's to make."""
    begin = turn("begin") + "<w:r><w:instrText> TOC </w:instrText></w:r>" + turn("separate")
    data = paper(
        p(runs=begin + r("Beds")) + p("Paths") + p("Shed", runs=turn("end")) + p("After", runs=FIELD)
        + p(runs=turn("begin")) + p("Last")
    )  # fmt: skip
    model = Word(data).model()
    assert [block["locked"] for block in model["blocks"]] == [True, True, True, False, True, False]
    with pytest.raises(AppError, match="can't be edited"):
        Word(data).apply([write("p1", "x")])


def test_words_stay_in_the_control_they_are_typed_in() -> None:
    control = '<w:sdt><w:sdtPr><w:alias w:val="Name"/><w:id w:val="7"/><w:showingPlcHdr/></w:sdtPr><w:sdtContent>{}</w:sdtContent></w:sdt>'
    data = paper(p("For ", runs=control.format(r("your name")) + r(".")))
    (block,) = Word(data).model()["blocks"]
    assert not block["locked"] and runs_of(block) == [("For your name.", "")]
    # Something else changes: it still asks.
    _, xml = saved(data, write("p0", ("Made for ", "p0:0"), ("your name", "p0:4"), (".", "p0:13")))
    assert re.search(
        r"<w:showingPlcHdr\s*/></w:sdtPr><w:sdtContent>.*your name.*</w:sdtContent></w:sdt>", xml
    )
    # It's answered.
    _, xml = saved(data, write("p0", ("For ", "p0:0"), ("Avery", "p0:4"), (".", "p0:13")))
    inside = re.search(r"<w:sdtContent>(.*)</w:sdtContent>", xml)
    assert inside and "Avery" in inside[1] and "." not in re.sub("<.*?>", "", inside[1])
    assert "showingPlcHdr" not in xml and 'w:val="Name"' in xml
    # Its words parted, there are two of them, and one of the name.
    parted = [
        write("p0", ("For your", "p0:0")),
        {**write("n1", (" name.", "p0:8")), "op": "insert", "after": "p0", "like": "p0"},
    ]
    _, xml = saved(data, *parted)
    assert xml.count("<w:sdt>") == 2 and xml.count('<w:id w:val="7"') == 1


def test_words_stay_in_tags_and_links() -> None:
    tag = f'<w:smartTag w:element="place"><w:smartTagPr><w:attr w:name="a" w:val="b"/></w:smartTagPr>{r("Alder Street")}</w:smartTag>'
    link = f'<w:hyperlink w:anchor="shed" w:tooltip="The shed">{r("the shed")}{FIELD}</w:hyperlink>'
    data = paper(p("At ", runs=tag + r(" by ") + link))
    (block,) = Word(data).model()["blocks"]
    assert runs_of(block) == [("At Alder Street by ", ""), ("the shed", ""), (KEPT, "Bed 4")]
    assert [run.get("anchor") for run in block["runs"]] == [None, "shed", "shed"]
    runs = [
        {"text": "At Alder Street, by ", "as": "p0:0"},
        {"text": "the old shed", "as": "p0:19", "anchor": "shed"},
        {"text": KEPT, "kept": "p0#0", "anchor": "shed"},
    ]
    (block,), xml = saved(data, {"op": "set", "id": "p0", "runs": runs})
    assert runs_of(block) == [("At Alder Street, by ", ""), ("the old shed", ""), (KEPT, "Bed 4")]
    assert re.search(r"<w:smartTag [^>]*><w:smartTagPr>.*?</w:smartTagPr>.*Alder Street", xml)
    assert xml.count("<w:hyperlink ") == 1 and 'w:tooltip="The shed"' in xml


def test_what_is_kept_is_there_once_and_by_its_own_name() -> None:
    data = paper(p("Peat", runs=NOTE.format(2)), footnotes=NOTES)
    (block,), xml = saved(data, write("p0", "p0#0", ("Peat", "p0:0"), "p0#0"))
    assert runs_of(block) == [(KEPT, "1"), ("Peat", "")] and xml.count("footnoteReference") == 1
    for name in ("p0#1", "p9#0", "p0#x"):
        with pytest.raises(AppError, match="changed since"):
            Word(data).apply([write("p0", name)])


def test_a_model_leaves_such_paragraphs_to_him() -> None:
    lines = listing(Word(paper(p("Peat ", runs=FIELD) + p("Loam"))).model()).lines
    assert [(line.text, line.locked) for line in lines] == [("Peat Bed 4", True), ("Loam", False)]
