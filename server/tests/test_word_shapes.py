"""Paragraphs that are split, joined or given another look in the reader, and the styles and lists
its page is told of."""

# ruff: noqa: E501 - a document's XML reads best a paragraph to a line.
from __future__ import annotations

import io
import re
import zipfile
from typing import Any

import pytest

from app.errors import AppError
from app.files.word import Word

from .papers import END, START, cell, comment, p, paper, r, table

Block = dict[str, Any]
STYLES = (
    '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Georgia"/><w:sz w:val="22"/></w:rPr></w:rPrDefault></w:docDefaults>'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
    '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="BodyText"/><w:qFormat/>'
    '<w:pPr><w:keepNext/><w:pageBreakBefore/><w:spacing w:before="240"/><w:jc w:val="center"/></w:pPr><w:rPr><w:b/><w:sz w:val="32"/></w:rPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Heading1"/></w:style>'
    '<w:style w:type="paragraph" w:styleId="BodyText"><w:name w:val="Body Text"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:after="120"/></w:pPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="Step"><w:name w:val="Step"/><w:pPr><w:numPr><w:numId w:val="2"/></w:numPr></w:pPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="Ghost"><w:name w:val="Ghost"/><w:semiHidden/></w:style>'
    '<w:style w:type="character" w:styleId="Link"><w:name w:val="Hyperlink"/><w:rPr><w:color w:val="0563C1"/></w:rPr></w:style>'
)
NUMBERS = (
    '<w:abstractNum w:abstractNumId="4"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/><w:pPr><w:ind w:left="720" w:hanging="360"/></w:pPr><w:rPr><w:b/><w:color w:val="C00000"/></w:rPr></w:lvl>'
    '<w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="lowerLetter"/><w:suff w:val="space"/><w:lvlText w:val="%2)"/><w:lvlJc w:val="right"/><w:pPr><w:ind w:left="1440" w:hanging="360"/></w:pPr></w:lvl></w:abstractNum>'
    '<w:abstractNum w:abstractNumId="7"><w:lvl w:ilvl="0"><w:numFmt w:val="bullet"/><w:lvlText w:val="\uf0b7"/><w:pPr><w:ind w:left="360" w:hanging="360"/></w:pPr><w:rPr><w:rFonts w:ascii="Symbol"/></w:rPr></w:lvl></w:abstractNum>'
    '<w:num w:numId="1"><w:abstractNumId w:val="4"/></w:num><w:num w:numId="2"><w:abstractNumId w:val="7"/></w:num>'
    '<w:num w:numId="3"><w:abstractNumId w:val="4"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="5"/></w:lvlOverride></w:num>'
    '<w:num w:numId="9"><w:abstractNumId w:val="4"/></w:num>'
)
HEAD = '<w:pStyle w:val="Heading1"/>'
RED, SMALL = '<w:color w:val="FF0000"/>', '<w:sz w:val="16"/>'


def document(body: str, **parts: str) -> bytes:
    return paper(body, styles=STYLES, numbering=NUMBERS, **parts)


def edited(data: bytes, *ops: dict[str, Any]) -> tuple[list[Block], str]:
    """The paragraphs after some edits, opened anew, and the body as it's written."""
    saved = Word(data).apply(list(ops))
    xml = zipfile.ZipFile(io.BytesIO(saved)).read("word/document.xml").decode()
    return Word(saved).model()["blocks"], xml[xml.index("<w:body>") :]


def told(block: Block) -> list[tuple[Any, ...]]:
    """A paragraph's words with the colour and the size they say."""
    return [(run["text"], run.get("color"), run.get("size")) for run in block["runs"]]


def item(text: str, level: int = 0, num: int = 1) -> str:
    return p(
        text,
        f'<w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="{num}"/></w:numPr><w:ind w:left="99"/>',
    )


# What the page is told


