"""What stands on a slide, taken as a whole: a text box, a picture, a table, a group. It's put
somewhere else, made larger or smaller, turned, described, laid over the others or under them,
copied and taken away. New text boxes, pictures, shapes (slide_shapes.py) and tables are put there,
too, and tables get other rows and columns (slide_grid.py). Some of them can be one together, and
groups be taken apart (slide_groups.py).

What was there when the deck was read has a name from then ("s2o5", slide_model.py), and what an
edit puts there gets one from the page, with a plus before it ("+1"). What was in a group is named
by where it was in there ("s2o5.3"). Where the words of something new go is called the same; of a
copy each text is named by the first paragraph of the one that it's like ("+2:s0p3")."""

from __future__ import annotations

import copy
import posixpath
from collections.abc import Callable, Iterator
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import AppError
from .drawing import EMU, A, R, a, local, number
from .ooxml import Package, related, relationships
from .pictures import put
from .slide_copies import freed
from .slide_grid import Grid, framed, table_in
from .slide_groups import is_group, out_of, outside, parts_of, seen, together
from .slide_model import IMAGE, Layer, P, Reader, Text, Thing, alone, child, holder, lone, p
from .slide_shapes import called, made, painted
from .slide_timing import forget
from .slide_writing import changed

KINDS = ("add_thing", "put_thing", "group", "ungroup", "order_things", "drop_thing")
FARTHEST = 40_000  # Points. A slide is at most 4032 wide.
SAME = 0.06  # The page is told of places to a tenth of a point.
XFRM = '<a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></a:xfrm>'
RECT = '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
SPACES = f'xmlns:p="{P}" xmlns:a="{A}" xmlns:r="{R}"'
WORDS = (
    f'<p:sp {SPACES}><p:nvSpPr><p:cNvPr/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
    f"<p:spPr>{XFRM}{RECT}<a:noFill/></p:spPr>"
    '<p:txBody><a:bodyPr wrap="square" rtlCol="0"><a:spAutoFit/></a:bodyPr><a:lstStyle/>'
    '<a:p><a:endParaRPr lang="en-US"/></a:p></p:txBody></p:sp>'
)
PICTURE = (
    f"<p:pic {SPACES}><p:nvPicPr><p:cNvPr/>"
    '<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
    "<p:blipFill><a:blip/><a:stretch><a:fillRect/></a:stretch></p:blipFill>"
    f"<p:spPr>{XFRM}{RECT}</p:spPr></p:pic>"
)


