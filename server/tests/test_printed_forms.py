"""Printed and scanned forms: their blanks are found in the picture of the page, named by the
words around them, and become fields to draft, review and fill (SPEC §F10).

Pages are invented and drawn here, as a PDF and as the picture macOS would draw of it."""

import json
import sys
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi import FastAPI
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.documents import extract, ocr
from app.forms import blanks, captions, fields, flat, photo, text, worker, written
from app.forms.service import FILL
from tests.invented_sheet import Sheet, drawing, font, intake, letter, membership
from tests.test_agent import model_calls
from tests.test_chat import chat_app, finish  # noqa: F401
from tests.test_ocr import (
    Observation,
    Picture,
    Rect,
    fake_foundation,
    fake_quartz,
    fake_vision,
)


def named(sheet: Sheet, tilt: float = 0, noise: float = 0) -> list[captions.Named]:
    """What's to be filled in on a page, as a file with text or as a scan."""
    scan = bool(tilt or noise)
    if scan:
        words = flat.recognized(sheet.seen(tilt), sheet.wide, sheet.tall)
    else:
        words = [blanks.Word(*word) for word in sheet.words]
    return captions.name(blanks.look(sheet.picture(tilt, noise), words, not scan))


def labels(sheet: Sheet, **scan: float) -> list[str]:
    return [one.label for one in named(sheet, **scan)]


INTAKE = [
    "Last name",
    "First name",
    "Date of birth",
    "Sex: Female",
    "Sex: Male",
    "Patient information: Phone",
    "Emergency contact: Name",
    "Emergency contact: Phone",
    "Do you smoke? Yes",
    "Do you smoke? No",
    "Please describe any allergies",
    "Medicine, row 1",
    "Dose, row 1",
    "How often, row 1",
    "Medicine, row 2",
    "Dose, row 2",
    "How often, row 2",
    "Date signed",
]


def test_every_blank_is_named_by_the_words_around_it() -> None:
    assert labels(membership()) == labels(membership(), tilt=0.7, noise=5) == MEMBERSHIP
    found = named(intake())
    assert [one.label for one in found] == INTAKE  # The signature is his: no field for it.
    kinds = [one.blank.kind for one in found]
    assert kinds.count("checkbox") == 4
    allergies = found[INTAKE.index("Please describe any allergies")].blank
    assert allergies.lines == 3  # Three lines for one longer text.
    assert 54 <= allergies.box[0] < 56 and 338 < allergies.box[3] <= 342


def test_a_grainy_scan_that_lies_askew_reads_the_same() -> None:
    assert labels(intake(), tilt=0.7, noise=5) == INTAKE


def test_labels_in_boxes_tables_and_choices() -> None:
    s = Sheet()
    s.text(200, 50, "Rental Application", 16, True)
    s.box(54, 70, 540, 86, 215)
    s.text(58, 81, "Applicant", 10, True)
    s.table(
        [54, 280, 410, 540],
        [86, 118, 150],
        [["Full legal name", "Date of birth", "Phone"], ["Email", "Move-in date", "Rent"]],
    )
    s.table(
        [54, 190, 540],
        [170, 188, 206],
        [["Employer", ""], ["Annual income", ""]],
    )
    x = s.text(54, 240, "Pets:")
    for word in ("None", "Dog"):
        x = s.text(s.square(x + 6, 240), 240, word) + 6
    x = s.text(s.square(x + 6, 240), 240, "Other:")
    s.line(x + 3, 242, 480)
    s.text(54, 270, "How was your visit?")
    s.text(s.ring(54, 290), 290, "Great")
    s.text(s.ring(54, 306), 306, "Could be better")
    s.box(54, 330, 540, 400)
    s.text(58, 341, "Additional comments", 8)
    s.box(54, 420, 300, 480)
    s.text(58, 431, "FOR OFFICE USE ONLY", 8)
    assert labels(s) == [
        "Full legal name",
        "Date of birth",
        "Phone",
        "Email",
        "Move-in date",
        "Rent",
        "Employer",
        "Annual income",
        "Pets: None",
        "Pets: Dog",
        "Pets: Other",
        "Pets: Other (which)",
        "How was your visit? Great",
        "How was your visit? Could be better",
        "Additional comments",  # And nothing for the office.
    ]


