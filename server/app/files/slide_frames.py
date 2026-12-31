"""Where what's in a group is seen. A group says how large the space is that it was drawn in, and
where that lies on the slide: as large or larger, turned, mirrored. A group can be in another one.

What lies more on its side than not gets higher when its group gets wider, as PowerPoint has it."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any
from xml.etree import ElementTree as ET

from .drawing import EMU, a, number


@dataclass(frozen=True)
class Stand:
    """Where something is and which way round, in the units of a file. `x` and `y` are its middle:
    that's what it's turned about."""

    x: float
    y: float
    w: float
    h: float
    turn: float = 0.0  # In degrees, clockwise.
    across: bool = False  # Mirrored from side to side,
    over: bool = False  # or from top to bottom.


Frame = Callable[[Stand], Stand]


def as_is(one: Stand) -> Stand:
    """On the slide itself."""
    return one


def shifted(x: float, y: float) -> Frame:
    """In a space that begins so many points from the slide's corner."""
    return lambda one: replace(one, x=one.x + x * EMU, y=one.y + y * EMU)


def said(xfrm: ET.Element | None) -> Stand | None:
    """Where something says that it is."""
    off, ext = (xfrm.find(a(tag)) if xfrm is not None else None for tag in ("off", "ext"))
    if xfrm is None or off is None or ext is None:
        return None
    w, h = number(ext.get("cx")), number(ext.get("cy"))
    return Stand(
        number(off.get("x")) + w / 2,
        number(off.get("y")) + h / 2,
        *(w, h, number(xfrm.get("rot")) / 60_000),
        *(xfrm.get(key) in ("1", "true") for key in ("flipH", "flipV")),
    )


def box_of(xfrm: ET.Element | None, frame: Frame = as_is) -> dict[str, Any] | None:
    """Where the page has it, in points."""
    own = said(xfrm)
    if own is None:
        return None
    one = frame(own)
    found: dict[str, Any] = {
        "x": round((one.x - one.w / 2) / EMU, 1),
        "y": round((one.y - one.h / 2) / EMU, 1),
        "w": round(one.w / EMU, 1),
        "h": round(one.h / EMU, 1),
        "rotate": round(one.turn, 1),
    }
    flip = "h" * one.across + "v" * one.over
    return {**found, "flip": flip} if flip else found


def grouped(xfrm: ET.Element | None, frame: Frame = as_is, turned: bool = True) -> Frame:
    """Where what's in a group lands, that's in a frame itself. Not `turned`: as if the group were
    upright, for who turns all of it at once."""
    said_ = said(xfrm)
    inner, size = (xfrm.find(a(tag)) if xfrm is not None else None for tag in ("chOff", "chExt"))
    if said_ is None or inner is None or size is None:
        return frame
    own = frame(said_)
    wide, high = number(size.get("cx")), number(size.get("cy"))
    across, down = own.w / wide if wide else 1.0, own.h / high if high else 1.0
    left, top = number(inner.get("x")) + wide / 2, number(inner.get("y")) + high / 2
    turn = own.turn if turned else 0.0
    cos, sin = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    back = own.across != own.over

    def land(one: Stand) -> Stand:
        lies = 45 <= one.turn % 180 < 135
        w, h = (one.w * down, one.h * across) if lies else (one.w * across, one.h * down)
        x, y = (one.x - left) * across, (one.y - top) * down
        x, y = -x if own.across else x, -y if own.over else y
        return Stand(
            own.x + x * cos - y * sin,
            own.y + x * sin + y * cos,
            *(w, h, (turn + (-one.turn if back else one.turn)) % 360),
            *(one.across != own.across, one.over != own.over),
        )

    return land