class Things:
    """What's done to those of a deck. `slides` are its parts by what they're called, and `find`
    gives a picture's file by its name."""

    def __init__(
        self,
        package: Package,
        reader: Reader,
        slides: dict[str, str],
        find: Callable[[str], bytes] | None = None,
    ) -> None:
        self.package, self.reader, self.slides, self.find = package, reader, slides, find
        self.known = dict(reader.things)
        self.bodies: dict[str, tuple[str, ET.Element]] = {}  # Where the words of new ones go.
        self.props: dict[str, ET.Element | None] = {}  # How those stand in them,
        self.ends: dict[str, ET.Element | None] = {}  # and what their letters say.
        self.numbers: dict[str, list[str]] = {}  # What a copy's shapes were numbered in the other.
        self.media: dict[str, str] = {}  # The parts of new pictures, by their names.
        self.apart: dict[str, list[str]] = {}  # What came out of each group.
        self.touched: set[str] = set()

    def begin(self, ops: list[dict[str, Any]]) -> None:
        """Before anything is written: what's copied is as it was when the deck was read. The rest
        is done as it's named."""
        for op in ops:
            if op.get("op") == "add_thing":
                self.add(op)
        for op in ops:
            if op.get("op") == "ungroup":
                self.ungroup(op)
            elif op.get("op") == "put_thing":
                self.stand(self.thing(op), op)
            elif op.get("op") == "group":
                self.group(op)
        for op in ops:
            if op.get("op") == "add_thing" and "holds" in op:
                self.hold(self.thing(op), op["holds"])

    def end(self, ops: list[dict[str, Any]]) -> None:
        for op in ops:
            if op.get("op") == "order_things":
                self.order([str(name) for name in op.get("all") or []])
        self.drop([self.thing(op) for op in ops if op.get("op") == "drop_thing"])

    def drop(self, things: list[Thing]) -> None:
        """Takes some away, and what's said of them elsewhere on their slides."""
        gone: dict[str, set[str]] = {}
        for thing in things:
            thing.tree.remove(thing.node)
            gone.setdefault(thing.layer.part, set()).update(numbers(thing.node))
        for part, ids in gone.items():
            forget(self.reader.own[part].root, ids)
            loose(self.reader.own[part].root, gone=ids)

    def thing(self, op: dict[str, Any]) -> Thing:
        found = self.known.get(str(op.get("id") or ""))
        if found is None:
            raise changed()
        self.touched.add(found.layer.part)
        return found

    # Where it stands

    def stand(self, thing: Thing, said: dict[str, Any]) -> None:
        """Puts something where it's to be: `box` is x, y, width and height, `turn` by how many
        degrees it's turned, `flip` which way a line goes, `cut` which shares of a picture aren't
        seen, `loose` the ends of a line that hold on to nothing any more, and `fill`, `line` and
        `width` its colours. What isn't another than it was stays as the file has it, to the last
        digit."""
        now = thing.box
        asked = {key: float(now.get(key, 0)) for key in ("x", "y", "w", "h", "rotate")}
        if "box" in said:
            sides = [within(one) for one in said["box"]]
            if len(sides) != 4 or min(sides[2:]) < 0:
                raise AppError("bad_input", "That can't be of that size.", 422)
            asked |= dict(zip("xywh", sides, strict=True))
        if "turn" in said:
            asked["rotate"] = within(said["turn"]) % 360
        moved = {key: value for key, value in asked.items() if abs(value - now.get(key, 0)) > SAME}
        flips = str(said.get("flip", now.get("flip", "")))
        for node in thing.nodes():
            if moved or flips != now.get("flip", ""):
                self.move(thing, node, moved, flips)
            if "alt" in said:
                describe(node, str(said["alt"]))
            if "cut" in said:
                cropped(node, said["cut"])
            if {"fill", "line", "width"} & said.keys():
                painted(node, said, self.reader.tones.get(thing.layer.part, {}))
            if ends := said.get("loose"):
                loose(node, tuple(f"{end}Cxn" for end in ("st", "end") if end in ends))
        if "grid" in said:
            self.lay(thing, said["grid"])

    def move(self, thing: Thing, node: ET.Element, moved: dict[str, float], flips: str) -> None:
        xfrm, now = self.place(thing, node), thing.box
        for tag, names in (("off", {"x": "x", "y": "y"}), ("ext", {"cx": "w", "cy": "h"})):
            for one in xfrm.findall(a(tag)):
                for name, key in names.items():
                    if key in moved:
                        one.set(name, str(round(moved[key] * EMU)))
        if "rotate" in moved:
            turned(xfrm, moved["rotate"])
        for side, name in (("h", "flipH"), ("v", "flipV")):
            if (side in flips) != (side in now.get("flip", "")):
                xfrm.attrib.pop(name, None)
                if side in flips:
                    xfrm.set(name, "1")
        for table in node.iter(a("tbl")):  # As wide as its columns, and as high as its rows.
            for tag, name, key in (("gridCol", "w", "w"), ("tr", "h", "h")):
                for one in table.iter(a(tag)) if key in moved and now[key] else ():
                    share = moved[key] / now[key]
                    one.set(name, str(round(number(one.get(name)) * share)))

    def lay(self, thing: Thing, said: Any) -> None:
        """Gives a table other rows, columns and cells. It's as large as those are, and the words in
        each look as its style says of where that is now."""
        table = table_in(thing.node)
        if table is None or not isinstance(said, dict):
            raise AppError("bad_input", "Only a table has rows and columns.", 422)
        grid = Grid(table)
        room = grid.lay(said)
        for one in self.place(thing, thing.node).findall(a("ext")):
            for name, points in zip(("cx", "cy"), room, strict=True):
                one.set(name, str(round(points * EMU)))
        for name, cell in grid.fresh.items():
            if (body := cell.find(a("txBody"))) is not None:
                self.bodies[name] = thing.layer.part, body
        names: dict[int, list[str]] = {}
        for ident, (_, body, _) in self.reader.places.items():
            names.setdefault(id(body), []).append(ident)
        for name, (_, body) in self.bodies.items():
            names.setdefault(id(body), []).append(name)
        levels = self.reader.levels(thing.layer, None, "", {})
        for cell, base in self.reader.tables.bases(table, thing.layer.theme):
            for name in names.get(id(cell.find(a("txBody"))), ()):
                self.reader.texts[name] = Text(levels, base)

    def place(self, thing: Thing, node: ET.Element) -> ET.Element:
        """What says where something is. A placeholder that's where its layout has it says it
        itself from now on, and a group that says nothing is as large as what's in it."""
        kind = local(node)
        props = (
            node
            if kind == "graphicFrame"
            else child(node, "spPr" if kind != "grpSp" else "grpSpPr")
        )
        if props is None:
            raise AppError("bad_input", "That can only be moved in PowerPoint.", 422)
        tag = p("xfrm") if props is node else a("xfrm")
        found = props.find(tag)
        if (
            found is not None
            and found.find(a("off")) is not None
            and found.find(a("ext")) is not None
        ):
            return found
        if found is not None:
            props.remove(found)
        x, y, w, h = (str(round(thing.box[key] * EMU)) for key in "xywh")
        found = ET.Element(tag)
        ET.SubElement(found, a("off"), {"x": x, "y": y})
        ET.SubElement(found, a("ext"), {"cx": w, "cy": h})
        if kind == "grpSp":
            ET.SubElement(found, a("chOff"), {"x": x, "y": y})
            ET.SubElement(found, a("chExt"), {"cx": w, "cy": h})
        turned(found, thing.box.get("rotate", 0))
        props.insert(int(props is node), found)
        return found

    # What's put there

    def add(self, op: dict[str, Any]) -> None:
        """A new text box, shape, picture or table, or one like another, over all that's there."""
        name, part = str(op.get("id") or ""), self.slides.get(str(op.get("slide")))
        if part is None or not name.startswith("+"):
            raise changed()
        layer = self.reader.own[part]
        tree = layer.root.find(f"{p('cSld')}/{p('spTree')}")
        if tree is None:
            raise changed()
        box: dict[str, Any] = {"x": 0, "y": 0, "w": 0, "h": 0}
        kind = ""
        if like := str(op.get("like") or ""):
            own, groups = self.own(like)
            node, box = self.copied(own, name, layer, "holds" in op), dict(own.box)
            out_of(node, groups)
            box = seen(node) if groups else box
        elif op.get("picture"):
            node, kind = ET.fromstring(PICTURE), "Picture"
            for one in node.iter(a("blip")):
                one.set(f"{{{R}}}embed", self.picture(layer.part, str(op["picture"])))
        elif "grid" in op:
            node, kind = framed(self.reader.tables.usual), "Table"
        else:
            form = str(op.get("shape") or "")
            node = made(form, layer.theme) if form else ET.fromstring(WORDS)
            kind = called(form) if form else "TextBox"
            for body in node.iter(p("txBody")):
                self.bodies[name] = layer.part, body
                self.reader.texts[name] = Text(
                    self.reader.lettered(layer, node, "", layer.theme), {}
                )
                self.props[name] = next(body.iter(a("pPr")), None)
                self.ends[name] = next(body.iter(a("endParaRPr")), None)
        self.numbers[name] = numbers(node)
        numbered(node, layer.root, kind)
        tree.insert(over(tree), node)
        self.known[name] = Thing(layer, tree, node, box)
        self.stand(self.known[name], op)
        self.touched.add(layer.part)

    def own(self, name: str) -> tuple[Thing, list[ET.Element]]:
        """Something that was there when the deck was read. It may have been in a group, or in one
        of another: these groups, from the innermost."""
        if name in self.reader.things:
            return self.reader.things[name], []
        around, _, at = name.rpartition(".")
        if not around or not at.isdecimal():
            raise changed()
        group, groups = self.own(around)
        node = parts_of(group.node).get(int(at)) if is_group(group.node) else None
        if node is None:
            raise changed()
        once = not alone(group.layer, node)
        return Thing(group.layer, group.node, node, seen(node), once), [group.node, *groups]

    # One together, and apart

    def group(self, op: dict[str, Any]) -> None:
        """Has some things be one from now on, over all that's there. In it they lie over each other
        as they're named."""
        name, part = str(op.get("id") or ""), self.slides.get(str(op.get("slide")))
        asked = [str(one) for one in op.get("all") or []]
        things = [self.known[one] for one in dict.fromkeys(asked) if one in self.known]
        sides = [within(one) for one in op.get("box") or []]
        if part is None or not name.startswith("+") or name in self.known or not things:
            raise changed()
        layer, tree = self.reader.own[part], things[0].tree
        if len(things) != len(asked) or any(one.tree is not tree for one in things):
            raise changed()
        if things[0].layer is not layer or is_group(tree):
            raise changed()
        if any(lone(one.node) for one in things) or len(sides) != 4 or min(sides[2:]) < 0:
            raise AppError("bad_input", "Those can't be grouped.", 422)
        for one in things:
            tree.remove(one.node)
        # What it does by itself, PowerPoint has only something do that's in no group.
        ids = {ident for one in things for ident in numbers(one.node)}
        forget(layer.root, ids)
        node = together([one.node for one in things], sides, highest(layer.root, ids) + 1)
        for one in things:
            one.tree = node
        tree.insert(over(tree), node)
        box = {**dict(zip("xywh", sides, strict=True)), "rotate": 0}
        self.known[name] = Thing(layer, tree, node, box, any(one.once for one in things))
        self.stand(self.known[name], {key: op[key] for key in ("turn", "alt") if key in op})
        self.touched.add(part)

    def ungroup(self, op: dict[str, Any]) -> None:
        """Takes a group apart: what's in it stands where that did, each by itself, but for those
        that are `gone` since."""
        name, thing = str(op["id"]), self.thing(op)
        if not is_group(thing.node):
            raise AppError("bad_input", "That isn't a group.", 422)
        at, parts = list(thing.tree).index(thing.node), parts_of(thing.node)
        gone = set(numbers(thing.node)[:1])
        for index, one in enumerate(parts.values()):
            outside(one, thing.node)
            thing.node.remove(one)
            thing.tree.insert(at + index, one)
        thing.tree.remove(thing.node)
        forget(thing.layer.root, gone)
        loose(thing.layer.root, gone=gone)
        del self.known[name]
        self.apart[name] = [f"{name}.{index}" for index in parts]
        for own, one in zip(self.apart[name], parts.values(), strict=True):
            self.known[own] = Thing(
                thing.layer, thing.tree, one, seen(one), not alone(thing.layer, one)
            )
        self.drop([self.thing({"id": one}) for one in op.get("gone") or []])

    def called(self, slides: dict[str, str]) -> dict[str, str]:
        """What each is called, by what it will be once the deck is read again. `slides` says how
        that names its slides, by their parts."""
        found = {}
        for name, one in self.known.items():
            if one.layer.part in slides and not is_group(one.tree):
                found[f"s{slides[one.layer.part]}o{list(one.tree).index(one.node)}"] = name
        return found

    def came_out(
        self, names: dict[str, str], slides: list[dict[str, Any]]
    ) -> dict[str, list[dict[str, Any]]]:
        """What was in groups, as these slides have it now that they're read again: the shapes of
        each, by its name; what else is said of it, from the lowest; and the lines that hold on to
        one."""
        out = {one for parts in self.apart.values() for one in parts}
        found: dict[str, list[dict[str, Any]]] = {"parts": [], "held": []}
        for slide in slides:
            more = {names.get(one["id"], ""): one for one in slide["things"]}
            for shape in slide["shapes"]:
                name = names.get(shape.get("thing", ""), "")
                ends = {key: names.get(shape[key], "") for key in ("start", "end") if key in shape}
                if out & {*ends.values()}:
                    found["held"].append({"id": name, **ends})
                if name not in out:
                    continue
                if name not in found:
                    found["parts"].append({**more.get(name, {}), "id": name})
                found.setdefault(name, []).append({**shape, "thing": name, **ends})
        return found

    def picture(self, part: str, name: str) -> str:
        """Puts its file into the deck, once, and says what a slide calls it."""
        if self.find is None:
            raise AppError("not_found", "That picture isn't here any more. Add it again.", 404)
        if name not in self.media:
            self.media[name] = put(self.package, "ppt", name, self.find(name))
        return known_as(self.package, part, IMAGE, self.media[name])

    def hold(self, thing: Thing, said: Any) -> None:
        """Has a line that's like another hold on to other things with its ends, which are named by
        `start` and `end`, where that one did. An end without a name lets go."""
        asked = said if isinstance(said, dict) else {}
        for node in thing.nodes():
            for one in list(node.iter()):
                for end in [end for end in one if local(end) in ENDS]:
                    name = str(asked.get("start" if local(end) == "stCxn" else "end") or "")
                    other = self.known.get(name)
                    if other is None or other.layer is not thing.layer:
                        one.remove(end)
                        continue
                    # In a group that's a copy, too, it's the shape that's like the one it held.
                    old, ids = self.numbers.get(name, []), numbers(other.node)
                    was = end.get("id") or ""
                    end.set("id", ids[old.index(was) if was in old else 0])

    def copied(self, thing: Thing, name: str, layer: Layer, holds: bool = False) -> ET.Element:
        """One like another, for the same slide or another one."""
        if thing.once:
            raise AppError("bad_input", "That can only be copied in PowerPoint.", 422)
        fresh = copy.deepcopy(thing.node)
        twins = dict(zip(thing.node.iter(), fresh.iter(), strict=True))
        seen: set[ET.Element] = set()
        for ident, (_, body, _) in self.reader.places.items():
            if body in twins and body not in seen:
                self.bodies[f"{name}:{ident}"] = layer.part, twins[body]
                seen.add(body)
        for old, one in twins.items():
            for key, value in one.attrib.items() if layer.part != thing.layer.part else ():
                if key.startswith(f"{{{R}}}") and value:
                    kind, target, outside = thing.layer.rels.get(value, ("", "", False))
                    one.set(key, known_as(self.package, layer.part, kind, target, outside))
            if local(one) in ("sp", "pic", "graphicFrame") and holder(one) is not None:
                self.place(thing, one)
                freed(self.reader, thing.layer, old, one)
            for own in [own for own in one if local(own) == "ext" and local_in(own, "creationId")]:
                one.remove(own)
            for own in [own for own in one if local(own) == "extLst" and not len(own)]:
                one.remove(own)
        if local(fresh) == "cxnSp" and not holds:  # A line by itself holds on to nothing.
            loose(fresh)
        return fresh

    # Over the others

    def order(self, names: list[str]) -> None:
        """Lays those of a slide over each other, from the lowest. What the page doesn't know of
        stays where it is among them."""
        things = [self.known[name] for name in dict.fromkeys(names) if name in self.known]
        if len(things) != len(names) or len({id(one.tree) for one in things}) != 1:
            raise changed()
        tree, nodes = things[0].tree, {id(one.node) for one in things}
        places = [at for at, one in enumerate(tree) if id(one) in nodes]
        for at, thing in zip(places, things, strict=True):
            tree[at] = thing.node
        self.touched.add(things[0].layer.part)