def test_the_page_knows_the_styles_and_what_follows_them() -> None:
    model = Word(document(p("Beds", HEAD) + p("Rake", '<w:pStyle w:val="Step"/>'))).model()
    styles = {one["id"]: one for one in model["styles"]}
    # Text first, then titles and headings, also those Word has by itself, then the others and what
    # follows any of them; none that Word hides.
    usual = ["Normal", "Title", "Subtitle", "Heading1", "Heading2", "Heading3", "Quote"]
    assert list(styles) == [*usual, "ListParagraph", "Step", "BodyText"]
    assert styles["Heading1"]["next"] == "BodyText" and "next" not in styles["Step"]
    # A heading that doesn't say what follows it is followed by text.
    assert styles["Heading2"]["next"] == "Normal"
    look = styles["Heading1"]["look"]
    assert (look["heading"], look["align"], look["before"], look["fresh"]) == (
        1,
        "center",
        12.0,
        True,
    )
    assert look["look"] == {"b": True, "font": "Georgia", "size": 16.0}
    assert styles["Step"]["look"]["list"] == "2" and styles["Step"]["look"]["left"] == 18.0
    # Without any styles there's still how text looks.
    only = Word(paper(p("Beds"))).model()["styles"][0]
    assert (only["id"], only["name"], only["look"]["look"]["size"]) == ("", "Normal", 11.0)


def test_the_page_can_count_on_in_the_lists_there_are() -> None:
    model = Word(
        document(item("a") + item("b", num=3) + p("c", '<w:pStyle w:val="Step"/>'))
    ).model()
    lists, levels = model["lists"], model["levels"]
    # Not those that nothing is in. Two that count with one pattern say so.
    assert set(lists) == {"1", "2", "3"} and lists["1"]["of"] == lists["3"]["of"] == "4"
    assert lists["3"]["from"] == {"0": 5} and "from" not in lists["1"]
    first, second, *rest = levels[lists["1"]["is"]]
    assert first == {
        "kind": "decimal", "text": "%1.", "start": 1, "left": 36.0, "first": -18.0,
        "look": {"b": True, "color": "#C00000"},
    }  # fmt: skip
    assert (second["then"], second["side"]) == ("space", "right") and rest == [None] * 7
    # Bullets come as the sign that's drawn, in letters that any font has.
    assert levels[lists["2"]["is"]][0]["text"] == "•" and levels[lists["2"]["is"]][0]["look"] == {
        "font": ""
    }


def test_the_look_of_a_paragraphs_end_is_told_where_it_is_another() -> None:
    red, plain = Word(document(p("a", f"<w:rPr>{RED}</w:rPr>") + p("b"))).model()["blocks"]
    assert red["end"] == {"color": "#FF0000"} and "end" not in plain


# Words that say what they look like


def test_the_page_knows_what_letters_say_as_their_paragraph_does() -> None:
    """They go on looking so when it has another style."""
    same = '<w:color w:val="auto"/><w:position w:val="0"/><w:sz w:val="22"/><w:u w:val="none"/>'
    data = document(p(runs=r("Rake", same) + r(" and ") + r("hoe", '<w:sz w:val="28"/>')))
    (block,) = Word(data).model()["blocks"]
    assert block["runs"] == [
        {"text": "Rake", "own": ["size", "color", "raised", "u"]},
        {"text": " and "},
        {"text": "hoe", "size": 14},
    ]
    (block,), _ = edited(data, {"op": "look", "id": "p0", "look": {"style": "Heading1"}})
    first = block["runs"][0]
    assert (first["size"], first["own"]) == (11, ["color", "raised", "u"])


def test_words_look_like_those_they_were_typed_beside() -> None:
    data = document(p(runs=r("Red ", RED) + r("and plain ") + r("and small", SMALL)))
    runs = [
        {"text": "Red ", "as": "p0:0"},
        {"text": "and plain red ", "as": "p0:4"},
        {"text": "x", "as": "p0:0"},
        {"text": "and small", "as": "p0:14"},
    ]
    (block,), _ = edited(data, {"op": "set", "id": "p0", "runs": runs})
    assert told(block) == [
        ("Red ", "#FF0000", None), ("and plain red ", None, None), ("x", "#FF0000", None),
        ("and small", None, 8.0),
    ]  # fmt: skip


def test_what_letters_say_besides_their_look_stays() -> None:
    lang = '<w:lang w:val="fr-FR"/>'
    data = document(p(runs=r("Un ") + r("potager", lang) + r(" here")))
    runs = [{"text": "Un potager large here", "as": "p0:0"}]
    _, xml = edited(data, {"op": "set", "id": "p0", "runs": runs})
    assert re.search(r'<w:lang w:val="fr-FR"\s*/></w:rPr><w:t[^>]*>potager<', xml)