def test_the_heads_of_a_table_may_be_small_words_or_hard_to_read() -> None:
    s = Sheet()
    s.text(54, 60, "Time sheet", 14, True)
    s.table(
        [54, 180, 300, 420, 540],
        [80, 98, 116, 134],
        [["Day", "From", "To", "Hours"], ["", "", "", ""], ["", "", "", ""]],
    )
    heads = ["Day", "From", "To", "Hours"]
    assert labels(s) == [f"{head}, row {row}" for row in (1, 2) for head in heads]
    s.words = [word for word in s.words if word[0] != "To"]  # Too faint for a scanner.
    assert labels(s)[:4] == ["Day, row 1", "From, row 1", "Table, row 1, column 3", "Hours, row 1"]


MEMBERSHIP = [
    "Last name",
    "First name",
    "Kind: Single",
    "Kind: Family",
    "Kind: Student",
    "Have you borrowed tools here before? Yes",
    "Have you borrowed tools here before? No",
    "Tool you need, row 1",
    "From, row 1",
    "Until, row 1",
    "Tool you need, row 2",
    "From, row 2",
    "Until, row 2",
    "Date signed",
]


@pytest.mark.parametrize("lost", ["", "No", "Yes"])
def test_a_word_may_be_read_together_with_the_square_before_it(lost: str) -> None:
    """A photo's "[ ] Yes [ ] No" came back as "Yes - No", with one place for "- No"; and a word
    as short as that isn't always read at all."""
    s = membership()
    words: list[blanks.Word] = []
    for one in flat.recognized(s.seen(), s.wide, s.tall):
        if one.text in ("Single", "Family", "Yes", "No"):
            place = (one.x0 - 13, one.y0, one.x1, one.y1)
            if one.text != lost:
                words += [blanks.Word("-", *place), blanks.Word(one.text, *place)]
        else:
            words.append(one)
    found = captions.name(blanks.look(s.picture(0.0, 5), words, False))
    assert [one.label for one in found] == MEMBERSHIP


def test_blanks_in_a_sentence_one_letter_boxes_dots_and_tinted_fields() -> None:
    s = Sheet()
    x = s.text(54, 80, "I,")
    s.line(x + 2, 82, 220)
    x = s.text(224, 80, "allow my child")
    s.line(x + 3, 82, 420)
    x = s.text(54, 110, "to join the trip on the")
    s.line(x + 3, 112, x + 40)
    x = s.text(x + 44, 110, "day of")
    s.line(x + 3, 112, x + 110)
    x = s.text(54, 140, "Special wishes")
    s.dots(x + 4, 142, 480)
    s.text(54, 180, "SOCIAL SECURITY NUMBER")
    x = 54.0
    for group in (3, 2, 4):
        for _ in range(group):
            s.box(x, 188, x + 15, 206)
            x += 15
        x += 9
    s.text(54, 240, "Company")
    s.tint(54, 246, 300, 264)
    found = named(s)
    assert [one.label for one in found] == [
        "I ____ allow my child",
        "allow my child",
        "to join the trip on the",
        "join the trip on the … day of",
        "Special wishes",
        "SOCIAL SECURITY NUMBER (characters 1 to 3 of 9)",
        "SOCIAL SECURITY NUMBER (characters 4 to 5 of 9)",
        "SOCIAL SECURITY NUMBER (characters 6 to 9 of 9)",
        "Company",
    ]
    assert [one.blank.letters for one in found[5:8]] == [3, 2, 4]


def test_a_letter_a_table_of_facts_and_a_heading_ask_for_nothing() -> None:
    assert labels(letter()) == []
    s = Sheet()
    s.text(54, 60, "Shift plan", 16, True)
    s.line(54, 66, 558)
    end = s.text(54, 90, "What changed", 11, True)
    s.line(54, 92, end)  # Underlined.
    names, days = ["Avery", "Blake", "Casey", "Drew"], [1, 2, 3]
    s.table(
        [54, 150, 260, 370, 480],
        [110, 126, 142, 158, 174, 190],
        [["", "Monday", "Tuesday", "Friday"]]
        + [[n, *("9 to 5" if (i + d) % 3 else "" for d in days)] for i, n in enumerate(names)],
    )
    s.text(54, 230, "Contents")
    s.dots(110, 232, 400)
    s.text(410, 230, "12")
    assert labels(s) == []


