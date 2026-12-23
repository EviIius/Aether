"""Drafted flows: the ```flow lines the model writes, read the same here as in the web app
(web/src/lib/flows.fixtures.json is shared), laid out without overlaps, and drawn as Word
shapes."""

import io
import json
import re
import zipfile
from dataclasses import asdict
from pathlib import Path

import pytest

from app.office import docx, figures, flows

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = json.loads((ROOT / "web/src/lib/flows.fixtures.json").read_text())


@pytest.mark.parametrize("case", FIXTURES, ids=[case["name"] for case in FIXTURES])
def test_flows_read_the_same_as_in_the_web_app(case: dict[str, object]) -> None:
    flow = flows.parse(str(case["source"]))
    assert (asdict(flow) if flow else None) == case["expect"]


def test_the_words_in_a_box_start_with_a_capital() -> None:
    assert (
        flows.sentence("keys if ready, build first if not") == "Keys if ready, build first if not"
    )
    assert flows.sentence("iPhone photos go up") == "iPhone photos go up"  # A name stays.
    assert (flows.sentence("2.1 unopened"), flows.sentence("")) == ("2.1 unopened", "")


def test_a_figure_without_a_caption_is_named_from_its_content() -> None:
    def named(source: str) -> str:
        flow = flows.parse(source)
        assert flow is not None
        return flows.default_caption(flow)

    assert named("- Plan: a\n- Do: b") == "Plan → Do"
    assert named("Before:\n- a\nAfter:\n- b") == "Before and After"
    assert named("- 2025 | a\n- 2027 | b") == "2025 to 2027"
    assert named("top: Committee\nA:\n- x") == "Committee"
    assert named("center: The sheet\n- x") == "The sheet"
    assert named("caption: Figure 3. Given\n- x") == "Given"
    assert named("- just text") == "just text"


def test_limits_keep_a_flow_drawable() -> None:
    many = "\n".join(f"- Step {n}: something happens" for n in range(30))
    flow = flows.parse("type: steps\n" + many)
    assert flow is not None and len(flow.items) == flows.ITEM_LIMIT
    long = flows.parse("- " + "word " * 200)
    assert long is not None and len(long.items[0].text) <= flows.TEXT_LIMIT
    assert long.items[0].text.endswith("…")
    sections = flows.parse("\n".join(f"Row {n}:\n- item" for n in range(20)))
    assert sections is not None and len(sections.sections) == flows.SECTION_LIMIT
    notes = flows.parse("- a\n" + "\n".join(f"note: n{n}" for n in range(9)))
    assert notes is not None and len(notes.notes) == 4


def boxes(parts: list[flows.Part]) -> list[flows.Part]:
    return [p for p in parts if p.shape in ("box", "chip")]


@pytest.mark.parametrize("case", [c for c in FIXTURES if c["expect"]], ids=lambda c: c["name"])
def test_every_kind_fits_the_page_without_overlaps(case: dict[str, object]) -> None:
    flow = flows.parse(str(case["source"]))
    assert flow is not None
    parts, height = flows.layout(flow)
    assert height > 0 and parts
    for part in parts:
        left, right = sorted((part.x, part.x + part.w))
        top, bottom = sorted((part.y, part.y + part.h))
        assert -0.5 <= left and right <= flows.WIDTH + 0.5, part
        assert -0.5 <= top and bottom <= height + 0.5, part
    drawn = boxes(parts)
    for i, a in enumerate(drawn):
        for b in drawn[i + 1 :]:
            overlap_x = min(a.x + a.w, b.x + b.w) - max(a.x, b.x)
            overlap_y = min(a.y + a.h, b.y + b.h) - max(a.y, b.y)
            assert overlap_x <= 0.5 or overlap_y <= 0.5, (a, b)


