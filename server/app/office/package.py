"""The parts every Office Open XML package shares: content types, relationships, document
properties, and the zip itself."""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Mapping
from datetime import UTC, datetime
from xml.sax.saxutils import escape

DECLARATION = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
OPEN_XML = "application/vnd.openxmlformats-officedocument"
RELS_TYPE = "application/vnd.openxmlformats-package.relationships+xml"
CORE_TYPE = "application/vnd.openxmlformats-package.core-properties+xml"
APP_TYPE = f"{OPEN_XML}.extended-properties+xml"
INVALID_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def text(value: str) -> str:
    """Text or attribute content: escaped, without characters XML can't hold."""
    return escape(INVALID_XML.sub("", value), {'"': "&quot;"})


def content_types(overrides: dict[str, str], defaults: dict[str, str] | None = None) -> str:
    """[Content_Types].xml for the given parts (part name -> content type), and for every
    part with one of the given extensions (pictures: "png" -> "image/png")."""
    items = "".join(
        f'<Override PartName="/{part}" ContentType="{kind}"/>' for part, kind in overrides.items()
    )
    extensions = "".join(
        f'<Default Extension="{extension}" ContentType="{kind}"/>'
        for extension, kind in (defaults or {}).items()
    )
    return (
        f'{DECLARATION}<Types xmlns="{TYPES}">'
        f'<Default Extension="rels" ContentType="{RELS_TYPE}"/>'
        f'<Default Extension="xml" ContentType="application/xml"/>{extensions}'
        f'{items}<Override PartName="/docProps/core.xml" ContentType="{CORE_TYPE}"/>'
        f'<Override PartName="/docProps/app.xml" ContentType="{APP_TYPE}"/></Types>'
    )


def relationship(rid: str, kind: str, target: str, external: bool = False) -> str:
    mode = ' TargetMode="External"' if external else ""
    return f'<Relationship Id="{rid}" Type="{kind}" Target="{text(target)}"{mode}/>'


def relationships(*items: str) -> str:
    return f'{DECLARATION}<Relationships xmlns="{PACKAGE}">{"".join(items)}</Relationships>'


def root_relationships(main: str) -> str:
    return relationships(
        relationship("rId1", f"{OFFICE}/officeDocument", main),
        relationship("rId2", f"{PACKAGE}/metadata/core-properties", "docProps/core.xml"),
        relationship("rId3", f"{OFFICE}/extended-properties", "docProps/app.xml"),
    )


def core(title: str, moment: datetime) -> str:
    stamp = moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (
        f"{DECLARATION}<cp:coreProperties "
        'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:dcmitype="http://purl.org/dc/dcmitype/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f"<dc:title>{text(title)}</dc:title><dc:creator>Aether</dc:creator>"
        "<cp:lastModifiedBy>Aether</cp:lastModifiedBy>"
        f'<dcterms:created xsi:type="dcterms:W3CDTF">{stamp}</dcterms:created>'
        f'<dcterms:modified xsi:type="dcterms:W3CDTF">{stamp}</dcterms:modified>'
        "</cp:coreProperties>"
    )


APP = (
    f"{DECLARATION}<Properties "
    'xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
    'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
    "<Application>Aether</Application></Properties>"
)


def package(parts: Mapping[str, str | bytes], moment: datetime) -> bytes:
    """Zip the parts, [Content_Types].xml first, all stamped with the same time. Text parts
    are UTF-8; pictures are kept as they are (already compressed)."""
    buffer = io.BytesIO()
    stamp = moment.timetuple()[:6]
    when = (max(stamp[0], 1980), *stamp[1:])
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(parts, key=lambda n: n != "[Content_Types].xml"):
            info = zipfile.ZipInfo(name, date_time=when)
            part = parts[name]
            info.compress_type = (
                zipfile.ZIP_STORED if isinstance(part, bytes) else zipfile.ZIP_DEFLATED
            )
            archive.writestr(info, part if isinstance(part, bytes) else part.encode("utf-8"))
    return buffer.getvalue()
