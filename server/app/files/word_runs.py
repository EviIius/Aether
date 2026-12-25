"""The runs of a Word paragraph as the page draws them: words with their look and links, tabs and
breaks, what fields give, pictures and equations, the signs of notes, and what tracked changes put
in or took out."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from xml.etree import ElementTree as ET

from .drawing import R, local, number
from .symbols import signed, symbols
from .word_looks import Said, letters, look_json, on, q, val
from .word_math import equation, m, words
from .word_pieces import KEPT
from .word_things import Things

if TYPE_CHECKING:
    from .word_model import Model

PAGE = {"PAGE": "page", "NUMPAGES": "pages", "SECTIONPAGES": "section"}
INSTRUCTION = re.compile(r'"([^"]*)"|(\S+)')
SIGNS = {"tab": "\t", "noBreakHyphen": "\u2011", "softHyphen": "\u00ad"}
# What a picture and nothing else says of itself.
PLAIN = {"type", "x", "y", "w", "h", "rotate", "image", "alt", "fixed", "says"}


@dataclass
class Field:
    """A field that's open: what it asks for, and whether what it gave is being read."""

    asks: str = ""
    shown: bool = False
    given: bool = False
    form: ET.Element | None = None

    def words(self) -> list[str]:
        return [quoted or plain for quoted, plain in INSTRUCTION.findall(self.asks)]

    @property
    def kind(self) -> str:
        words = self.words()
        return words[0].upper() if words else ""

    @property
    def link(self) -> dict[str, str]:
        """Where a link goes: to a page, or to a place in the document."""
        words = self.words()
        if self.kind != "HYPERLINK":
            return {}
        found: dict[str, str] = {}
        for at, word in enumerate(words[1:], 1):
            if word == "\\l" and at + 1 < len(words):
                found["place"] = words[at + 1]
            elif not word.startswith("\\") and words[at - 1] not in ("\\l", "\\o", "\\t"):
                found["href"] = word
        href = found.get("href") or (f"#{found['place']}" if "place" in found else "")
        return {"href": href} if href else {}


@dataclass
class Story:
    """A text of its own: the body, a header, a note."""

    part: str
    rels: dict[str, tuple[str, str, bool]]
    things: Things
    fields: list[Field] = field(default_factory=list)
    note: str = ""  # The sign of the note it is.

    @property
    def hidden(self) -> bool:
        """What a field asks for isn't shown, only what it gives."""
        return any(not one.shown for one in self.fields)


# What letters can say of their look besides being bold or italic, which is written anew with them.
STAYS = ("size", "font", "color", "caps", "spacing", "wide", "raised", "va", "u", "s", "hl")