def test_a_long_process_snakes_onto_more_rows() -> None:
    flow = flows.parse("\n".join(f"- Step {n}" for n in range(8)))
    assert flow is not None
    parts, _ = flows.layout(flow)
    rows = sorted({round(p.y) for p in boxes(parts)})
    assert len(rows) == 2
    # The second row runs right to left, so its first step sits under the first row's last.
    first_row = [p for p in boxes(parts) if round(p.y) == rows[0]]
    second_row = [p for p in boxes(parts) if round(p.y) == rows[1]]
    assert max(p.x for p in first_row) == max(p.x for p in second_row)
    down = [p for p in parts if p.shape == "arrow" and p.w == 0 and p.h > 0]
    assert len(down) == 1


def word(markdown: str) -> str:
    with zipfile.ZipFile(io.BytesIO(docx.build(markdown))) as archive:
        return archive.read("word/document.xml").decode()


TWO_FLOWS = (
    "# Plan\n\n```flow\ntitle: How it runs\ncaption: Intake to filing\n- Intake: arrives\n"
    "- Review (green): checked\n```\n\n```flow\n- Only one: step\n  - a point\n```\n"
)


def test_a_flow_in_word_is_a_picture_in_the_template_style_with_a_numbered_caption() -> None:
    data = docx.build(TWO_FLOWS)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        xml = archive.read("word/document.xml").decode()
        rels = archive.read("word/_rels/document.xml.rels").decode()
        types = archive.read("[Content_Types].xml").decode()
        pictures = [archive.read(f"word/media/figure{n}.png") for n in (1, 2)]
        stored = {info.filename: info.compress_type for info in archive.infolist()}
    assert xml.count("<pic:pic") == 2 and "<wpg:wgp>" not in xml
    assert 'r:embed="rIdFig1"' in xml and 'Target="media/figure2.png"' in rels
    assert '<Default Extension="png" ContentType="image/png"/>' in types
    assert all(p.startswith(b"\x89PNG") for p in pictures)
    assert stored["word/media/figure1.png"] == zipfile.ZIP_STORED  # Already compressed.
    assert "Figure 1. Intake to filing" in xml
    assert "Figure 2. Only one" in xml  # No title or caption: named from its content.
    # The title is drawn inside the picture, as in the template, not above it.
    assert '<w:pStyle w:val="FigureTitle"/>' not in xml
    assert 'descr="Figure 1. How it runs. arrives; checked"' in xml
    assert 'cx="5943600"' in xml  # 6.5 inches across.
    ids = re.findall(r'(?:pic:cNvPr|wp:docPr) id="(\d+)"', xml)
    assert len(set(ids)) == 2  # One id per picture, shared by its frame and picture.


def test_a_flow_falls_back_to_word_shapes_when_it_cant_be_drawn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(figures, "png", lambda flow: None)
    data = docx.build(TWO_FLOWS)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        xml = archive.read("word/document.xml").decode()
        names = archive.namelist()
    assert xml.count("<wpg:wgp>") == 2 and "<pic:pic" not in xml
    assert not any(name.startswith("word/media/") for name in names)
    assert '<w:pStyle w:val="FigureTitle"/>' in xml  # Title and caption differ.
    assert 'prst="roundRect"' in xml and "triangle" in xml
    assert "• A point" in xml  # Points are listed in the box.
    assert 'descr="Figure 1. How it runs. arrives; checked"' in xml
    ids = re.findall(r'(?:wps:cNvPr|wp:docPr) id="(\d+)"', xml)
    assert len(ids) == len(set(ids))  # Unique drawing ids.