def test_words_stand_where_the_page_draws_them(tmp_path: Path) -> None:
    writer = PdfWriter()
    page: Any = writer.add_blank_page(612, 792)
    fonts = DictionaryObject({NameObject("/F1"): font()})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fonts})
    inner = DecodedStreamObject()
    inner.set_data(b"BT /F1 10 Tf 0 0 Td (inside) Tj ET")
    inner.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Form"),
            NameObject("/Resources"): DictionaryObject({NameObject("/Font"): fonts}),
        }
    )
    page["/Resources"][NameObject("/XObject")] = DictionaryObject(
        {NameObject("/X1"): writer._add_object(inner)}
    )
    content = DecodedStreamObject()
    content.set_data(
        # One word in pieces, a kerned one, a moved line, a scaled one, one from a drawing,
        # and one standing on its side.
        b"BT /F1 10 Tf 100 700 Td (Na) Tj (me) Tj ( and) Tj [(ad) 20 (dress)] TJ "
        b"0 -20 TD (below) Tj T* (lower) Tj ET "
        b"q 2 0 0 2 50 100 cm BT /F1 10 Tf 10 10 Td (big) Tj ET Q "
        b"q 1 0 0 1 300 300 cm /X1 Do Q "
        b"BT /F1 10 Tf 0 1 -1 0 500 500 Tm (sideways) Tj ET"
    )
    page[NameObject("/Contents")] = writer._add_object(content)
    path = tmp_path / "words.pdf"
    writer.write(path)
    runs, visible = text.words(PdfReader(path).pages[0])
    assert visible
    found = {run.text: run for run in runs}
    assert set(found) == {"Name", "andaddress", "below", "lower", "big", "inside"}
    assert (found["Name"].x, found["Name"].y) == (100, 700)
    assert found["Name"].end == pytest.approx(100 + 26.68, abs=0.1)
    assert (found["below"].x, found["below"].y, found["lower"].y) == (100, 680, 660)
    assert (found["big"].x, found["big"].y, found["big"].height) == (70, 120, 20)
    assert (found["inside"].x, found["inside"].y) == (300, 300)
    # A scanner's own hidden words are told apart: the picture is read instead.
    content.set_data(b"BT /F1 10 Tf 3 Tr 100 700 Td (hidden) Tj ET")
    writer.write(tmp_path / "scan.pdf")
    assert text.words(PdfReader(tmp_path / "scan.pdf").pages[0])[1] is False


def shown(path: Path, name: str) -> bytes:
    """What a filled field draws."""
    pages: Any = PdfReader(path).pages
    for page in pages:
        for note in page["/Annots"]:
            widget = note.get_object()
            if widget["/T"] == name:
                return bytes(widget["/AP"]["/N"].get_data())
    raise AssertionError(name)


def test_the_printed_form_gets_fields_and_values_stand_on_its_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sheet = intake()
    source, target = sheet.pdf(tmp_path / "intake.pdf"), tmp_path / "with fields.pdf"
    before = source.read_bytes()
    monkeypatch.setattr(flat, "drawn", drawing(sheet))
    assert flat.prepare(source, target) == len(INTAKE)
    assert source.read_bytes() == before and oct(target.stat().st_mode & 0o777) == "0o600"
    items = fields.read_path(target)
    assert [(i.number, i.label) for i in items] == list(enumerate(INTAKE, 1))
    assert not any(i.caption for i in items)  # The label is the printed words already.
    by_label = {i.label: i for i in items}
    assert by_label["Please describe any allergies"].multiline

    filled = tmp_path / "filled.pdf"
    long = (
        "Bee stings and, since last spring, the pollen of birch trees, but nothing that I eat " * 3
    )
    values = {"Last name": "Larch (senior)", "Please describe any allergies": long}
    values |= {"Sex: Male": "yes", "Medicine, row 2": "None"}
    count = fields.fill(target, filled, {by_label[k].name: v for k, v in values.items()})
    assert count == 4
    name = shown(filled, by_label["Last name"].name)
    assert b"(Larch \\(senior\\)) Tj" in name
    lines = shown(filled, by_label["Please describe any allergies"].name)
    heights = [float(part.split()[-1]) for part in lines.split(b" Tm (")[:-1]]
    assert len(heights) == 3 and np.allclose(np.diff(heights), -20, atol=0.6)  # On the lines.
    form: Any = PdfReader(filled).root_object["/AcroForm"].get_object()
    assert form["/NeedAppearances"].value is False  # Only Aether knows where its lines are.
    found = PdfReader(filled).get_fields() or {}
    assert found[by_label["Sex: Male"].name]["/V"] == "/Yes"