class Runs:
    """The runs of a paragraph, in the order they're read. `kept` has the names of what can't be
    typed in among its words: that's a run of its own, with what's seen of it in `held`."""

    def __init__(self, model: Model, story: Story, base: Said, plain: str,
                 runs: list[dict[str, Any]], things: list[dict[str, Any]],
                 kept: dict[ET.Element, str]) -> None:  # fmt: skip
        self.model, self.story, self.styles = model, story, model.styles
        self.base, self.plain, self.runs, self.things = base, plain, runs, things
        self.kept = kept
        self.same = look_json(base)

    @contextmanager
    def holding(self, name: str, link: dict[str, str] | None) -> Iterator[None]:
        """What's read meanwhile is seen of what's kept by this name."""
        last = self.runs[-1] if self.runs else {}
        if last.get("kept") != name:
            last = {"text": KEPT, "kept": name, "held": [], **going(link)}
            self.runs.append(last)
        outside, self.runs = self.runs, last["held"]
        names, self.kept = self.kept, {}
        try:
            yield
        finally:
            self.runs, self.kept = outside, names

    def read(self, container: Iterable[ET.Element], link: dict[str, str] | None = None,
             mark: Said | None = None) -> None:  # fmt: skip
        """`mark` says "new" for what tracked changes put in, "gone" for what they took out, and
        whose they are."""
        for one in container:
            if name := self.kept.get(one):
                with self.holding(name, link):
                    self.read([one], None, mark)
                continue
            name = local(one)
            if one.tag == q("r"):
                self.run(one, link, mark)
            elif name == "hyperlink":
                self.read(one, self.linked(one), mark)
            elif name in ("ins", "moveTo"):
                self.read(one, link, mark or {"new": True, **self.model.remarks.by(one)})
            elif name in ("del", "moveFrom"):
                self.read(one, link, {"gone": True, **self.model.remarks.by(one)})
            elif name in ("smartTag", "customXml", "dir", "bdo"):
                self.read(one, link, mark)
            elif name == "fldSimple":
                self.story.fields.append(Field(val(one, "instr") or "", shown=True))
                self.read(one, link, mark)
                self.closed()
            elif name == "sdt":
                content = one.find(q("sdtContent"))
                if content is not None:
                    self.read(content, link, mark)
            elif one.tag == m("oMath"):
                self.math(one)
            elif one.tag == m("oMathPara"):  # On lines of their own.
                side = one.find(f"{m('oMathParaPr')}/{m('jc')}")
                kind = side.get(m("val")) if side is not None else ""
                for held in one.findall(m("oMath")):
                    self.math(held, kind if kind in ("left", "right") else "center")

    def math(self, node: ET.Element, side: str = "") -> None:
        found: dict[str, Any] = {"text": words(node) or "[equation]", "math": equation(node)}
        self.runs.append({**found, **({"block": side} if side else {})})

    def linked(self, node: ET.Element) -> dict[str, str]:
        rid, anchor = node.get(q("id", R)) or "", node.get(q("anchor")) or ""
        target = self.story.rels.get(rid, ("", "", False))
        href = target[1] if target[2] else ""
        if anchor and not href:
            self.model.anchors.add(anchor)
        return {"href": href or (f"#{anchor}" if anchor else ""), "rid": rid, "anchor": anchor}

    def closed(self) -> None:
        """A field ends. One without a result yet still has its place."""
        if not self.story.fields:
            return
        one = self.story.fields.pop()
        if self.story.hidden or one.given:
            return
        if one.kind in PAGE:
            self.runs.append({"text": "1", "field": PAGE[one.kind], **self.unlike(self.base)})
        elif one.form is not None:
            self.runs.append({"text": one_of(one.form), **self.unlike(self.base)})

    def unlike(self, look: Said) -> dict[str, Any]:
        """What's to be said of letters in this paragraph: how they're unlike the rest."""
        own = look_json(look)
        found = {
            key: value
            for key, value in own.items()
            if key in ("b", "i", "u", "s", "hl", "va", "raised", "under", "under_color", "framed")
            or value != self.same.get(key)
        }
        for key in ("b", "i"):
            if self.same.get(key) and not own.get(key):
                found[key] = False
        if self.same.get("color") and not own.get("color"):
            found["color"] = "#000000"
        for key, usual in (("caps", ""), ("spacing", 0), ("wide", 0)):
            if self.same.get(key) and not own.get(key):
                found[key] = usual
        return found

    def taken_apart(self, node: ET.Element, link: dict[str, str] | None, mark: Said | None) -> None:
        """A run with something among its letters that's kept, part by part."""
        props, about = node.find(q("rPr")), self.model.remarks.about
        for part in node:
            if part is props:
                continue
            alone = ET.Element(q("r"))
            alone.extend([part] if props is None else [props, part])
            if node in about:
                about[alone] = about[node]
            if name := self.kept.get(part):
                with self.holding(name, link):
                    self.run(alone, None, mark)
            else:
                self.run(alone, link, mark)

    def run(self, node: ET.Element, link: dict[str, str] | None, mark: Said | None) -> None:
        if self.kept and any(part in self.kept for part in node):
            return self.taken_apart(node, link, mark)
        rpr, look, says = node.find(q("rPr")), self.base, {}
        if rpr is not None and len(rpr):
            style = val(rpr.find(q("rStyle")))
            # A table of contents is made of links that don't look like any.
            listed = any(one.kind == "TOC" for one in self.story.fields)
            if style and not (listed and self.styles.named(style) == "hyperlink"):
                look = self.styles.letters_in(style, look)
                says = self.styles.inked[style]
            said = letters(rpr, self.styles.theme)
            look, says = {**look, **said}, {**says, **said}
            if not look.get("color") and self.plain:
                look["color"] = self.plain
        if look.get("vanish"):
            return  # Kept in the file, not shown.
        font, drawn = str(look.get("font") or ""), look
        signs = symbols(font)
        if signs:
            drawn = {**look, "font": self.base.get("font", "")}
        # What they say themselves that their paragraph says too, or that they aren't what that
        # says: it stays when their paragraph has another style.
        told = self.unlike(drawn)
        same = [key for key in STAYS if key in says and key not in told and key in drawn]
        own = {"own": same} if same else {}
        text = ""
        remarks = self.model.remarks
        about = remarks.about.get(node)
        if about is not None:  # A comment is about these words.
            mark = {**(mark or {}), "remark": about}

        def flush() -> None:
            nonlocal text
            if text:
                self.say(text, drawn, link, mark, **own)
                text = ""

        for one in node:
            name = local(one)
            if name == "fldChar":
                flush()
                self.turn(one)
                continue
            if name == "instrText":
                if self.story.fields and not self.story.fields[-1].shown:
                    self.story.fields[-1].asks += one.text or ""
                continue
            if self.story.hidden:
                continue
            if name in ("t", "delText"):
                words = one.text or ""
                text += "".join(signed(char, font, char) for char in words) if signs else words
            elif name in SIGNS:
                text += SIGNS[name]
            elif name in ("br", "cr"):
                text += {"page": "\f", "column": "\v"}.get(val(one, "type") or "", "\n")
            elif name == "sym":
                text += signed(chr(int(val(one, "char") or "2022", 16)), val(one, "font") or "")
            elif name == "lastRenderedPageBreak":
                flush()
                self.runs.append({"turn": True})  # Where Word last had a page end.
            elif name == "ptab":
                flush()
                side = {"center": "center", "right": "right"}.get(val(one, "alignment") or "", "")
                self.runs.append({"text": "\t", "stop": side or "left", **leader_of(one)})
            elif name in ("drawing", "pict", "object", "AlternateContent"):
                flush()
                self.stand(one)
            elif name in ("footnoteReference", "endnoteReference"):
                flush()
                before = len(self.model.notes)
                sign = self.model.note(one)
                if len(self.model.notes) > before:
                    self.say(sign, drawn, link, mark, note=before)
            elif name == "commentReference":
                flush()
                self.remark(val(one, "id") or "")
            elif name in ("footnoteRef", "endnoteRef"):
                flush()
                if self.story.note:
                    self.say(self.story.note, drawn, link, mark, noted=True)
            elif name in ("pgNum",):
                self.say("1", drawn, link, mark, field="page")
        flush()

    def remark(self, ident: str) -> None:
        """A comment that's about no words in particular has a sign where it hangs."""
        remarks = self.model.remarks
        at = remarks.known.get(ident)
        if at is None or at in remarks.shown:
            return
        remarks.shown.add(at)
        if at not in remarks.about.values():
            self.runs.append({"remark": at})

    def say(self, text: str, look: Said, link: dict[str, str] | None, mark: Said | None,
            **more: Any) -> None:  # fmt: skip
        item: dict[str, Any] = {"text": text, **self.unlike(look), **more}
        fields = [one for one in self.story.fields if one.shown]
        for one in fields:
            if one.kind in PAGE and one is fields[-1]:
                if one.given:
                    return  # The rest of a number that's counted anew.
                item["field"] = PAGE[one.kind]
            one.given = True
            if one.link and not link:
                item["link"] = one.link["href"]
        self.runs.append({**item, **going(link), **(mark or {})})

    def turn(self, node: ET.Element) -> None:
        """A field begins, gives its result, or ends."""
        kind, fields = val(node, "fldCharType"), self.story.fields
        if kind == "begin":
            fields.append(Field(form=node.find(q("ffData"))))
        elif kind == "separate" and fields:
            fields[-1].shown = True
            if fields[-1].form is not None and fields[-1].form.find(q("textInput")) is not None:
                fields[-1].form = None  # What's typed into it is its result.
        elif kind == "end" and fields:
            fields[-1].shown = True
            self.closed()

    def stand(self, node: ET.Element) -> None:
        """A drawing: hung from the paragraph when it floats, else among the words."""
        for thing in self.story.things.read(node):
            if "at" in thing:
                if thing["shapes"]:
                    self.things.append(thing)
            elif "rule" in thing:
                self.runs.append({"rule": thing["rule"]})
            else:  # One that nobody sees has its room all the same.
                kept = {key: thing[key] for key in ("w", "h", "shapes")}
                sizes = {"sizes": True} if thing.get("sizes") else {}
                self.runs.append({**(picture(thing) or {"thing": kept}), **sizes})


