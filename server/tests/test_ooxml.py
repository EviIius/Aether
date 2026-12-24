"""Office files as other programs write them: locked, old, "Strict", with their own slashes and
capitals, very large, or nested very deep."""

import io
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

from app.documents.extract import extract
from app.errors import AppError
from app.files import sheet_model
from app.files.ooxml import Package
from app.files.sheet import Workbook
from app.files.word import Word
from app.office import docx, xlsx

PLOTS = "| Plot | Size |\n| --- | --- |\n| A1 | 10 |\n| B2 | 20 |\n"
Change = Callable[[str, bytes], tuple[str, bytes]]


def repacked(data: bytes, change: Change) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w") as target:
        for item in source.infolist():
            target.writestr(*change(item.filename, source.read(item)))
    return out.getvalue()


def shown(book: Workbook) -> list[str]:
    return [cell[2] for cell in book.model()["sheets"][0]["cells"] if cell[2]]


def test_locked_and_older_files_say_what_to_do(tmp_path: Path) -> None:
    older = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600
    for data, code, words in (
        (older + "EncryptedPackage".encode("utf-16-le"), "document_encrypted", "Take the password"),
        (older, "document_old", "Save it as .docx"),
        (b"PK\x03\x04 cut off", "file_damaged", "may be damaged"),
    ):
        with pytest.raises(AppError, match=words) as seen:
            Workbook(data)
        assert seen.value.code == code
        path = tmp_path / "Plots.docx"
        path.write_bytes(data)
        with pytest.raises(AppError, match=words) as seen:
            extract(path, ".docx")
        assert seen.value.code == code.replace("file_damaged", "document_unreadable")


def test_other_slashes_and_capitals() -> None:
    """As some report generators write their workbooks. Saved again, it's one any program opens."""
    odd = repacked(xlsx.build(PLOTS), lambda name, data: (name.lower().replace("/", "\\"), data))
    assert shown(Workbook(odd)) == ["Plot", "Size", "A1", "10", "B2", "20"]
    saved = Workbook(odd).apply([{"sheet": 0, "cell": "B2", "input": "15"}])
    assert "15" in shown(Workbook(saved))
    names = zipfile.ZipFile(io.BytesIO(saved)).namelist()
    assert "[Content_Types].xml" in names and not any("\\" in name for name in names)
    assert len(names) == len({name.lower() for name in names})


def test_files_saved_the_strict_way() -> None:
    def strict(name: str, data: bytes) -> tuple[str, bytes]:
        for kind in (b"spreadsheetml", b"wordprocessingml", b"officeDocument", b"drawingml"):
            data = data.replace(
                b"http://schemas.openxmlformats.org/" + kind + b"/2006/",
                b"http://purl.oclc.org/ooxml/" + kind + b"/",
            )
        # Dates are kept in words there.
        dated = b'<c r="D1" t="d"><v>2026-12-23</v></c></row>'
        return name, data.replace(b"</row>", dated, 1) if "sheet1" in name else data

    book = Workbook(repacked(xlsx.build(PLOTS), strict))
    assert shown(book) == ["Plot", "Size", "46379", "A1", "10", "B2", "20"]
    saved = book.apply([{"sheet": 0, "cell": "B2", "input": "15"}])
    assert "15" in shown(Workbook(saved))
    parts = zipfile.ZipFile(io.BytesIO(saved))
    assert not any(b"purl.oclc.org" in parts.read(name) for name in parts.namelist())
    page = Word(repacked(docx.build("# Plots\n\nTwo of them.", "Plots"), strict)).model()
    assert "Two of them." in str(page["blocks"])


def test_very_large_workbooks_open_with_what_fits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sheet_model, "MAX_CELLS", 3)
    [first] = Workbook(xlsx.build(PLOTS)).model()["sheets"]
    assert first["truncated"] and (first["rows"], first["cols"]) == (2, 2)


def test_a_cell_without_a_proper_name_is_left_out() -> None:
    odd = repacked(xlsx.build(PLOTS), lambda name, data: (name, data.replace(b'r="B2"', b'r="B"')))
    assert shown(Workbook(odd)) == ["Plot", "Size", "A1", "B2", "20"]


def test_tables_nested_too_deep_are_refused() -> None:
    data = docx.build("Here", "Plots")
    held = "<w:p/>"
    for _ in range(60):
        held = f"<w:tbl><w:tr><w:tc>{held}</w:tc></w:tr></w:tbl><w:p/>"
    deep = repacked(
        data, lambda name, xml: (name, xml.replace(b"<w:sectPr", held.encode() + b"<w:sectPr", 1))
    )
    with pytest.raises(AppError, match="go too deep"):
        Word(deep).model()


def test_parts_are_found_as_the_file_spells_them() -> None:
    package = Package(repacked(xlsx.build(PLOTS), lambda name, data: (name.upper(), data)))
    assert package.has("xl/workbook.xml") and not package.has("xl/other.xml")
    package.put("xl/workbook.xml", b"<new/>")
    package.remove("xl/styles.xml")
    assert package.read("XL/WORKBOOK.XML") == b"<new/>" and not package.has("XL/STYLES.XML")
