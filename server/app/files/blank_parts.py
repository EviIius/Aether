"""What the new files of Aether's Files are put together from: parts in a zip archive, what leads
from one to the other, and what they are."""

# ruff: noqa: E501 - XML parts read better whole.
from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime
from xml.sax.saxutils import escape

STAMP = (2026, 1, 1, 0, 0, 0)
PKG = "http://schemas.openxmlformats.org/package/2006"
DOC = "http://schemas.openxmlformats.org/officeDocument/2006"
R = f"{DOC}/relationships"
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'


def zipped(parts: dict[str, str]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in parts.items():
            info = zipfile.ZipInfo(name, STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, HEAD + text)
    return out.getvalue()


def rels(*items: tuple[str, str, str]) -> str:
    body = "".join(
        f'<Relationship Id="{ident}" Type="{kind}" Target="{target}"/>'
        for ident, kind, target in items
    )
    return f'<Relationships xmlns="{PKG}/relationships">{body}</Relationships>'


def types(defaults: dict[str, str], overrides: dict[str, str]) -> str:
    body = "".join(
        f'<Default Extension="{ext}" ContentType="{kind}"/>' for ext, kind in defaults.items()
    ) + "".join(
        f'<Override PartName="{part}" ContentType="{kind}"/>' for part, kind in overrides.items()
    )
    return f'<Types xmlns="{PKG}/content-types">{body}</Types>'


def properties(title: str, application: str, made: datetime | None = None) -> dict[str, str]:
    moment = (made or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    core = (
        f'<cp:coreProperties xmlns:cp="{PKG}/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f"<dc:title>{escape(title)}</dc:title><dc:creator>Aether</dc:creator>"
        "<cp:lastModifiedBy>Aether</cp:lastModifiedBy>"
        f'<dcterms:created xsi:type="dcterms:W3CDTF">{moment}</dcterms:created>'
        f'<dcterms:modified xsi:type="dcterms:W3CDTF">{moment}</dcterms:modified>'
        "</cp:coreProperties>"
    )
    app = (
        f'<Properties xmlns="{DOC}/extended-properties" '
        f'xmlns:vt="{DOC}/docPropsVTypes"><Application>{application}</Application></Properties>'
    )
    return {"docProps/core.xml": core, "docProps/app.xml": app}


PACKAGE_RELS = (
    ("rId2", f"{PKG}/relationships/metadata/core-properties", "docProps/core.xml"),
    ("rId3", f"{DOC}/relationships/extended-properties", "docProps/app.xml"),
)
PROPERTY_TYPES = {
    "/docProps/core.xml": "application/vnd.openxmlformats-package.core-properties+xml",
    "/docProps/app.xml": "application/vnd.openxmlformats-officedocument.extended-properties+xml",
}
XML_TYPES = {
    "rels": "application/vnd.openxmlformats-package.relationships+xml",
    "xml": "application/xml",
}
