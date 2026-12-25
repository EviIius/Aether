"""Pictures among the words of a Word document that are put there on the page, or made larger or
smaller there and described. New ones are written as Word writes them, with their file in the
package once however often they're there."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .drawing import EMU, A, R, a
from .ooxml import Package, related
from .word_looks import KINDS, W
from .word_things import WP, wp
from .word_usual import ended

PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
MOST = 1584  # Points: the longest side of Word's largest page.
TYPES = {"png": "image/png", "jpg": "image/jpeg"}
# As Word calls them, in a document that had none.
for prefix, uri in (("a", A), ("pic", PIC), ("wp", WP), ("r", R)):
    ET.register_namespace(prefix, uri)
DRAWING = (
    f'<w:r xmlns:w="{W}" xmlns:wp="{WP}" xmlns:a="{A}" xmlns:pic="{PIC}" xmlns:r="{R}">'
    "<w:rPr><w:noProof/></w:rPr><w:drawing>"
    '<wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent/><wp:docPr/>'
    '<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>'
    f'<a:graphic><a:graphicData uri="{PIC}"><pic:pic>'
    "<pic:nvPicPr><pic:cNvPr/><pic:cNvPicPr/></pic:nvPicPr>"
    "<pic:blipFill><a:blip/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>"
    '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext/></a:xfrm>'
    '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
    "</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"
)


class Pictures:
    """What's put into one document. `find` gives a picture's file by its name."""

    def __init__(
        self, package: Package, main: str, body: ET.Element, find: Callable[[str], bytes] | None
    ) -> None:
        self.package, self.main, self.body, self.find = package, main, body, find
        self.names: dict[str, str] = {}  # What the document calls them.
        self.last = 0  # The number of the drawing that was made last.

    def run(self, item: dict[str, Any]) -> ET.Element:
        """A new one ("+", and its name): a run of its own."""
        name, run = str(item["kept"])[1:], ET.fromstring(DRAWING)
        if name not in self.names:
            self.names[name] = self.held(name)
        for one in run.iter(a("blip")):
            one.set(f"{{{R}}}embed", self.names[name])
        if not self.last:
            numbers = [one.get("id") or "" for one in self.body.iter(wp("docPr"))]
            self.last = max((int(one) for one in numbers if one.isdigit()), default=0)
        self.last += 1
        for tag in (wp("docPr"), f"{{{PIC}}}cNvPr"):
            for one in run.iter(tag):
                one.attrib = {"id": str(self.last), "name": f"Picture {self.last}"}
        change([run], {"alt": "", **item, "box": item.get("box") or ()})
        return run

    def held(self, name: str) -> str:
        """Puts its file into the package, and says what the document calls that."""
        if self.find is None:
            raise AppError("not_found", "That picture isn't here any more. Add it again.", 404)
        data, ending = self.find(name), name.rpartition(".")[2]
        folder = self.main.rpartition("/")[0]
        media = re.compile(re.escape(f"{folder}/media/image".lstrip("/")) + r"(\d+)\.\w+", re.I)
        parts = (*self.package.infos, *self.package.changed)
        taken = [int(found[1]) for part in parts if (found := media.fullmatch(part))]
        leaf = f"media/image{max(taken, default=0) + 1}.{ending}"
        self.package.put(f"{folder}/{leaf}".lstrip("/"), data)
        ended(self.package, ending, TYPES[ending])
        return related(self.package, self.main, leaf, KINDS + "image")


def change(nodes: Iterable[ET.Element], item: dict[str, Any]) -> None:
    """Makes a picture as large as it is on the page now, and says what it shows."""
    box, alt = item.get("box"), item.get("alt")
    if box is None and alt is None:
        return
    holder = next((one for node in nodes for one in node.iter(wp("inline"))), None)
    inner = f"{a('graphic')}/{a('graphicData')}/{{{PIC}}}pic"
    shown = holder.find(inner) if holder is not None else None
    if holder is None or shown is None:
        raise AppError("bad_input", "That picture can only be changed in Word.", 422)
    if box is not None:
        if len(box) != 2 or not all(isinstance(n, int | float) and 1 <= n <= MOST for n in box):
            raise AppError("bad_input", "A picture can't be of that size.", 422)
        size = {key: str(round(n * EMU)) for key, n in zip(("cx", "cy"), box, strict=True)}
        inside = shown.find(f"{{{PIC}}}spPr/{a('xfrm')}/{a('ext')}")
        for one in (holder.find(wp("extent")), inside):
            if one is not None:
                one.attrib.update(size)
        for one in list(holder):  # It's no share of the page any more.
            if one.tag.endswith(("}sizeRelH", "}sizeRelV")):
                holder.remove(one)
    about = holder.find(wp("docPr"))
    if alt is not None and about is not None:
        about.attrib.pop("descr", None)
        if words := " ".join(str(alt).split())[:1000]:
            about.set("descr", words)
