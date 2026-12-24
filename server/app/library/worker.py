"""Bounded extraction in a supervised process; no private parser output reaches logs."""

import csv
import io
import json
import logging
import re
import sys
from dataclasses import asdict
from pathlib import Path

import trafilatura

from ..documents.extract import TEXT_LIMIT, Extracted, deck, error, pdf, word, workbook
from ..documents.kinds import MACROS
from ..errors import AppError

SLIDE = re.compile(r"(?m)^--- Slide (\d+) ---$")


def table(rows: list[list[str]]) -> str:
    """Rows as a Markdown table: each passage of a long one keeps its header row."""
    width = max((len(row) for row in rows), default=0)
    lines = []
    for row in rows:
        cells = [" ".join(cell.split()).replace("|", "\\|") for cell in row]
        lines.append("| " + " | ".join(cells + [""] * (width - len(row))) + " |")
    if len(lines) > 1:
        lines.insert(1, "|" + " --- |" * width)
    return "\n".join(lines)


def tables(text: str) -> str:
    """A workbook's sheets (tabs between the cells, documents/extract.py) as tables."""
    out: list[str] = []
    rows: list[list[str]] = []
    for line in [*text.splitlines(), ""]:
        if line.startswith(("## Sheet: ", "(Note on ", "(More rows ")) or not line.strip():
            if rows:
                out.append(table(rows))
                rows = []
            if line.strip():
                out.append(line)
        else:
            rows.append(line.split("\t"))
    return "\n\n".join(out)


def values(text: str) -> str:
    """A .csv file as a table. One that isn't a table after all stays as it is."""
    try:
        dialect = csv.Sniffer().sniff(text[:8192], ",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [row for row in csv.reader(io.StringIO(text), dialect) if any(map(str.strip, row))]
    return table(rows) if rows and len(rows[0]) > 1 else text


def extract(path: Path, suffix: str) -> Extracted:
    suffix = MACROS.get(suffix, suffix)
    try:
        if suffix == ".pdf":
            return pdf(path)
        if suffix == ".docx":
            return word(path)
        if suffix == ".xlsx":
            text = tables(workbook(path).text)[:TEXT_LIMIT]
            return Extracted(text, None, len(text))
        if suffix == ".pptx":
            slides = deck(path)
            text = SLIDE.sub(r"[Page \1]", slides.text)
            return Extracted(text, slides.pages, len(text))
        with path.open("rb") as source:
            data = source.read(TEXT_LIMIT * 4 + 1)
        if len(data) > TEXT_LIMIT * 4:
            raise error("document_too_large")
        text = data.decode("utf-8-sig")
        if suffix == ".html":
            text = trafilatura.extract(text, output_format="markdown", include_tables=True) or ""
        if suffix == ".csv":
            text = values(text)
        if len(text) > TEXT_LIMIT:
            raise error("document_too_large")
        if not text.strip():
            raise error("document_unreadable")
        return Extracted(text, None, len(text))
    except AppError:
        raise
    except Exception:
        raise error("document_unreadable") from None


def main() -> None:
    logging.disable(logging.CRITICAL)
    source, suffix, output = sys.argv[1:]
    try:
        result = asdict(extract(Path(source), suffix))
    except AppError as exc:
        result = {"error": exc.code}
    with Path(output).open("x", encoding="utf-8") as destination:
        Path(output).chmod(0o600)
        json.dump(result, destination, ensure_ascii=False)


if __name__ == "__main__":
    main()
