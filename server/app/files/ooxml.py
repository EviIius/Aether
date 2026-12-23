"""Reading and rewriting Office Open XML packages (.docx, .xlsx) safely, with no dependencies.

A package is a zip of XML parts. Reading is bounded (member count and unpacked size), and a
part is rewritten through ElementTree while keeping what Word and Excel rely on that
ElementTree would drop: the XML declaration, every namespace prefix as it was, and the
namespace declarations on the root element (`mc:Ignorable` names prefixes that are declared
there but may be unused, and Office reports the file as damaged without them).
"""

from __future__ import annotations

import io
import re
import threading
import zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import quoteattr

from ..errors import AppError

MAX_MEMBERS = 4000
MAX_UNPACKED = 300 * 1024**2  # All parts together, unpacked.
MAX_PART = 120 * 1024**2  # One part, unpacked.
DECLARATION = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
XMLNS = re.compile(r'xmlns(?::([A-Za-z_][\w.\-]*))?\s*=\s*"([^"]*)"')
ROOT = re.compile(r"<(?![?!])[^>]*>", re.S)
# ElementTree's prefix registry is global: one part at a time, with its own prefixes.
PREFIXES = threading.Lock()
STAND_IN = "aethermain"


def damaged(kind: str = "file") -> AppError:
    return AppError("file_damaged", f"This {kind} couldn't be read. It may be damaged.", 422)


class Package:
    """An Office file's parts, read once and kept as bytes, for reading and rewriting."""

    def __init__(self, data: bytes, kind: str = "file") -> None:
        self.kind = kind
        try:
            archive = zipfile.ZipFile(io.BytesIO(data))
        except (zipfile.BadZipFile, OSError, ValueError):
            raise damaged(kind) from None
        infos = archive.infolist()
        if len(infos) > MAX_MEMBERS or sum(info.file_size for info in infos) > MAX_UNPACKED:
            raise AppError("file_too_large", f"This {kind} is too large to open here.", 413)
        self.order = [info.filename for info in infos]
        self.infos = {info.filename: info for info in infos}
        self.archive = archive
        self.changed: dict[str, bytes] = {}
        self.removed: set[str] = set()

    def has(self, name: str) -> bool:
        return (name in self.infos and name not in self.removed) or name in self.changed

    def read(self, name: str) -> bytes:
        if name in self.changed:
            return self.changed[name]
        info = self.infos.get(name)
        if info is None or name in self.removed:
            raise KeyError(name)
        if info.file_size > MAX_PART:
            raise AppError("file_too_large", f"This {self.kind} is too large to open here.", 413)
        try:
            return self.archive.read(info)
        except (zipfile.BadZipFile, OSError, ValueError, RuntimeError):
            raise damaged(self.kind) from None

    def xml(self, name: str) -> ET.Element:
        try:
            return ET.fromstring(self.read(name))
        except ET.ParseError:
            raise damaged(self.kind) from None

    def put(self, name: str, data: bytes) -> None:
        self.changed[name] = data
        self.removed.discard(name)

    def remove(self, name: str) -> None:
        self.removed.add(name)
        self.changed.pop(name, None)

    def save(self) -> bytes:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
            written: set[str] = set()
            for name in self.order:
                if name in self.removed:
                    continue
                info = self.infos[name]
                data = self.changed[name] if name in self.changed else self.archive.read(info)
                item = zipfile.ZipInfo(name, date_time=info.date_time)
                item.compress_type = zipfile.ZIP_DEFLATED
                item.external_attr = info.external_attr
                target.writestr(item, data)
                written.add(name)
            for name, data in self.changed.items():
                if name not in written:
                    target.writestr(name, data)
        return out.getvalue()


def namespaces(raw: str) -> dict[str, str]:
    """Every prefix declared anywhere in a part, as written."""
    return {prefix or "": uri for prefix, uri in XMLNS.findall(raw)}


def unprefixed(original: bytes) -> str | None:
    """The namespace a part's elements are in without a prefix, when it has one."""
    root = ROOT.search(original.decode("utf-8", errors="replace"))
    return dict(XMLNS.findall(root.group(0))).get("") if root else None


def serialize(original: bytes, root: ET.Element, default: str | None = None) -> bytes:
    """`root` as XML, with the original part's prefixes and root namespace declarations."""
    raw = original.decode("utf-8", errors="replace")
    with PREFIXES:
        for prefix, uri in namespaces(raw).items():
            if prefix and not prefix.startswith("ns") and not prefix.startswith("xml"):
                try:
                    ET.register_namespace(prefix, uri)
                except ValueError:
                    pass
        if default:
            # ElementTree's own default_namespace refuses plain attributes, which every
            # part has: write the main namespace with a stand-in prefix, then drop it.
            ET.register_namespace(STAND_IN, default)
        try:
            body = ET.tostring(root, encoding="unicode")
        except ValueError:
            raise damaged() from None
    if default:
        body = body.replace(f"<{STAND_IN}:", "<").replace(f"</{STAND_IN}:", "</")
        body = body.replace(f"xmlns:{STAND_IN}=", "xmlns=")
    first = ROOT.search(raw)
    made = ROOT.search(body)
    if first and made:
        original_tag = first.group(0)
        declared = {prefix or "" for prefix, _ in XMLNS.findall(original_tag)}
        extra = " ".join(
            f'xmlns{":" + prefix if prefix else ""}="{uri}"'
            for prefix, uri in XMLNS.findall(made.group(0))
            if (prefix or "") not in declared
        )
        tag = original_tag
        for name, value in root.attrib.items():  # What was changed on the root itself.
            if not name.startswith("{"):
                quoted = f" {name}={quoteattr(value)}".replace("\\", r"\\")
                tag = re.sub(rf"\s{re.escape(name)}\s*=\s*(?:\"[^\"]*\"|'[^']*')", quoted, tag)
        if extra:
            end = -2 if tag.endswith("/>") else -1
            tag = f"{tag[:end]} {extra}{tag[end:]}"
        if not tag.endswith("/>") or made.group(0).endswith("/>"):
            body = tag + body[made.end() :]
    return (DECLARATION + body).encode("utf-8")


def relationships(package: Package, part: str) -> dict[str, tuple[str, str, bool]]:
    """A part's relationships: id -> (type, target path in the package, external)."""
    folder, _, name = part.rpartition("/")
    rels = f"{folder}/_rels/{name}.rels" if folder else f"_rels/{name}.rels"
    if not package.has(rels):
        return {}
    found: dict[str, tuple[str, str, bool]] = {}
    for item in package.xml(rels):
        target = item.get("Target") or ""
        external = item.get("TargetMode") == "External"
        if not external:
            target = resolve(folder, target)
        found[item.get("Id") or ""] = (item.get("Type") or "", target, external)
    return found


def resolve(folder: str, target: str) -> str:
    if target.startswith("/"):
        return target.lstrip("/")
    parts = [p for p in folder.split("/") if p] if folder else []
    for piece in target.split("/"):
        if piece == "..":
            if parts:
                parts.pop()
        elif piece and piece != ".":
            parts.append(piece)
    return "/".join(parts)
