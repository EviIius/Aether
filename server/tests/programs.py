"""Small stand-ins for PhotoCraft and PdfCraft without a window, for the tests: GitHub's machines
don't get the real ones. Each does the few commands Aether asks for, as plainly as it can, and
answers and refuses as the real one does. `leaf` makes the PDFs they work on.

The same tests run with the real programs where `CRAFT_PROGRAMS` names the folder that `make craft`
filled: that's how these were checked against them."""

from __future__ import annotations

import io
import sys
from pathlib import Path

from app.craft.apps import pinned

STANDS = Path(__file__).parent / "fixtures/programs"


def put_programs(home: Path) -> Path:
    """Into the editors' folder, at the pinned versions."""
    for ident in ("photocraft", "pdfcraft"):
        folder = home / ident / pinned()[ident].version / "tool"
        folder.mkdir(parents=True)
        program = folder / f"{ident}-cli"
        program.write_text(f"#!{sys.executable}\n" + (STANDS / f"{ident}.py").read_text())
        program.chmod(0o755)
    return home


def leaf(*pages: list[str], size: tuple[int, int] = (612, 792)) -> bytes:
    """A PDF with these lines on its pages, written plainly."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", ""]
    objects.append(
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    )
    kids = []
    for lines in pages:
        said = [
            f"BT /F1 16 Tf 72 {size[1] - 90 - 30 * n} Td ({line}) Tj ET"
            for n, line in enumerate(lines)
        ]
        stream = "\n".join(said)
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {size[0]} {size[1]}] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {len(objects)} 0 R >>"
        )
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(kids)}] >>"
    out, places = io.BytesIO(), []
    out.write(b"%PDF-1.7\n")
    for n, held in enumerate(objects, 1):
        places.append(out.tell())
        out.write(f"{n} 0 obj\n{held}\nendobj\n".encode("latin-1"))
    start = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    out.writelines(f"{place:010} 00000 n \n".encode() for place in places)
    end = f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n"
    out.write(end.encode())
    return out.getvalue()
