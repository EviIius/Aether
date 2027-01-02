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
from .blank_parts import STAMP

MAX_MEMBERS = 4000
MAX_UNPACKED = 300 * 1024**2  # All parts together, unpacked.
MAX_PART = 120 * 1024**2  # One part, unpacked.
DECLARATION = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
XMLNS = re.compile(r'xmlns(?::([A-Za-z_][\w.\-]*))?\s*=\s*"([^"]*)"')
ROOT = re.compile(r"<(?![?!])[^>]*>", re.S)
# What XML has no way to say.
UNFIT = re.compile("[\x00-\x08\x0b-\x1f\ud800-\udfff\ufffe\uffff]")
# ElementTree's prefix registry is global: one part at a time, with its own prefixes.
PREFIXES = threading.Lock()
# The names of an element's attributes that have no prefix.
PLAIN = re.compile(r"\s([A-Za-z_][\w.-]*)\s*=\s*(?:\"[^\"]*\"|'[^']*')")
STAND_IN = "aethermain"
CONTENT_TYPES = "[Content_Types].xml"
TYPED = "http://schemas.openxmlformats.org/package/2006/content-types"
RELATED = "http://schemas.openxmlformats.org/package/2006/relationships"
# Where a link can go: to a page, or to somebody.
ADDRESS = re.compile(r"(https?://|mailto:|tel:)[^\s<>\"]+", re.I)
# What older Office files are kept in, and today's when they're locked with a password.
OLDER = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
LOCKED = "EncryptedPackage".encode("utf-16-le")
WHY = {
    "document_encrypted": "This file is locked with a password. Take the password off, then add it "
    "again.",
    "document_old": "This is an older kind of Office file. Save it as .docx, .xlsx or .pptx in "
    "Office, then add it again.",
}
# Office's "Strict" files name everything as the standard does. The rest is the same.
STRICT = b"http://purl.oclc.org/ooxml/"
STRICT_NAME = re.compile(rb"http://purl\.oclc\.org/ooxml/(\w+)/")


def fit(text: str) -> str:
    """A text as a part can hold it. All else stays, also what isn't seen by itself: the wide space
    a line begins with, one that keeps a number together, what joins two emoji into one."""
    return UNFIT.sub("", text)


def damaged(kind: str = "file") -> AppError:
    return AppError("file_damaged", f"This {kind} couldn't be read. It may be damaged.", 422)


def part_name(name: str) -> str:
    name = name.replace("\\", "/")
    return CONTENT_TYPES if name.lower() == CONTENT_TYPES.lower() else name


def closed(data: bytes) -> AppError | None:
    """Why a file that isn't a package can't be opened, when that's known."""
    if data[:8] != OLDER:
        return None
    code = "document_encrypted" if LOCKED in data else "document_old"
    return AppError(code, WHY[code], 422)


class Package:
    """An Office file's parts, read once and kept as bytes, for reading and rewriting."""

    def __init__(self, data: bytes, kind: str = "file") -> None:
        self.kind = kind
        try:
            archive = zipfile.ZipFile(io.BytesIO(data))
        except (zipfile.BadZipFile, OSError, ValueError):
            raise closed(data) or damaged(kind) from None
        infos = archive.infolist()
        if len(infos) > MAX_MEMBERS or sum(info.file_size for info in infos) > MAX_UNPACKED:
            raise AppError("file_too_large", f"This {kind} is too large to open here.", 413)
        # Some programs write their own kind of slashes, or other capitals than they refer to.
        self.infos = {part_name(info.filename): info for info in infos}
        self.spelled = {name.lower(): name for name in self.infos}
        self.archive = archive
        self.changed: dict[str, bytes] = {}
        self.removed: set[str] = set()
        self.strict = False
        self.strict = STRICT in self.read("_rels/.rels") if self.has("_rels/.rels") else False

    def at(self, name: str) -> str:
        """A part's name as the file spells it."""
        known = name in self.infos or name in self.changed
        return name if known else self.spelled.get(name.lower(), name)

    def has(self, name: str) -> bool:
        name = self.at(name)
        return (name in self.infos and name not in self.removed) or name in self.changed

    def read(self, name: str) -> bytes:
        name = self.at(name)
        if name in self.changed:
            return self.changed[name]
        info = self.infos.get(name)
        if info is None or name in self.removed:
            raise KeyError(name)
        if info.file_size > MAX_PART:
            raise AppError("file_too_large", f"This {self.kind} is too large to open here.", 413)
        try:
            data = self.archive.read(info)
        except (zipfile.BadZipFile, OSError, ValueError, RuntimeError):
            raise damaged(self.kind) from None
        if self.strict and name.endswith((".xml", ".rels")):
            data = STRICT_NAME.sub(rb"http://schemas.openxmlformats.org/\1/2006/", data)
            for word in (b"extended", b"custom"):
                data = data.replace(word + b'Properties"', word + b'-properties"')
            data = data.replace(b' conformance="strict"', b"")
        return data

    def xml(self, name: str) -> ET.Element:
        try:
            return ET.fromstring(self.read(name))
        except ET.ParseError:
            raise damaged(self.kind) from None

    def put(self, name: str, data: bytes) -> None:
        name = self.at(name)
        self.changed[name] = data
        self.removed.discard(name)

    def remove(self, name: str) -> None:
        name = self.at(name)
        self.removed.add(name)
        self.changed.pop(name, None)

    def save(self) -> bytes:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
            written: set[str] = set()
            for name, info in self.infos.items():
                if name in self.removed:
                    continue
                data = self.read(name) if self.strict else self.changed.get(name)
                if data is None:
                    data = self.archive.read(info)
                item = zipfile.ZipInfo(name, date_time=info.date_time)
                item.compress_type = zipfile.ZIP_DEFLATED
                item.external_attr = info.external_attr
                target.writestr(item, data)
                written.add(name)
            for name, data in self.changed.items():
                if name not in written:
                    # Not the time it's written: a file that's made from an answer each time it's
                    # opened is the same one.
                    item = zipfile.ZipInfo(name, STAMP)
                    item.compress_type = zipfile.ZIP_DEFLATED
                    item.external_attr = 0o600 << 16
                    target.writestr(item, data)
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
        had = {name for name in PLAIN.findall(tag) if name != "xmlns"}
        for name in sorted(had | {name for name in root.attrib if not name.startswith("{")}):
            # What was changed on the root itself, put there or taken away.
            value = root.get(name)
            quoted = f" {name}={quoteattr(value)}" if value is not None else ""
            if name in had:
                own = rf"\s{re.escape(name)}\s*=\s*(?:\"[^\"]*\"|'[^']*')"
                tag = re.sub(own, quoted.replace("\\", r"\\"), tag)
            else:
                end = -2 if tag.endswith("/>") else -1
                tag = f"{tag[:end]}{quoted}{tag[end:]}"
        if extra:
            end = -2 if tag.endswith("/>") else -1
            tag = f"{tag[:end]} {extra}{tag[end:]}"
        if made.group(0).endswith("/>") and not tag.endswith("/>"):
            tag = f"{tag[:-1]}/>"  # There's nothing in it any more.
        if not tag.endswith("/>") or made.group(0).endswith("/>"):
            body = tag + body[made.end() :]
    return (DECLARATION + body).encode("utf-8")