def test_a_paragraph_that_is_split_keeps_the_look_of_both_parts() -> None:
    data = document(p("", HEAD, r("Beds ") + r("and paths", RED)))
    blocks, _ = edited(
        data,
        {"op": "set", "id": "p0", "runs": [{"text": "Beds ", "b": True, "as": "p0:0"}]},
        {"op": "insert", "id": "n1", "after": "p0", "like": "p0",
         "runs": [{"text": "and wide paths", "b": True, "as": "p0:5"}]},
    )  # fmt: skip
    assert [told(block) for block in blocks] == [
        [("Beds ", None, None)],
        [("and wide paths", "#FF0000", None)],
    ]
    assert all((one["style"], one["fresh"]) == ("Heading1", True) for one in blocks)


def test_a_comment_goes_along_with_its_words() -> None:
    body = p(runs=r("Dig ") + START.format(0) + r("the bed") + END.format(0)) + p("Rake")
    data = document(body, comments=comment(0, "Blake", "Which one?"))
    ops = [
        {"op": "set", "id": "p0", "runs": [{"text": "Dig ", "as": "p0:0"}]},
        {
            "op": "insert",
            "id": "n1",
            "after": "p0",
            "like": "p0",
            "runs": [{"text": "the bed", "as": "p0:4"}],
        },
    ]
    blocks, xml = edited(data, *ops)
    assert [[run.get("remark") for run in block["runs"]] for block in blocks] == [
        [None],
        [0],
        [None],
    ]
    assert (
        xml.count("commentRangeStart")
        == xml.count("commentRangeEnd")
        == xml.count("commentReference")
        == 1
    )
    # So it does where they're joined to another paragraph, and theirs is no more.
    blocks, xml = edited(
        data,
        {"op": "set", "id": "p1", "runs": [{"text": "Rake "}, {"text": "the bed", "as": "p0:4"}]},
        {"op": "delete", "id": "p0"},
    )
    assert [(run["text"], run.get("remark")) for run in blocks[0]["runs"]] == [
        ("Rake ", None),
        ("the bed", 0),
    ]
    assert xml.count("commentReference") == 1


def test_what_floats_goes_along_with_its_paragraph() -> None:
    float_ = "<w:r><w:drawing><wp:anchor/></w:drawing></w:r>"
    data = document(p("Rake") + p("", "", float_) + p("", "", float_ + r("Dig")) + p("Sow"))
    gone = [{"op": "delete", "id": ident} for ident in ("p1", "p2")]
    runs = [{"text": "Rake", "as": "p0:0"}, {"text": "Dig", "as": "p2:0"}]
    _, xml = edited(data, {"op": "set", "id": "p0", "runs": runs, "holds": ["p1", "p2"]}, *gone)
    first = xml[: xml.index("</w:p>")]
    assert first.count("wp:anchor") == xml.count("wp:anchor") == 2 and "Dig" in first
    # With nobody to hold them they go with theirs.
    _, xml = edited(data, *gone)
    assert "wp:anchor" not in xml


def test_words_joined_to_a_heading_look_like_it() -> None:
    data = document(p("Beds", HEAD) + p("", "", r("four of ") + r("them", RED)))
    runs = [
        {"text": "Beds ", "b": True, "as": "p0:0"},
        {"text": "four of ", "b": True, "as": "p1:0"},
        {"text": "them", "b": True, "as": "p1:8"},
    ]
    (block,), xml = edited(
        data, {"op": "set", "id": "p0", "runs": runs}, {"op": "delete", "id": "p1"}
    )
    assert told(block) == [("Beds four of ", None, None), ("them", "#FF0000", None)]
    assert not re.search(r"<w:b[ />]", xml) and block["look"]["size"] == 16.0


def test_an_emptied_line_goes_on_looking_as_its_words_did() -> None:
    data = document(p("", "<w:rPr><w:i/></w:rPr>", r("Beds", RED + SMALL)))
    line = {"text": "", "b": True, "as": "p0:0"}
    (block,), xml = edited(data, {"op": "set", "id": "p0", "runs": [line]})
    assert block["look"] == {"b": True, "font": "Georgia", "size": 8.0, "color": "#FF0000"}
    # One that says nothing ends as it did.
    (block,), _ = edited(data, {"op": "set", "id": "p0", "runs": []})
    assert block["look"] == {"i": True, "font": "Georgia", "size": 11.0}


