"""Reproducible invented PDF and Word fixtures, using existing pypdf and stdlib only.

The garden Word, Excel and PowerPoint files the reader opens come from Aether's own writers
and the deck the server tests build: run `python -m tests.fixtures.documents.generate` in
server/."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, IndirectObject, NameObject

ROOT = Path(__file__).parent


GUIDE = [
    ("Welcome", ["This guide is for everyone with a plot.", "Keep it in the shed."]),
    ("Beds", ["Each bed is two feet deep.", "Water it early, before the sun is on it."]),
    ("Paths", ["Keep them clear of hoses.", "Watering cans go on the shelf."]),
    ("Compost", ["Leaves and peelings, and nothing cooked.", "Turn it on Saturdays."]),
    ("Water", ["The tap is behind the shed.", "Waste no water: use the butt first."]),
    ("Tools", ["Hang up the spades after use.", "The shed is locked at dusk."]),
]


def pdf(
    target: Path,
    texts: list[str],
    password: str | None = None,
    contents: list[tuple[str, int, int]] | None = None,
) -> None:
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    ref = writer._add_object(font)
    for text in texts:
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): ref})}
        )
        stream = DecodedStreamObject()
        lines = [f"({line}) Tj 0 -24 Td" for line in text.split("\n")]
        if len(lines) == 1:
            lines = [f"({text}) Tj"]
        words = " ".join(lines)
        stream.set_data(f"BT /F1 12 Tf 50 700 Td {words} ET".encode() if text else b"")
        page[NameObject("/Contents")] = writer._add_object(stream)
    above: dict[int, IndirectObject] = {}
    for title, number, level in contents or []:
        above[level] = writer.add_outline_item(
            title=title, page_number=number, parent=above.get(level - 1)
        )
    if password:
        writer.encrypt(password)
    with target.open("wb") as handle:
        writer.write(handle)


def main() -> None:
    pdf(
        ROOT / "two-pages.pdf",
        [
            "Invented silver orchard report. The violet lantern glows.",
            "Invented second page. The copper meadow blooms.",
        ],
    )
    pdf(ROOT / "large-text.pdf", ["Invented violet garden. " * 2800])
    # Its paths are a part of its beds.
    pdf(
        ROOT / "guide.pdf",
        ["\n".join([title, *lines]) for title, lines in GUIDE],
        contents=[(title, at, int(title == "Paths")) for at, (title, _) in enumerate(GUIDE)],
    )
    pdf(ROOT / "scanned.pdf", [""])
    pdf(ROOT / "encrypted.pdf", ["Invented locked garden report."], "synthetic")
    (ROOT / "damaged.pdf").write_bytes((ROOT / "two-pages.pdf").read_bytes()[:80])
    xml = """<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
<w:p><w:r><w:t>Invented orchard ledger</w:t></w:r>
<w:del><w:r><w:delText>Deleted secret</w:delText></w:r></w:del></w:p>
<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Lantern</w:t></w:r></w:p>
<w:del><w:p><w:r><w:t>Discarded</w:t></w:r></w:p></w:del></w:tc><w:tc><w:p><w:r><w:t>Meadow</w:t></w:r></w:p></w:tc></w:tr><w:tr><w:tc><w:p><w:r><w:t>Violet</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Copper</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
<w:p><w:r><w:t>Invented final paragraph.</w:t><w:tab/><w:t>Fin.</w:t>
<w:br/><w:t>End.</w:t></w:r></w:p></w:body></w:document>"""
    with ZipFile(ROOT / "table.docx", "w", compression=ZIP_DEFLATED) as archive:
        for name, value in [
            ("word/document.xml", xml),
            ("word/header1.xml", "<ignored>Invented header</ignored>"),
            ("word/comments.xml", "<ignored>Invented comment</ignored>"),
        ]:
            info = ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            archive.writestr(info, value)
    office()


def office() -> None:
    from datetime import UTC, datetime

    from app.office import docx, xlsx
    from tests.decks import beds, season, steps, talk
    from tests.papers import handbook, letter, plan, rota, visits
    from tests.test_files import NOTES, deck

    moment = datetime(2026, 1, 1, tzinfo=UTC)
    (ROOT / "garden.docx").write_bytes(docx.build(NOTES, "Garden plot plan", moment))
    (ROOT / "garden.xlsx").write_bytes(xlsx.build(NOTES, "Garden", moment))
    (ROOT / "garden.pptx").write_bytes(deck())
    (ROOT / "season.pptx").write_bytes(season())
    (ROOT / "steps.pptx").write_bytes(steps())
    (ROOT / "talk.pptx").write_bytes(talk())
    (ROOT / "beds.pptx").write_bytes(beds())
    (ROOT / "handbook.docx").write_bytes(handbook())
    (ROOT / "plan.docx").write_bytes(plan())
    (ROOT / "letter.docx").write_bytes(letter())
    (ROOT / "rota.docx").write_bytes(rota())
    (ROOT / "visits.docx").write_bytes(visits())


if __name__ == "__main__":
    main()