def leads(part: str) -> str:
    """The part that says what else a part leads to: its relationships."""
    folder, _, name = part.rpartition("/")
    return f"{folder}/_rels/{name}.rels" if folder else f"_rels/{name}.rels"


def relationships(package: Package, part: str) -> dict[str, tuple[str, str, bool]]:
    """A part's relationships: id -> (type, target path in the package, external)."""
    folder, rels = part.rpartition("/")[0], leads(part)
    if not package.has(rels):
        return {}
    found: dict[str, tuple[str, str, bool]] = {}
    for item in package.xml(rels):
        target = item.get("Target") or ""
        external = item.get("TargetMode") == "External"
        if not external:
            target = package.at(resolve(folder, target))
        found[item.get("Id") or ""] = (item.get("Type") or "", target, external)
    return found


def related(package: Package, part: str, target: str, kind: str, outside: bool = False) -> str:
    """Says in one part of a package that there's another, or an address outside, and by which name
    it knows that."""
    name = leads(part)
    raw = package.read(name) if package.has(name) else b""
    root = ET.fromstring(raw) if raw else ET.Element(f"{{{RELATED}}}Relationships")
    taken = [
        int(one.get("Id", "")[3:]) for one in root if re.fullmatch(r"rId\d+", one.get("Id", ""))
    ]
    ident = f"rId{max([0, *taken]) + 1}"
    said = {"Id": ident, "Type": kind, "Target": target}
    if outside:
        said["TargetMode"] = "External"
    ET.SubElement(root, f"{{{RELATED}}}Relationship", said)
    package.put(name, serialize(raw, root, default=RELATED))
    return ident


def unrelated(package: Package, part: str, names: set[str]) -> None:
    """A part leads to those no more."""
    if not names or not package.has(leads(part)):
        return
    raw = package.read(leads(part))
    root = ET.fromstring(raw)
    for one in list(root):
        if one.get("Id") in names:
            root.remove(one)
    package.put(leads(part), serialize(raw, root, default=RELATED))


def reached(package: Package) -> set[str]:
    """All parts that something leads to, from the file's beginning on."""
    found: set[str] = set()
    ahead = [""]
    while ahead:
        for _, target, outside in relationships(package, ahead.pop()).values():
            if not outside and target not in found and package.has(target):
                found.add(target)
                ahead.append(target)
    return found


def sweep(package: Package, before: set[str]) -> None:
    """Takes the parts out of a file that nothing leads to any more, as it did before."""
    gone = before - reached(package)
    if not gone:
        return
    gone |= {name for part in gone if package.has(name := leads(part))}
    for name in gone:
        package.remove(name)
    raw = package.read(CONTENT_TYPES)
    root = ET.fromstring(raw)
    for one in list(root):
        said = one.get("PartName") or ""
        if said and package.at(resolve("", said)) in gone:
            root.remove(one)
    package.put(CONTENT_TYPES, serialize(raw, root, default=TYPED))


def ended(package: Package, ending: str, kind: str) -> None:
    """Says what the parts with an ending are."""
    raw = package.read(CONTENT_TYPES)
    root = ET.fromstring(raw)
    if ending in {(one.get("Extension") or "").lower() for one in root}:
        return
    said = {"Extension": ending, "ContentType": kind}
    root.insert(0, ET.Element(f"{{{TYPED}}}Default", said))
    package.put(CONTENT_TYPES, serialize(raw, root, default=TYPED))


def typed(package: Package, name: str, kind: str) -> None:
    """Says what a new part is."""
    raw = package.read(CONTENT_TYPES)
    root = ET.fromstring(raw)
    for one in list(root):  # What's said of a part that isn't there any more.
        if resolve("", one.get("PartName") or "") == name:
            root.remove(one)
    ET.SubElement(root, f"{{{TYPED}}}Override", {"PartName": f"/{name}", "ContentType": kind})
    package.put(CONTENT_TYPES, serialize(raw, root, default=TYPED))


def resolve(folder: str, target: str) -> str:
    target = target.replace("\\", "/")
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