def going(link: dict[str, str] | None) -> dict[str, str]:
    """What a run says of the link it's in."""
    if not link:
        return {}
    return {"link": link["href"], **{key: link[key] for key in ("rid", "anchor") if link[key]}}


def seen(runs: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    """The runs as they're read, with what's seen of what's kept among them."""
    for run in runs:
        yield from run["held"] if "held" in run else [run]


def bare(runs: list[dict[str, Any]]) -> None:
    """Word draws no line under the spaces that end a paragraph."""
    for at in range(len(runs) - 1, -1, -1):
        run = runs[at]
        text = run.get("text")
        if text is None:
            if set(run) == {"turn"}:
                continue
            return
        words = text.rstrip(" ")
        if run.get("u") and words != text:
            last = {**run, "text": text[len(words) :], "under": "hidden"}
            runs[at : at + 1] = [*([{**run, "text": words}] if words else []), last]
        if words:
            return


def picture(thing: dict[str, Any]) -> dict[str, Any] | None:
    """A picture and nothing else: not cut, turned or framed."""
    shapes = thing["shapes"]
    one: dict[str, Any] = shapes[0] if len(shapes) == 1 else {}
    said = {key for key, value in one.items() if value}
    if one.get("type") != "picture" or one.get("rotate") or said - PLAIN:
        return None
    found = {"image": one["image"], "width": thing["w"], "height": thing["h"]}
    alt = one.get("alt") or " ".join(one.get("says") or [])[:400]
    return {**found, **({"alt": alt} if alt else {})}


def leader_of(node: ET.Element) -> dict[str, str]:
    leader = val(node, "leader") or "none"
    return {} if leader == "none" else {"leader": leader}


def one_of(form: ET.Element) -> str:
    """What a box to tick or a list to choose from shows."""
    box, choice = form.find(q("checkBox")), form.find(q("ddList"))
    if box is not None:
        ticked = on(box.find(q("checked")))
        return "\u2612" if (on(box.find(q("default"))) if ticked is None else ticked) else "\u2610"
    if choice is not None:
        entries = [val(one) or "" for one in choice.findall(q("listEntry"))]
        at = int(number(val(choice.find(q("result"))) or val(choice.find(q("default")))))
        return entries[at] if 0 <= at < len(entries) else ""
    return ""


def merged(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Neighbouring runs that look the same, as one (Word splits text for spelling marks)."""
    out: list[dict[str, Any]] = []
    for run in runs:
        if "held" in run:
            out.append({**run, "held": merged(run["held"])})
            continue
        last = out[-1] if out else {}
        if (
            "text" in run
            and "text" in last
            and not ({"note", "noted", "field", "stop", "math", "held"} & {*run, *last})
            and {**run, "text": ""} == {**last, "text": ""}
        ):
            out[-1] = {**last, "text": last["text"] + run["text"]}
        else:
            out.append(run)
    return out