def test_a_page_on_its_side_and_one_whose_points_are_pixels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sheet = intake()
    turned = PdfWriter()
    # Stored lying down, shown standing up: macOS draws it as shown.
    on_side = Sheet(792, 612)
    on_side.ops = [f"0 -1 1 0 0 {sheet.wide} cm", *sheet.ops]
    on_side.add(turned, rotate=270)
    turned.write(tmp_path / "turned.pdf")
    monkeypatch.setattr(flat, "drawn", drawing(sheet))
    target = tmp_path / "turned with fields.pdf"
    # Its text is known; where it stands is read from the page once it's upright.
    assert flat.prepare(tmp_path / "turned.pdf", target, {1: "Name: Date: Phone: Signature:"}) > 10
    page = PdfReader(target).pages[0]
    assert page.rotation == 0 and (page.mediabox.width, page.mediabox.height) == (612, 792)

    large = PdfWriter()
    Sheet(2550, 3300).add(large, scan=True)
    large.write(tmp_path / "large.pdf")
    target = tmp_path / "large with fields.pdf"
    assert flat.prepare(tmp_path / "large.pdf", target, asked=True) == len(INTAKE)
    page_: Any = PdfReader(target).pages[0]
    first = page_["/Annots"][0].get_object()["/Rect"]
    assert 3300 - 128 * 25 / 6 < float(first[1]) + 3 < 3300 - 124 * 25 / 6