def within(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or abs(value) > FARTHEST:
        raise AppError("bad_input", "That can't stand there.", 422)
    return float(value)


def turned(xfrm: ET.Element, degrees: float) -> None:
    xfrm.attrib.pop("rot", None)
    if turn := round(degrees * 60_000):
        xfrm.set("rot", str(turn))


def named(node: ET.Element) -> Iterator[ET.Element]:
    """What says how the shapes in something are called, and their numbers."""
    return (one for one in node.iter() if local(one) == "cNvPr")


def numbers(node: ET.Element) -> list[str]:
    return [one.get("id") or "" for one in named(node)]


def local_in(node: ET.Element, name: str) -> bool:
    return any(local(one) == name for one in node)


def over(tree: ET.Element) -> int:
    """Where something goes that lies over all that's there."""
    return len(tree) - (len(tree) > 0 and local(tree[-1]) == "extLst")


def highest(root: ET.Element, more: set[str] | None = None) -> int:
    """The highest number that something on a slide has, or that's one of `more`."""
    used = {*numbers(root), *(more or ())}
    return max((int(number(one)) for one in used), default=1)


def numbered(node: ET.Element, root: ET.Element, kind: str) -> None:
    """Gives something new the next numbers of its slide. Lines within a group go on holding on to
    what's in it."""
    made: dict[str, str] = {}
    for ident, one in enumerate(named(node), highest(root) + 1):
        made[one.get("id") or ""] = str(ident)
        one.set("id", str(ident))
        if kind:
            one.set("name", f"{kind} {ident - 1}")
    for one in node.iter():
        if local(one) in ENDS and one.get("id") in made:
            one.set("id", made[one.get("id") or ""])


ENDS = ("stCxn", "endCxn")


def loose(node: ET.Element, ends: tuple[str, ...] = ENDS, gone: set[str] | None = None) -> None:
    """Has lines let go of what they hold on to, or of what's gone."""
    for one in node.iter():
        for end in [end for end in one if local(end) in ends]:
            if gone is None or end.get("id") in gone:
                one.remove(end)


def describe(node: ET.Element, words: str) -> None:
    """Says what something shows, for those who can't see it."""
    about = next(named(node), None)
    if about is not None:
        about.attrib.pop("descr", None)
        if said := " ".join(words.split())[:1000]:
            about.set("descr", said)


def cropped(node: ET.Element, cut: Any) -> None:
    """Says how much of a picture isn't seen: shares of its width and height, from the left, the
    top, the right and the bottom."""
    shares = [within(one) for one in cut] if isinstance(cut, list) else []
    if len(shares) != 4 or min(shares) < 0 or shares[0] + shares[2] > 0.99:
        raise AppError("bad_input", "Some of a picture has to be seen.", 422)
    if shares[1] + shares[3] > 0.99:
        raise AppError("bad_input", "Some of a picture has to be seen.", 422)
    fill = child(node, "blipFill")
    blip = child(fill, "blip")
    if fill is None or blip is None:
        raise AppError("bad_input", "Only a picture can be cropped.", 422)
    for old in [one for one in fill if local(one) == "srcRect"]:
        fill.remove(old)
    said = {key: str(round(one * 100_000)) for key, one in zip("ltrb", shares, strict=True) if one}
    if said:
        fill.insert(list(fill).index(blip) + 1, ET.Element(a("srcRect"), said))


def known_as(package: Package, part: str, kind: str, target: str, outside: bool = False) -> str:
    """What a slide calls another part or an address."""
    for ident, one in relationships(package, part).items():
        if one == (kind, target, outside):
            return ident
    if not outside:
        target = posixpath.relpath(target, posixpath.dirname(part))
    return related(package, part, target, kind, outside)