def test_plain_words_look_as_their_paragraph_does() -> None:
    red = f"<w:rPr>{RED}</w:rPr>"
    data = document(p("", red, r("Beds", SMALL)) + p("", red))
    plain = [{"text": "Rake", "as": "-"}]
    blocks, _ = edited(data, *({"op": "set", "id": ident, "runs": plain} for ident in ("p0", "p1")))
    # One that was empty is drawn as its end looks, and that's what they look like.
    assert [told(block) for block in blocks] == [
        [("Rake", None, None)],
        [("Rake", "#FF0000", None)],
    ]


def test_words_typed_beside_something_hidden_are_seen() -> None:
    data = paper(p("Rake") + p("", '<w:rPr><w:vanish/><w:sz w:val="24"/></w:rPr>') + p("Hoe"))
    typed = [{"text": "Spade", "as": "-"}]
    new = {"op": "insert", "id": "n1", "after": "p1", "like": "p1", "runs": typed}
    blocks, xml = edited(data, {"op": "set", "id": "p1", "runs": typed}, new)
    said = ["".join(run["text"] for run in block["runs"]) for block in blocks]
    assert said == ["Rake", "Spade", "Spade", "Hoe"] and blocks[1]["runs"][0]["size"] == 12
    # Its end isn't hidden either: Word would have the next paragraph go on behind it.
    assert "vanish" not in xml


def test_names_of_words_that_never_were_say_nothing() -> None:
    data = document(p("Beds"))
    for name in ("p0:99", "p7:0", "p0", ":", "p0:x", "", 7):
        (block,), _ = edited(data, {"op": "set", "id": "p0", "runs": [{"text": "Bed", "as": name}]})
        assert told(block) == [("Bed", None, None)]


# Other looks


def test_after_a_heading_comes_what_its_style_says() -> None:
    data = document(p("Beds", HEAD + "<w:ind w:left='500'/>", r(" here", RED)))
    new = {"op": "insert", "id": "n1", "after": "p0", "runs": [{"text": "Four of them."}]}
    (_, block), _ = edited(data, {**new, "look": {"style": "BodyText"}})
    assert (block["style"], block["left"], block["align"], block["after"]) == (
        "BodyText",
        0.0,
        "",
        6.0,
    )
    assert told(block) == [("Four of them.", None, None)]
    # Those who don't say how it looks get text, too, and not in the heading's letters.
    (_, block), _ = edited(data, new)
    assert "style" not in block and told(block) == [("Four of them.", None, None)]


def test_a_paragraph_can_have_another_style() -> None:
    data = document(
        p(
            "Beds",
            '<w:keepLines/><w:spacing w:before="900"/><w:jc w:val="right"/><w:rPr><w:sz w:val="40"/></w:rPr>',
        )
    )
    (block,), xml = edited(data, {"op": "look", "id": "p0", "look": {"style": "Heading1"}})
    # Its side stays; what else it said of itself goes.
    assert (block["style"], block["before"], block["align"], block.get("whole")) == (
        "Heading1",
        12.0,
        "right",
        None,
    )
    (block,), xml = edited(
        data, {"op": "look", "id": "p0", "look": {"style": "Normal", "align": "left"}}
    )
    assert "<w:pPr" not in xml and block["align"] == ""
    with pytest.raises(AppError):
        edited(data, {"op": "look", "id": "p0", "look": {"style": "Nowhere"}})


@pytest.mark.parametrize(
    ("props", "side", "written"),
    [
        ("", "center", 'jc w:val="center"'),
        ("", "justify", 'jc w:val="both"'),
        ('<w:jc w:val="right"/>', "left", ""),
        (HEAD, "center", ""),
        (HEAD, "left", 'jc w:val="left"'),
        ("<w:bidi/>", "left", 'jc w:val="right"'),
        ("<w:bidi/>", "center", 'jc w:val="center"'),
    ],
)
def test_a_paragraph_stands_at_the_side_that_is_seen(props: str, side: str, written: str) -> None:
    (block,), xml = edited(
        document(p("Beds", props)), {"op": "look", "id": "p0", "look": {"align": side}}
    )
    assert (block["align"] or "left") == side
    assert (
        re.findall(r"<w:jc [^/]*", xml) == ([f"<w:{written}"] if written else [])
        or f"<w:{written}" in xml
    )