def test_a_letter_stays_a_document(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    looked: list[int] = []

    def drawn(path: Path, numbers: list[int]) -> Any:
        looked.extend(numbers)
        return drawing(letter())(path, numbers)

    monkeypatch.setattr(flat, "drawn", drawn)
    source, target = letter().pdf(tmp_path / "letter.pdf"), tmp_path / "none.pdf"
    assert flat.prepare(source, target) == 0
    assert looked == [1]  # It says date, phone and amount, so it was worth a look.
    assert flat.prepare(source, target, {1: "Minutes of the garden meeting"}) == 0
    assert looked == [1]  # Nothing in these words asks for anything: not even drawn.
    assert not target.exists()


def test_a_photo_of_a_sheet_becomes_a_straight_page(tmp_path: Path) -> None:
    sheet = intake().image.convert("RGB")
    corners = [(0.14, 0.10), (0.83, 0.07), (0.95, 0.93), (0.05, 0.90)]
    size = (1200, 1500)
    # Lay the sheet on a dark table, seen at an angle: the way back is the same projection.
    at = [(x * size[0], y * size[1]) for x, y in corners]
    back = np.linalg.inv(np.array([*photo.coefficients(at, sheet.size), 1]).reshape(3, 3))
    lying = sheet.transform(
        size,
        Image.Transform.PERSPECTIVE,
        [float(v) for v in (back / back[2, 2]).flatten()[:8]],
        Image.Resampling.BICUBIC,
        fillcolor=(74, 52, 40),
    )
    lying.save(tmp_path / "photo.jpg", quality=92)
    photo.page(tmp_path / "photo.jpg", tmp_path / "page.pdf", corners)
    page = PdfReader(tmp_path / "page.pdf").pages[0]
    assert (round(page.mediabox.width), round(page.mediabox.height)) == (612, 792)
    picture: Any = page.images[0].image
    straight = picture.convert("L").resize(sheet.size)
    apart = np.abs(np.asarray(straight, int) - np.asarray(sheet.convert("L"), int))
    assert apart.mean() < 6  # As it was printed, give or take its edges.
    # Corners that can't be a sheet leave the photo as it is.
    assert not photo.usable([(0, 0), (1, 0), (1, 1), (0, 1)])  # The photo's own edges.
    assert not photo.usable([(0.1, 0.1), (0.2, 0.1), (0.2, 0.2), (0.1, 0.2)])
    assert not photo.usable([(0.1, 0.1), (0.9, 0.9), (0.9, 0.1), (0.1, 0.9)])  # Crossed.
    photo.page(tmp_path / "photo.jpg", tmp_path / "as is.pdf", None)
    assert round(PdfReader(tmp_path / "as is.pdf").pages[0].mediabox.height) == 792


def test_long_values_are_wrapped_and_made_smaller() -> None:
    def width(words: str) -> float:
        return 0.5 * len(words)

    one = written.content("Avery Larch of the garden co-op", 60, 13, width, 0, 1, False)
    assert b"/Helv 4.00 Tf" in one or b"/Helv 3.68 Tf" not in one
    boxes = written.content("80014", 75, 18, width, 5, 1, False)
    assert boxes.count(b" Tj") == 5  # A letter in each box.
    tall = written.content("word " * 60, 200, 60, width, 0, 4, False)
    assert tall.count(b" Tj") > 4
    assert "\u20ac".encode("cp1252") in written.content("\u20ac5", 60, 13, width, 0, 1, False)


@pytest.mark.parametrize(
    ("asked", "meant"),
    [
        ("Can you fill this in with my details?", True),
        ("please fill out the attached pdf for me", True),
        ("Help me complete this application form", True),
        ("What does the permission form say?", True),
        ("Summarize this article", False),
        ("Fill me in on what happened", True),  # Harmless: the tools are only offered.
        ("Translate the letter", False),
    ],
)
def test_asking_to_fill_something_in(asked: str, meant: bool) -> None:
    assert (FILL.search(asked) is not None) is meant


# In the app -------------------------------------------------------------------------------


def on_a_mac(monkeypatch: pytest.MonkeyPatch, app: FastAPI, *sheets: Sheet) -> None:
    """The workers' part that needs macOS runs here, with drawn pages in its place."""
    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "corners", lambda path: None)
    monkeypatch.setattr(flat, "drawn", drawing(*sheets))
    monkeypatch.setattr(
        ocr,
        "pdf_text",
        lambda path, numbers, deadline=None: {
            n: "\n".join(ocr.lines(sheets[n - 1].seen())) for n in numbers
        },
    )

    async def read(source: Path, suffix: str, fillable: bool = False) -> extract.Extracted:
        if suffix in extract.PHOTOS:
            return extract.Extracted("\n".join(ocr.lines(sheets[0].seen())), None, 1)
        return extract.extract(source, suffix, fillable)

    monkeypatch.setattr(app.state.documents, "extract", read)
    own = app.state.forms.run

    async def run(*args: str, longer: float = 0) -> dict[str, Any]:
        if args[0] != "find":
            return dict(await own(*args))
        return {"found": worker.find(Path(args[1]), Path(args[2]))}

    monkeypatch.setattr(app.state.forms, "run", run)


async def new_chat(client: httpx.AsyncClient, model: str = "fake-tools") -> str:
    conn = (await client.get("/api/connections")).json()[0]["id"]
    body = {"connection_id": conn, "model_id": model, "web_enabled": False}
    return str((await client.post("/api/chats", json=body)).json()["id"])


def told(runtime: FastAPI, n: int) -> str:
    """What the n-th tool said to the model."""
    said = [m for m in model_calls(runtime)[-1]["messages"] if m["role"] == "tool"]
    return str(said[n]["content"])


