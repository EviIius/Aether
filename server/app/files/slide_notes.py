"""What's said to a slide: its notes, on a page of their own that PowerPoint shows under it. A deck
that never had any gets the master those pages need."""

from __future__ import annotations

import posixpath
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from .blank_deck import INSETS, NS, group, mapping
from .drawing import R
from .ooxml import fit, related, relationships, typed
from .slide_listing import Listing
from .slide_model import NOTES, p

PML = "application/vnd.openxmlformats-officedocument.presentationml"
NOTES_MASTER = f"{R}/notesMaster"
THEME = f"{R}/theme"
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
PICTURE = (
    '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Slide Image Placeholder 1"/><p:cNvSpPr>'
    '<a:spLocks noGrp="1" noRot="1" noChangeAspect="1"/></p:cNvSpPr>'
    '<p:nvPr><p:ph type="sldImg"{idx}/></p:nvPr></p:nvSpPr>{look}</p:sp>'
)
WORDS = (
    '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Notes Placeholder 2"/><p:cNvSpPr>'
    '<a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" {idx}/></p:nvPr></p:nvSpPr>'
    "{look}<p:txBody>{body}<a:lstStyle/>{paragraphs}</p:txBody></p:sp>"
)


def note(listing: Listing, slide: str, text: str) -> None:
    """Gives a slide without notes some."""
    package = listing.package
    part = listing.free("ppt/notesSlides/notesSlide1.xml")
    paragraphs = "".join(
        f'<a:p><a:r><a:rPr lang="en-US" dirty="0"/><a:t>{escape(fit(line))}</a:t></a:r></a:p>'
        for line in text.split("\n")
    )
    page = (
        f"<p:notes {NS}><p:cSld><p:spTree>{group()}"
        + PICTURE.format(idx="", look="<p:spPr/>")
        + WORDS.format(idx='idx="1"', look="<p:spPr/>", body="<a:bodyPr/>", paragraphs=paragraphs)
        + "</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>"
    )
    package.put(part, (HEAD + page).encode())
    typed(package, part, f"{PML}.notesSlide+xml")
    folder = posixpath.dirname(part)
    related(package, part, posixpath.relpath(master_of(listing), folder), NOTES_MASTER)
    related(package, part, posixpath.relpath(slide, folder), f"{R}/slide")
    related(package, slide, posixpath.relpath(part, posixpath.dirname(slide)), NOTES)


def master_of(listing: Listing) -> str:
    """The master of a deck's notes, made if there's none."""
    package = listing.package
    rels = relationships(package, listing.part)
    for kind, target, outside in rels.values():
        if kind == NOTES_MASTER and not outside and package.has(target):
            return target
    part = listing.free("ppt/notesMasters/notesMaster1.xml")
    package.put(part, (HEAD + master()).encode())
    typed(package, part, f"{PML}.notesMaster+xml")
    # Its theme is one of its own, though the same.
    themes = (to for kind, to, outside in rels.values() if kind == THEME and not outside)
    own = listing.free("ppt/theme/theme1.xml")
    first = next((to for to in themes if package.has(to)), "")
    package.put(own, package.read(first or theme_of(listing)))
    typed(package, own, "application/vnd.openxmlformats-officedocument.theme+xml")
    related(package, part, posixpath.relpath(own, posixpath.dirname(part)), THEME)
    name = related(package, listing.part, posixpath.relpath(part, listing.folder), NOTES_MASTER)
    listed = ET.Element(p("notesMasterIdLst"))
    ET.SubElement(listed, p("notesMasterId"), {f"{{{R}}}id": name})
    masters = listing.root.find(p("sldMasterIdLst"))
    at = list(listing.root).index(masters) + 1 if masters is not None else 0
    listing.root.insert(at, listed)
    return part


def theme_of(listing: Listing) -> str:
    """The theme of a deck's first master."""
    for kind, target, _ in relationships(listing.package, listing.part).values():
        if kind == f"{R}/slideMaster":
            return listing.above(target, THEME)
    return ""


def master() -> str:
    """A page of notes as PowerPoint lays it out: the slide, and under it what's said."""
    line = '<a:ln w="12700"><a:solidFill><a:prstClr val="black"/></a:solidFill></a:ln>'
    frame = '<p:spPr><a:xfrm><a:off x="{}" y="{}"/><a:ext cx="{}" cy="{}"/></a:xfrm>'
    frame += '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
    levels = "".join(
        f'<a:lvl{n}pPr marL="{457200 * (n - 1)}" algn="l" defTabSz="914400" rtl="0" '
        'eaLnBrk="1" latinLnBrk="0" hangingPunct="1"><a:defRPr sz="1200" kern="1200">'
        '<a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mn-lt"/>'
        f'<a:ea typeface="+mn-ea"/><a:cs typeface="+mn-cs"/></a:defRPr></a:lvl{n}pPr>'
        for n in range(1, 10)
    )
    return (
        f'<p:notesMaster {NS}><p:cSld><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/>'
        f"</p:bgRef></p:bg><p:spTree>{group()}"
        + PICTURE.format(
            idx=' idx="2"',
            look=frame.format(685800, 1143000, 5486400, 3086100) + f"<a:noFill/>{line}</p:spPr>",
        )
        + WORDS.format(
            idx='sz="quarter" idx="3"',
            look=frame.format(685800, 4400550, 5486400, 3600450) + "</p:spPr>",
            body=f"<a:bodyPr {INSETS}/>",
            paragraphs='<a:p><a:r><a:rPr lang="en-US"/><a:t>Click to edit Master text styles'
            "</a:t></a:r></a:p>",
        )
        + f"</p:spTree></p:cSld>{mapping()}<p:notesStyle>{levels}</p:notesStyle></p:notesMaster>"
    )