def test_a_paragraph_goes_into_a_list_and_out_again() -> None:
    data = document(
        p("Rake", '<w:ind w:left="200" w:right="300" w:firstLine="80"/>') + item("Dig", 1)
    )
    look = {"op": "look", "id": "p0", "look": {"list": ["1", 1]}}
    (rake, dig), _ = edited(data, look)
    assert (rake["list"], rake["level"], rake["marker"], dig["marker"]) == ("1", 1, "a)", "b)")
    # As far in as the list says, but it keeps what it said of its right side.
    assert (rake["left"], rake["first"], rake["right"]) == (72.0, -18.0, 15.0)
    (_, dig), xml = edited(
        data, {"op": "look", "id": "p1", "look": {"list": None, "left": 72, "first": 0}}
    )
    assert "list" not in dig and (dig["left"], dig["first"], dig["marker"]) == (72.0, 0.0, "")
    assert "numPr" not in xml
    with pytest.raises(AppError):
        edited(data, {"op": "look", "id": "p0", "look": {"list": ["77", 0]}})
    with pytest.raises(AppError):
        edited(data, {"op": "look", "id": "p0", "look": {"list": ["1", 9]}})


def test_one_like_another_is_as_that_one_was_opened() -> None:
    ops: list[dict[str, Any]] = [
        {"op": "look", "id": "p0", "look": {"list": None, "left": 0, "first": 0}},
        {"op": "insert", "id": "n1", "after": "p0", "like": "p0", "runs": [{"text": "Dig"}]},
    ]
    (rake, dig), _ = edited(document(item("Rake")), *ops)
    assert (rake["marker"], dig["marker"]) == ("", "1.")


def test_a_row_stays_when_others_come_in_place_of_its_paragraphs() -> None:
    data = document(table([cell("Avery") + cell("Blake"), cell("Casey") + cell("Drew")]))
    fresh = [{"op": "insert", "id": f"n{at}", "before": f"p{at}", "runs": []} for at in (0, 1)]
    gone = [{"op": "delete", "id": f"p{at}"} for at in (0, 1)]
    (block,), _ = edited(data, *fresh, *gone)
    said = [[[told(p) for p in cell["blocks"]] for cell in row["cells"]] for row in block["rows"]]
    assert said == [[[[]], [[]]], [[[("Casey", None, None)]], [[("Drew", None, None)]]]]
    (block,), _ = edited(data, *gone)
    assert len(block["rows"]) == 1


def test_a_paragraph_leaves_the_list_of_its_style() -> None:
    data = document(p("Rake", '<w:pStyle w:val="Step"/>'))
    (block,), xml = edited(
        data, {"op": "look", "id": "p0", "look": {"list": None, "left": 0, "first": 0}}
    )
    assert (block["marker"], block["left"], block["first"]) == ("", 0.0, 0.0)
    assert 'numId w:val="0"' in xml


def test_what_a_paragraph_says_is_in_the_order_word_wants() -> None:
    data = document(
        p("Beds", '<w:keepNext/><w:spacing w:after="0"/><w:rPr/><w:sectPr/>') + p("Rake")
    )
    look = {"align": "center", "list": ["1", 0], "left": 50, "first": 7.5}
    _, xml = edited(data, {"op": "look", "id": "p0", "look": look})
    props = xml[: xml.index("</w:pPr>")]
    order = [
        props.index(f"<w:{one}")
        for one in ("keepNext", "numPr", "spacing", "ind ", "jc", "rPr", "sectPr")
    ]
    assert order == sorted(order) and 'w:left="1000"' in props and 'w:firstLine="150"' in props


def test_a_line_across_the_page_is_the_edge_of_an_empty_paragraph() -> None:
    data = document(p("Above") + p("Below"))
    new = {"op": "insert", "id": "n1", "after": "p0", "runs": []}
    (_, line, below), xml = edited(data, {**new, "look": {"rule": True}})
    assert line["lines"] == {"bottom": {"w": 0.75, "color": "#A6A6A6", "space": 1.0}}
    assert "lines" not in below
    assert xml.count("<w:pBdr>") == 1


def test_a_page_ends_in_a_paragraph() -> None:
    """The break is the last of the words before it."""
    data = document(p("Above and below"))
    rest = {"op": "insert", "id": "n1", "after": "p0", "like": "p0"}
    (above, below), xml = edited(
        data,
        {"op": "set", "id": "p0", "runs": [{"text": "Above\f", "as": "p0:0"}]},
        {**rest, "runs": [{"text": " and below", "as": "p0:5"}]},
    )
    assert [run["text"] for run in above["runs"]] == ["Above\f"]
    assert [run["text"] for run in below["runs"]] == [" and below"]
    assert xml.count('<w:br w:type="page"') == 1