def test_figures_fit_their_words_and_never_stop_a_document(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for case in FIXTURES:
        flow = flows.parse(case["source"])
        if flow is None:
            continue
        pen = figures.Pen()
        sheet = figures.layout(flow, pen)
        assert 0.5 < sheet.height < 30
        for thing in sheet.things:
            if isinstance(thing, figures.Box):
                assert 0 <= thing.x and thing.x + thing.w <= figures.WIDTH + 1e-6
                assert 0 <= thing.y and thing.y + thing.h <= sheet.height + 1e-6
            if isinstance(thing, figures.Words) and thing.align == "left":
                widest = max(pen.width(line, thing.size, thing.bold) for line in thing.lines)
                assert thing.x + widest <= figures.WIDTH - 0.1  # No words run off the page.
    flow = flows.parse("- A: one\n- B: two")
    assert flow is not None
    data, height = figures.png(flow) or (b"", 0.0)
    assert data.startswith(b"\x89PNG") and 0.5 < height < 3
    assert b"Matplotlib" not in data  # No software stamp in the file.

    def broken(*args: object) -> None:
        raise RuntimeError("no fonts")

    monkeypatch.setattr(figures, "layout", broken)
    assert figures.png(flow) is not None  # One that's drawn already stays ready.
    figures.DRAWN.clear()
    assert figures.png(flow) is None  # The document draws shapes instead.


def test_an_unreadable_flow_stays_as_code() -> None:
    xml = word("```flow\ntitle: nothing here\n```\n")
    assert "<wpg:wgp>" not in xml
    assert '<w:pStyle w:val="Code"/>' in xml


def test_notes_open_with_meeting_notes_and_their_own_title() -> None:
    markdown = (
        "# Synthetic sync 3: Who Buys the Seeds\n\n"
        "| Item | Detail |\n|---|---|\n| Meeting date | Sunday, December 6, 2026, 9 AM |\n\n"
        "> [!NOTE] Note on the transcript\n> No speaker labels.\n\n"
        "> [!CAUTION] Internal only\n> Includes an invented budget.\n\n"
        "## 1. Summary\n\n1. **One.** Two.\n\n"
        "## 2. How to buy seeds\n\n### 2.1 The steps\n\n"
        "| Step | Who has it |\n|---|---|\n| Count | Casey |\n| Order | Drew |\n\n"
        "## 3. Action items\n\n| Action | Owner |\n|---|---|\n| Call the shop | Avery |\n"
    )
    data = docx.build(markdown, notes=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        xml = archive.read("word/document.xml").decode()
        foot = archive.read("word/footer1.xml").decode()
        styles = archive.read("word/styles.xml").decode()
    assert '<w:pStyle w:val="Title"/></w:pPr><w:r><w:t xml:space="preserve">Meeting Notes' in xml
    assert '<w:pStyle w:val="Subtitle"/>' in xml and "Synthetic sync 3: Who Buys the Seeds" in xml
    # "##" sections are Heading 1 and "###" Heading 2.
    assert '<w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t xml:space="preserve">1. Summary' in xml
    assert '<w:pStyle w:val="Heading2"/></w:pPr><w:r><w:t xml:space="preserve">2.1 The' in xml
    assert 'w:fill="FFF2CC"' in xml and 'w:color="BF8F00"' in xml  # The amber note.
    assert 'w:fill="FBE4E4"' in xml  # The red caution.
    assert 'w:fill="1F3864"' in xml and xml.count(f'w:fill="{docx.TINT}"') == 2 * 1
    # What a row is about is bold; an action is a sentence, so it isn't.
    bold = r"<w:b/><w:bCs/></w:rPr><w:t[^>]*>"
    for word in ("Meeting date", "Count"):
        assert re.search(bold + word, xml), word
    assert not re.search(bold + "Call the shop", xml)
    assert "Synthetic sync 3 (December 6, 2026) • Page " in foot
    assert "PAGE" in foot and '<w:rFonts w:ascii="Calibri"' in styles
    # Notes on an article have no meeting.
    article = zipfile.ZipFile(io.BytesIO(docx.build("# Seeds\n\nText.\n", notes=True)))
    assert ">Notes</w:t>" in article.read("word/document.xml").decode()


def test_answers_keep_their_own_title_and_a_plain_footer() -> None:
    data = docx.build("# Garden budget\n\n## Costs\n\ntext\n")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        xml = archive.read("word/document.xml").decode()
        foot = archive.read("word/footer1.xml").decode()
    assert "Meeting Notes" not in xml
    assert '<w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t xml:space="preserve">Costs' in xml
    assert "Garden budget • Page " in foot