async def test_a_scan_is_drafted_reviewed_and_filled_like_any_form(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, runtime = chat_app
    sheet = intake()
    on_a_mac(monkeypatch, app, sheet)
    scan = sheet.pdf(tmp_path / "scan.pdf", scan=True).read_bytes()
    sent = await client.post("/api/attachments", files={"file": ("Clinic form.pdf", scan)})
    assert sent.status_code == 201, sent.text
    item = sent.json()
    assert item["document"]["form_fields"] == len(INTAKE)
    folder = app.state.config.data_dir / "attachments"
    names = sorted(p.name.removeprefix(item["id"]) for p in folder.glob(f"{item['id']}*"))
    assert names == [".original.pdf", ".pdf", ".txt"]  # As it came, and with its fields.
    assert (folder / f"{item['id']}.original.pdf").read_bytes() == scan
    # The reader opens the one that can be typed into.
    opened = await client.get(f"/api/files/content?ref=attachment:{item['id']}")
    assert opened.status_code == 200 and b"AetherFound" in opened.content

    chat = await new_chat(client)
    number = INTAKE.index("Last name") + 1
    values = [{"field": number, "value": "Larch", "source": "the user's message"}]
    script = f"#do form_fields {{}}\n#do fill_form {json.dumps({'values': values})}\n#say Done."
    response = await client.post(
        f"/api/chats/{chat}/messages",
        json={
            "content": f"Fill this in. My last name is Larch.\n{script}",
            "attachment_ids": [item["id"]],
        },
    )
    run = await finish(app, response.json())
    listed = told(runtime, 0)
    assert "18 places to fill in, which Aether found by looking at the page" in listed
    assert "places to sign are left out on purpose" in listed
    assert "7. [text] Emergency contact: Name (page 1)" in listed

    draft = (await client.get(f"/api/forms/drafts?message_id={run.message.id}")).json()[0]
    assert [(f["label"], f["value"]) for f in draft["fields"]] == [("Last name", "Larch")]
    saved = await client.post(
        f"/api/forms/drafts/{draft['id']}/save",
        json={"values": [{"name": draft["fields"][0]["name"], "value": "Larch"}]},
    )
    assert saved.json()["filled"] == 1
    copy = tmp_path / "copy.pdf"
    copy.write_bytes((await client.get(f"/api/forms/drafts/{draft['id']}/file")).content)
    assert b"(Larch) Tj" in shown(copy, draft["fields"][0]["name"])
    assert (await client.delete(f"/api/chats/{chat}")).status_code == 204
    assert not list(folder.glob(f"{item['id']}*"))


async def test_a_photo_gets_its_fields_when_he_asks(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, runtime = chat_app
    runtime.state.seeing.add("fake-tools")
    sheet = intake()
    on_a_mac(monkeypatch, app, sheet)
    sheet.image.save(tmp_path / "photo.png")
    picture = (tmp_path / "photo.png").read_bytes()
    item = (await client.post("/api/attachments", files={"file": ("IMG_0142.png", picture)})).json()
    folder = app.state.config.data_dir / "attachments"
    assert not (folder / f"{item['id']}.pdf").exists()
    chat = await new_chat(client)

    async def ask(words: str, parent: str | None = None, **more: Any) -> Any:
        body = {"content": words, "parent_id": parent, **more}
        sent = await client.post(f"/api/chats/{chat}/messages", json=body)
        assert sent.status_code == 202, sent.text
        return await finish(app, sent.json())

    first = await ask(
        "#do form_fields {}\n#say Read.\nFill in this form", attachment_ids=[item["id"]]
    )
    assert "IMG_0142.png" in told(runtime, 0) and "18 places to fill in" in told(runtime, 0)
    assert (folder / f"{item['id']}.pdf").is_file()
    # From now on it's a form of this chat: no need to ask in those words again.
    await ask("#do form_fields {}\n#say Again.\nWhat did we miss?", first.message.id)
    assert "18 places to fill in" in told(runtime, 0)


async def test_a_document_without_blanks_says_so_kindly(
    chat_app: tuple[FastAPI, httpx.AsyncClient, FastAPI],  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, client, runtime = chat_app
    on_a_mac(monkeypatch, app, letter())
    content = letter().pdf(tmp_path / "letter.pdf").read_bytes()
    item = (await client.post("/api/attachments", files={"file": ("Letter.pdf", content)})).json()
    assert item["document"]["form_fields"] == 0
    chat = await new_chat(client)
    sent = await client.post(
        f"/api/chats/{chat}/messages",
        json={
            "content": "#do form_fields {}\n#say Sorry.\nPlease fill this in",
            "attachment_ids": [item["id"]],
        },
    )
    run = await finish(app, sent.json())
    assert run.message.agent and run.message.agent.steps[0].result == "No form found"
    assert "saw no lines, boxes or fields to write in" in told(runtime, 0)


# The part that only macOS has, with stand-ins for its frameworks ------------------------------


def test_words_and_pixels_come_from_macos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    quartz, _ = fake_quartz({1: (4.0, 2.0, 0)}, {1: [], 0: []})
    rows = bytes(range(16)) + b"\xff" * 16  # Two rows of 8 pixels, each padded to 16 bytes.
    more: dict[str, object] = {
        "kCGImageAlphaNone": 0,
        "CGImageGetWidth": lambda image: 8,
        "CGImageGetHeight": lambda image: 2,
        "CGImageGetBytesPerRow": lambda image: 16,
        "CGColorSpaceCreateDeviceGray": lambda: "gray",
        "CGContextDrawImage": lambda context, rect, image: None,
        "CGBitmapContextCreate": lambda *a: "context",
        "CGBitmapContextCreateImage": lambda context: "copy",
        "CGImageGetDataProvider": lambda image: "provider",
        "CGDataProviderCopyData": lambda provider: rows,
    }
    for name, value in more.items():
        setattr(quartz, name, value)
    monkeypatch.setitem(sys.modules, "Quartz", quartz)
    pixels = ocr.gray("image")
    assert pixels.shape == (2, 8) and pixels[0].tolist() == list(range(8))
    assert pixels[1].tolist() == [255] * 8

    class Line(Observation):
        def topCandidates_(self, count: int) -> list[Any]:  # noqa: N802
            line = self

            class Candidate:
                def string(self) -> str:
                    return str(line.text)

                def boundingBoxForRange_error_(self, span: tuple[int, int], _: None) -> Any:  # noqa: N802
                    if span[0] == 5:  # One word it can't place: about where it stands.
                        raise ValueError
                    place = Rect(0.1 + span[0] / 100, 0.5, span[1] / 100, 0.02)
                    return type("Box", (), {"boundingBox": lambda self: place})(), None

            return [Candidate()]

    monkeypatch.setitem(sys.modules, "Foundation", fake_foundation())
    monkeypatch.setitem(sys.modules, "Vision", fake_vision())
    found = ocr.words(Picture([Line("Last name here", (0.1, 0.5, 0.28, 0.02))]))
    assert [word[0] for word in found] == ["Last", "name", "here"]
    assert found[0][1:] == pytest.approx((0.1, 0.48, 0.04, 0.02))
    assert found[1][1:] == pytest.approx((0.2, 0.48, 0.08, 0.02))  # Its share of the line.


def test_the_corners_of_a_sheet_come_from_macos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace as Shape

    def corner(x: float, y: float) -> Any:
        return lambda: Shape(x=x, y=y)

    sheet = Shape(
        confidence=lambda: 0.9,
        topLeft=corner(0.1, 0.9),
        topRight=corner(0.8, 0.95),
        bottomRight=corner(0.9, 0.05),
        bottomLeft=corner(0.05, 0.1),
    )
    quartz, _ = fake_quartz({}, {0: [sheet]})  # type: ignore[list-item]
    vision = fake_vision()
    vision.VNDetectDocumentSegmentationRequest = vision.VNRecognizeTextRequest  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "Quartz", quartz)
    monkeypatch.setitem(sys.modules, "Foundation", fake_foundation())
    monkeypatch.setitem(sys.modules, "Vision", vision)
    found = ocr.corners(tmp_path / "photo.jpg")
    assert (
        found and found[0] == pytest.approx((0.1, 0.1)) and found[2] == pytest.approx((0.9, 0.95))
    )
    assert ocr.corners(tmp_path / "gone.jpg") is None
    sheet.confidence = lambda: 0.2
    assert ocr.corners(tmp_path / "photo.jpg") is None
